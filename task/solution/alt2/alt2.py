#!/usr/bin/env python3
import csv
import gzip
import io
import itertools
import json
import os
import re
import sqlite3
import sys
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP

import openpyxl
import pdfplumber
import xlrd

DATA = sys.argv[1]
OUT = sys.argv[2]

PATTERNS = {}


def src(*parts):
    return os.path.join(DATA, *parts)


def sql_regexp(pattern, value):
    if pattern is None or value is None:
        return 0
    rx = PATTERNS.get(pattern)
    if rx is None:
        rx = re.compile(pattern, re.IGNORECASE)
        PATTERNS[pattern] = rx
    return 1 if rx.search(str(value)) else 0


def sql_decmul(a, b):
    if a is None or b is None or str(a).strip() == '' or str(b).strip() == '':
        return None
    return str(Decimal(str(a).strip()) * Decimal(str(b).strip()))


def dec_text(value):
    return format(Decimal(str(value).strip()).normalize(), 'f')


def sql_decdiv(a, b):
    if a is None or b is None or str(a).strip() == '' or str(b).strip() == '':
        return None
    try:
        den = Decimal(str(b).strip())
        if den == 0:
            return None
        return dec_text(Decimal(str(a).strip()) / den)
    except ArithmeticError:
        return None


class DecSum:
    def __init__(self):
        self.total = Decimal(0)
        self.seen = False

    def step(self, value):
        if value is None or str(value).strip() == '':
            return
        self.total += Decimal(str(value).strip())
        self.seen = True

    def finalize(self):
        return str(self.total) if self.seen else None


def open_db():
    db = sqlite3.connect(':memory:')
    db.create_function('regexp', 2, sql_regexp, deterministic=True)
    db.create_function('decmul', 2, sql_decmul, deterministic=True)
    db.create_function('decdiv', 2, sql_decdiv, deterministic=True)
    db.create_aggregate('decsum', 1, DecSum)
    return db


def make_table(db, name, columns, rows):
    db.execute('CREATE TABLE %s (%s)' % (name, ', '.join(columns)))
    db.executemany('INSERT INTO %s VALUES (%s)' % (name, ', '.join('?' * len(columns))), rows)


def one(db, sql, params=()):
    row = db.execute(sql, params).fetchone()
    return row[0] if row else None


def decode_bytes(raw):
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw.decode('utf-8-sig')
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        return raw.decode('utf-16')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        try:
            return raw.decode('cp1252')
        except UnicodeDecodeError:
            return raw.decode('latin-1')


def csv_dicts(path, encoding='utf-8-sig', delimiter=','):
    with open(path, newline='', encoding=encoding) as f:
        yield from csv.DictReader(f, delimiter=delimiter)


def to_int(text):
    text = (text or '').strip().replace(',', '')
    if text == '':
        return None
    return int(Decimal(text))


def to_cents(text):
    text = (text or '').strip().replace(',', '').replace('$', '')
    if text == '':
        return None
    return int((Decimal(text) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def french_number(text):
    text = (text or '').strip()
    if text == '':
        return None
    return Decimal(text.replace('.', '').replace(',', '.'))


def half_up(value):
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def cents_to_amount(cents):
    return float((Decimal(int(cents)) / 100).quantize(Decimal('0.01')))


def sheet_rows(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = []
    for r in ws.iter_rows(values_only=True):
        r = list(r)
        while r and r[-1] is None:
            r.pop()
        rows.append(r)
    wb.close()
    return rows


def first_sheet_row(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    first = None
    for r in ws.iter_rows(min_row=1, max_row=1, values_only=True):
        first = [v for v in r if v is not None]
    wb.close()
    return first or []


def cell_text(v):
    if v is None:
        return ''
    return str(v)


SALBUTAMOL_PMDI = r'^salbutamol 100micrograms/dose inhaler( cfc free)?$'


def england_salbutamol(db):
    rows = []
    for r in csv_dicts(src('nhsbsa_pca', 'pca_202610_bnf_chapter_03.csv')):
        rows.append((r['YEAR_MONTH'], r['ICB_CODE'], r['DISPENSER_ACCOUNT_TYPE'], r['BNF_PRESENTATION_CODE'],
                     r['BNF_PRESENTATION_NAME'], r['GENERIC_BNF_EQUIVALENT_CODE'], r['GENERIC_BNF_EQUIVALENT_NAME'],
                     r['BNF_CHEMICAL_SUBSTANCE_CODE'], r['PREP_CLASS'], r['PRESCRIBED_PREP_CLASS'],
                     to_int(r['ITEMS']), r['TOTAL_QUANTITY']))
    make_table(db, 'pca', ['year_month TEXT', 'icb TEXT', 'dispenser TEXT', 'presentation_code TEXT',
                           'presentation_name TEXT', 'generic_code TEXT', 'generic_name TEXT', 'chemical_code TEXT',
                           'prep_class TEXT', 'prescribed_prep_class TEXT', 'items INTEGER', 'quantity TEXT'], rows)
    return one(db, "SELECT SUM(items) FROM pca WHERE year_month = '202610' AND chemical_code = '0301011R0' "
                   "AND generic_name REGEXP ?", (SALBUTAMOL_PMDI,))


def england_adalimumab(db):
    strength = re.compile(r'(\d+(?:\.\d+)?)\s*mg\s*/\s*(\d+(?:\.\d+)?)\s*ml', re.I)
    rows = []
    for r in csv_dicts(src('nhsbsa_scmd', 'scmd_final_202603_injection_products.csv')):
        name = r['VMP_PRODUCT_NAME']
        m = strength.search(name)
        mg_each = mg_per_ml = None
        if m:
            mg_each = str(Decimal(m.group(1)))
            mg_per_ml = str(Decimal(m.group(1)) / Decimal(m.group(2)))
        rows.append((r['YEAR_MONTH'], r['ODS_CODE'], r['VMP_SNOMED_CODE'], name, r['UNIT_OF_MEASURE_NAME'],
                     r['TOTAL_QUANITY_IN_VMP_UNIT'], mg_each, mg_per_ml))
    make_table(db, 'scmd', ['year_month TEXT', 'trust TEXT', 'vmp_code TEXT', 'vmp_name TEXT', 'unit TEXT',
                            'quantity TEXT', 'mg_each TEXT', 'mg_per_ml TEXT'], rows)
    total = one(db, "SELECT decsum(CASE WHEN upper(trim(unit)) = 'ML' THEN decmul(quantity, mg_per_ml) "
                    "ELSE decmul(quantity, mg_each) END) FROM scmd "
                    "WHERE year_month = '202603' AND vmp_name REGEXP '^adalimumab\\b'")
    return half_up(total)


def scotland_salbutamol(db):
    rows = []
    for r in csv_dicts(src('phs_scotland', 'hb_pitc2026_07_09_bnf_03.csv')):
        rows.append((r['HBT'], r['DMDCode'], r['BNFItemCode'], r['BNFItemDescription'], r['PrescribedType'],
                     to_int(r['NumberOfPaidItems']), r['PaidQuantity'], r['PaidDateMonth']))
    make_table(db, 'pitc', ['board TEXT', 'dmd TEXT', 'bnf_code TEXT', 'bnf_desc TEXT', 'prescribed_type TEXT',
                            'items INTEGER', 'quantity TEXT', 'paid_month TEXT'], rows)
    return one(db, "SELECT SUM(p.items) FROM pitc p "
                   "JOIN (SELECT bnf_code, MIN(bnf_desc) AS bnf_desc FROM pitc GROUP BY bnf_code) g "
                   "ON g.bnf_code = substr(p.bnf_code, 1, 9) || 'AA' || substr(p.bnf_code, 14, 2) || substr(p.bnf_code, 14, 2) "
                   "WHERE p.paid_month BETWEEN '202607' AND '202609' AND substr(p.bnf_code, 1, 9) = '0301011R0' "
                   "AND g.bnf_desc REGEXP ?", (SALBUTAMOL_PMDI,))


def northern_ireland_salbutamol(db):
    rows = []
    with open(src('bso_northern_ireland', 'gp-prescribing-october-2026_bnf_chapter_3.csv'), newline='',
              encoding='cp1252') as f:
        reader = csv.reader(f)
        header = next(reader)
        for rec in reader:
            if not any(x.strip() for x in rec):
                continue
            d = dict(zip(header, rec))
            rows.append((d['Practice'], d['Year'], d['Month'], d['VTM_NM'], d['VMP_NM'], d['AMP_NM'],
                         to_int(d['Total Items']), d['BNF Code']))
    make_table(db, 'ni', ['practice TEXT', 'year TEXT', 'month TEXT', 'vtm TEXT', 'vmp TEXT', 'amp TEXT',
                          'items INTEGER', 'bnf_code TEXT'], rows)
    return one(db, "SELECT SUM(items) FROM ni WHERE year = '2026' AND CAST(month AS INTEGER) = 10 "
                   "AND vmp REGEXP ?", (SALBUTAMOL_PMDI,))


def cardiff_respiratory(db):
    rows = []
    for r in csv_dicts(src('statswales', 'prescription-items-and-cost-by-area-gp-cluster-bnf-chapter-and-year-v2-en-gb.csv')):
        rows.append((r['Data values'], r['Data description'], r['Area'], r['Area_reference'], r['Area_hierarchy'],
                     r['BNF'], r['BNF_reference'], r['Year'], r['Notes']))
    make_table(db, 'wales', ['value TEXT', 'measure TEXT', 'area TEXT', 'area_code TEXT', 'area_parent TEXT',
                             'bnf TEXT', 'bnf_code TEXT', 'year TEXT', 'notes TEXT'], rows)
    value = one(db, "SELECT value FROM wales WHERE measure = 'Items (number)' "
                    "AND area = 'Cardiff and Vale University Health Board' AND area_parent = 'Wales' "
                    "AND bnf = 'Respiratory System' AND year = '2025-26'")
    return to_int(value)


def px_split_statements(text):
    out = []
    buf = []
    quoted = False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch == ';' and not quoted:
            out.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if ''.join(buf).strip():
        out.append(''.join(buf).strip())
    return out


def px_values(text):
    items = []
    current = None
    for m in re.finditer(r'"([^"]*)"|(,)|([^\s,"]+)', text):
        if m.group(2):
            if current is not None:
                items.append(current)
            current = None
        elif m.group(1) is not None:
            current = (current or '') + m.group(1)
        else:
            if current is not None:
                items.append(current)
            current = m.group(3)
    if current is not None:
        items.append(current)
    return items


def read_px(path):
    with open(path, 'rb') as f:
        text = decode_bytes(f.read())
    meta = {}
    data = None
    for stmt in px_split_statements(text):
        if not stmt:
            continue
        quoted = False
        cut = None
        for i, ch in enumerate(stmt):
            if ch == '"':
                quoted = not quoted
            elif ch == '=' and not quoted:
                cut = i
                break
        if cut is None:
            continue
        key = stmt[:cut].strip()
        value = stmt[cut + 1:]
        m = re.match(r'^([A-Za-z0-9-]+)(?:\[[^\]]*\])?(?:\((.*)\))?$', key, re.S)
        if not m:
            continue
        word = m.group(1).upper()
        arg = tuple(px_values(m.group(2))) if m.group(2) else ()
        if word == 'DATA':
            data = re.findall(r'"[^"]*"|[^\s,]+', value)
        else:
            meta[(word, arg)] = px_values(value)
    variables = meta.get(('STUB', ()), []) + meta.get(('HEADING', ()), [])
    values = [meta[('VALUES', (v,))] for v in variables]
    codes = [meta.get(('CODES', (v,)), meta[('VALUES', (v,))]) for v in variables]
    cells = []
    for idx, token in zip(itertools.product(*[range(len(v)) for v in values]), data):
        token = token.strip('"')
        number = None
        if re.fullmatch(r'-?\d+(?:\.\d+)?', token):
            number = token
        labels = [values[k][i] for k, i in enumerate(idx)]
        keys = [codes[k][i] for k, i in enumerate(idx)]
        cells.append((labels, keys, number))
    return variables, cells


def ireland_r03a(db):
    variables, cells = read_px(src('cso_ireland', 'GMSA02.px'))
    pos = {v: i for i, v in enumerate(variables)}
    rows = []
    for labels, keys, number in cells:
        rows.append((keys[pos['Statistic']], labels[pos['Year']], labels[pos['Sex']],
                     labels[pos['HSE Health Regions']], keys[pos['Anatomical Therapeutic Chemical 3']],
                     labels[pos['Age Group']], number))
    make_table(db, 'gms', ['statistic TEXT', 'year TEXT', 'sex TEXT', 'region TEXT', 'atc3 TEXT', 'age TEXT',
                           'value TEXT'], rows)
    value = one(db, "SELECT value FROM gms WHERE statistic = 'GMSA02C01' AND year = '2023' AND sex = 'All sexes' "
                    "AND region = 'Ireland' AND atc3 = 'R03A' AND age = 'All ages'")
    return to_int(value)


def semicolon_rows(path, encoding='utf-8-sig'):
    with open(path, newline='', encoding=encoding) as f:
        return list(csv.reader(f, delimiter=';'))


def age_bounds(label):
    nums = [int(x) for x in re.findall(r'\d+', label or '')]
    if not nums:
        return None, None
    if '+' in label or '≥' in label:
        return nums[0], None
    if len(nums) >= 2:
        return nums[0], nums[1]
    return nums[0], nums[0]


def sweden_apixaban(db):
    base = 'socialstyrelsen_sweden'
    data = semicolon_rows(src(base, 'lakemedel_data_antal_expedieringar_2024_B01.csv'))
    make_table(db, 'se_data', ['measure TEXT', 'year TEXT', 'region TEXT', 'atc TEXT', 'sex TEXT', 'age TEXT',
                               'value INTEGER'],
               [(r[0], r[1], r[2], r[3], r[4], r[5], to_int(r[6])) for r in data[1:] if len(r) >= 7])
    make_table(db, 'se_region', ['code TEXT', 'name TEXT'],
               [(r[0], r[1]) for r in semicolon_rows(src(base, 'lakemedel_meta_regioner.csv'))[1:] if len(r) >= 2])
    make_table(db, 'se_sex', ['code TEXT', 'label TEXT'],
               [(r[0], r[1]) for r in semicolon_rows(src(base, 'lakemedel_meta_kon.csv'))[1:] if len(r) >= 2])
    make_table(db, 'se_measure', ['code TEXT', 'label TEXT'],
               [(r[0], r[1]) for r in semicolon_rows(src(base, 'lakemedel_meta_matt.csv'))[1:] if len(r) >= 2])
    make_table(db, 'se_age', ['code TEXT', 'label TEXT', 'lo INTEGER', 'hi INTEGER'],
               [(r[0], r[1]) + age_bounds(r[1]) for r in semicolon_rows(src(base, 'lakemedel_meta_aldrar.csv'))[1:]
                if len(r) >= 2])
    return one(db, "SELECT SUM(d.value) FROM se_data d "
                   "JOIN se_measure m ON CAST(m.code AS INTEGER) = CAST(d.measure AS INTEGER) "
                   "JOIN se_region g ON CAST(g.code AS INTEGER) = CAST(d.region AS INTEGER) "
                   "JOIN se_sex s ON CAST(s.code AS INTEGER) = CAST(d.sex AS INTEGER) "
                   "JOIN se_age a ON CAST(a.code AS INTEGER) = CAST(d.age AS INTEGER) "
                   "WHERE m.label = 'Antal expedieringar' AND d.year = '2024' AND g.name = 'Västra Götalands län' "
                   "AND d.atc = 'B01AF02' AND s.label = 'Kvinnor' AND a.lo >= 75")


def norway_statins(db):
    rows = []
    with open(src('fhi_norway', 'lmr825_C10AA_B01AF_2023_2025.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter=';'):
            atc = r['ATC-kode']
            lo, hi = age_bounds(r['Alder'])
            rows.append((atc.split(' - ')[0].strip(), atc, r['Kjønn'], r['Alder'], lo, hi, r['År'],
                         to_int(r['Antall individ']), r['FLAGG']))
    make_table(db, 'no_lmr', ['atc_code TEXT', 'atc TEXT', 'sex TEXT', 'age TEXT', 'age_lo INTEGER',
                              'age_hi INTEGER', 'year TEXT', 'persons INTEGER', 'flag TEXT'], rows)
    return one(db, "SELECT SUM(persons) FROM no_lmr WHERE atc_code = 'C10AA' AND sex = 'Kvinne' AND year = '2024' "
                   "AND age_lo >= 65 AND age_hi <= 74")


def france_statins(db):
    with gzip.open(src('cnam_open_medic', 'NB_2024_atc4_reg.CSV.gz'), 'rb') as f:
        text = decode_bytes(f.read())
    rows = []
    for r in csv.DictReader(io.StringIO(text, newline=''), delimiter=';'):
        persons = french_number(r['nbc'])
        rows.append((r['ATC4'], r['l_atc4'], r['BEN_REG'], int(persons) if persons is not None else None,
                     r['BOITES'], r['REM'], r['BSE']))
    make_table(db, 'fr_atc4', ['atc4 TEXT', 'label TEXT', 'region TEXT', 'persons INTEGER', 'boxes TEXT',
                               'rem TEXT', 'bse TEXT'], rows)
    return one(db, "SELECT SUM(persons) FROM fr_atc4 WHERE atc4 = 'C10AA' AND region = '53'")


def netherlands_metformin(db):
    rows = []
    with open(src('gip_netherlands', 'gip_farmacie_zvw_lftgesl_2025_11052026.csv'), newline='',
              encoding='utf-8') as f:
        reader = csv.reader(f, delimiter='#')
        header = [h.strip() for h in next(reader)]
        for rec in reader:
            d = dict(zip(header, [x.strip() for x in rec]))
            rows.append((d['atclaatst_naam_tekst'], d['gesl'], d['atclaatst'], d['uitgiftes'], d['gebruikers'],
                         d['lftkls']))
    make_table(db, 'nl_gip', ['name TEXT', 'sex TEXT', 'atc TEXT', 'dispensings TEXT', 'users TEXT',
                              'age_class TEXT'], rows)
    value = one(db, "SELECT users FROM nl_gip WHERE atc = 'A10BA02' AND sex = 'V' "
                    "AND replace(age_class, ' ', '') = '75+'")
    return to_int(value)


def ema_biosimilars(db):
    rows = sheet_rows(src('ema', 'medicines-output-medicines-report_en.xlsx'))
    start = next(i for i, r in enumerate(rows) if r and cell_text(r[0]).strip() == 'Category')
    header = [cell_text(h).strip() for h in rows[start]]
    pos = {h: i for i, h in enumerate(header)}

    def get(r, k):
        i = pos[k]
        return cell_text(r[i]).strip() if i < len(r) else ''

    def year_of(r, k):
        i = pos[k]
        v = r[i] if i < len(r) else None
        if hasattr(v, 'year'):
            return v.year
        m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', cell_text(v).strip())
        return int(m.group(3)) if m else None

    out = []
    for r in rows[start + 1:]:
        if not r:
            continue
        out.append((get(r, 'Category'), get(r, 'Name of medicine'), get(r, 'EMA product number'),
                    get(r, 'Medicine status'), get(r, 'Biosimilar'), get(r, 'Marketing authorisation date'),
                    year_of(r, 'Marketing authorisation date')))
    make_table(db, 'ema', ['category TEXT', 'name TEXT', 'product_number TEXT', 'status TEXT', 'biosimilar TEXT',
                           'ma_date TEXT', 'ma_year INTEGER'], out)
    return one(db, "SELECT COUNT(DISTINCT product_number) FROM ema WHERE category = 'Human' "
                   "AND biosimilar = 'Yes' AND ma_year = 2024")


def denmark_c10(db):
    rows = semicolon_rows(src('statistics_denmark', 'MEDI1_2024_C10_bulk.csv'))
    make_table(db, 'dk', ['area TEXT', 'measure TEXT', 'medicine TEXT', 'age TEXT', 'year TEXT', 'value TEXT'],
               [tuple(r[:6]) for r in rows[1:] if len(r) >= 6])
    value = one(db, "SELECT value FROM dk WHERE area = 'Region Nordjylland' AND measure = 'Recepter' "
                    "AND medicine LIKE 'C10:%' AND age = '60 år og derover' AND year = '2024'")
    return int(Decimal(value.replace('.', '').replace(',', '.')))


def spain_metformin(db):
    rows = []
    for r in csv_dicts(src('spain_nomenclator', '20261223_Nomenclator_de_Facturacion.csv'), encoding='utf-8-sig'):
        rows.append((r['Código Nacional'], r['Nombre del producto farmacéutico'], r['Estado'],
                     r['Principio activo o asociación de principios activos']))
    make_table(db, 'es', ['national_code TEXT', 'name TEXT', 'status TEXT', 'ingredients TEXT'], rows)
    return one(db, "SELECT COUNT(DISTINCT national_code) FROM es WHERE trim(status) = 'ALTA' "
                   "AND trim(ingredients) REGEXP '^metformina( [^,]+)?$'")


def italy_statins(db):
    rows = []
    with zipfile.ZipFile(src('aifa_italy', 'dati_2025_260514.zip')) as z:
        member = [n for n in z.namelist() if n.lower().endswith('.csv')][0]
        with z.open(member) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding='latin-1', newline=''), delimiter='|')
            for r in reader:
                rows.append((r['anno'], r['mese'], r['codreg'], r['regione'], r['classe'], r['atc4'],
                             to_int(r['numero_confezioni_traccia']), to_int(r['numero_confezioni_convenzionata'])))
    make_table(db, 'it_aifa', ['year TEXT', 'month TEXT', 'region_code TEXT', 'region TEXT', 'class TEXT',
                               'atc4 TEXT', 'packs_hospital INTEGER', 'packs_community INTEGER'], rows)
    return one(db, "SELECT SUM(packs_community) FROM it_aifa WHERE year = '2025' AND region = 'LOMBARDIA' "
                   "AND class = 'A' AND atc4 = 'C10AA'")


def australia_rosuvastatin(db):
    with open(src('services_australia_pbs', 'october-2026-pbs-item-data.csv'), newline='', encoding='utf-8') as f:
        recs = list(csv.reader(f))
    start = next(i for i, r in enumerate(recs) if r and r[0].strip() == 'Year')
    header = [h.strip() for h in recs[start]]
    rows = []
    for rec in recs[start + 1:]:
        if len(rec) != len(header):
            continue
        d = dict(zip(header, rec))
        rows.append((d['Year'], d['Month of Processing'], d['Item Number'], d['State'], d['Scheme'],
                     d['Patient Category'], to_int(d['Services']), d['Benefit']))
    make_table(db, 'au_pbs', ['year TEXT', 'month TEXT', 'item TEXT', 'state TEXT', 'scheme TEXT',
                              'category TEXT', 'services INTEGER', 'benefit TEXT'], rows)
    return one(db, "SELECT SUM(services) FROM au_pbs WHERE year = '2026' AND month = 'October' "
                   "AND ltrim(upper(trim(item)), '0') = '2628H' AND scheme IN ('PBS', 'RPBS')")


def local(tag):
    return tag.rsplit('}', 1)[-1]


def child_name(el):
    for c in el:
        if local(c.tag) == 'Name':
            return (c.text or '').strip()
    return ''


def newzealand_lipid(db):
    root = ET.parse(src('pharmac_nz', 'Schedule_2026-12-01.xml')).getroot()
    levels = ('Section', 'ATC1', 'ATC2', 'ATC3', 'Chemical', 'Formulation', 'Brand')
    rows = []

    def walk(el, ctx):
        tag = local(el.tag)
        if tag in levels:
            ctx = dict(ctx)
            ctx[tag] = (el.get('ID') or '', child_name(el))
        if tag == 'Pack':
            pid = el.get('ID') or ''
            rows.append((ctx.get('Section', ('', ''))[0], ctx.get('ATC1', ('', ''))[1],
                         ctx.get('ATC2', ('', ''))[1], ctx.get('ATC3', ('', ''))[1],
                         ctx.get('Chemical', ('', ''))[1], ctx.get('Formulation', ('', ''))[1],
                         ctx.get('Brand', ('', ''))[1], pid, re.sub(r'^P', '', pid)))
            return
        for c in el:
            walk(c, ctx)

    walk(root, {})
    make_table(db, 'nz_pack', ['section TEXT', 'atc1 TEXT', 'atc2 TEXT', 'atc3 TEXT', 'chemical TEXT',
                               'formulation TEXT', 'brand TEXT', 'pack_id TEXT', 'pharmacode TEXT'], rows)
    return one(db, "SELECT COUNT(DISTINCT pharmacode) FROM nz_pack WHERE section = 'B' "
                   "AND atc2 = 'Lipid-Modifying Agents'")


def ontario_apixaban(db):
    root = ET.parse(src('ontario_odb', 'moh-ontario-drug-benefit-odb-formulary-edition-43-data-extract-en-2026-11-26.xml')).getroot()
    rows = []
    for g in root.iter('genericName'):
        generic = (g.findtext('name') or '').strip()
        for grp in g.findall('pcgGroup'):
            for p9 in grp.findall('pcg9'):
                strength = (p9.findtext('strength') or '').strip()
                form = (p9.findtext('dosageForm') or '').strip()
                for d in p9.findall('drug'):
                    rows.append((generic, strength, form, d.get('id'), (d.findtext('name') or '').strip(),
                                 (d.findtext('listingDate') or '').strip()))
    make_table(db, 'odb', ['generic TEXT', 'strength TEXT', 'form TEXT', 'din TEXT', 'brand TEXT',
                           'listing_date TEXT'], rows)
    return one(db, "SELECT COUNT(DISTINCT din) FROM odb WHERE upper(generic) = 'APIXABAN' AND form REGEXP '^tab' "
                   "AND substr(listing_date, 1, 4) = '2022'")


def japan_amlodipine(db):
    folder = src('mhlw_ndb_japan')
    rows = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith('.xlsx'):
            continue
        path = os.path.join(folder, name)
        title = ' '.join(cell_text(v) for v in first_sheet_row(path))
        with_public = 0 if '公費レセプトは除く' in title else 1
        care = '外来' if '外来' in title else ('入院' if '入院' in title else '')
        setting = '院内' if '院内' in title else ('院外' if '院外' in title else '')
        sheet = sheet_rows(path)
        hdr_i = next(i for i, r in enumerate(sheet)
                     if any(re.sub(r'\s', '', cell_text(v)) == '薬価基準収載医薬品コード' for v in r))
        header = [re.sub(r'\s', '', cell_text(v)) for v in sheet[hdr_i]]
        yj = header.index('薬価基準収載医薬品コード')
        total = next(i for i, h in enumerate(header) if h.startswith('総計'))
        code = header.index('医薬品コード')
        label = header.index('医薬品名')
        for r in sheet[hdr_i + 1:]:
            if len(r) <= max(yj, total):
                continue
            yj_code = cell_text(r[yj]).strip()
            if not yj_code:
                continue
            raw = r[total]
            value = None
            if isinstance(raw, (int, float)):
                value = str(raw)
            elif re.fullmatch(r'-?\d+(?:\.\d+)?', cell_text(raw).strip()):
                value = cell_text(raw).strip()
            rows.append((name, with_public, care, setting, cell_text(r[code]).strip(), cell_text(r[label]).strip(),
                         yj_code, value))
    make_table(db, 'jp_ndb', ['source TEXT', 'with_public INTEGER', 'care TEXT', 'setting TEXT', 'drug_code TEXT',
                              'name TEXT', 'yj_code TEXT', 'total TEXT'], rows)
    total = one(db, "SELECT decsum(total) FROM jp_ndb WHERE with_public = 1 AND care = '外来' "
                    "AND setting IN ('院内', '院外') AND yj_code LIKE '2171022F2%'")
    return half_up(total)


def taiwan_metformin(db):
    rows = []
    with open(src('nhia_taiwan', 'A21030000I-E41005-003.csv'), newline='', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        header = next(reader)
        for rec in reader:
            if len(rec) == len(header) - 1:
                m = re.match(r'^(.*)\u3000(\d{5})$', rec[2], re.S)
                if m:
                    rec = rec[:2] + [m.group(1), m.group(2)] + rec[3:]
            if len(rec) != len(header):
                continue
            d = dict(zip(header, rec))
            parts = [p.strip() for p in re.split(r'[，,]', d['藥品分類分組名稱'])]
            parts = [p for p in parts if p]
            ingredient = parts[0] if parts else ''
            form = parts[1] if len(parts) > 1 else ''
            strength = parts[2] if len(parts) > 2 else ''
            rows.append((d['費用年'], d['藥品代碼'], d['藥品分類分組名稱'], ingredient, form, strength,
                         d['申報起始年月'], d['申報結束年月'], d['醫令量_合計'], d['含包裹支付的醫令量_合計']))
    make_table(db, 'tw', ['fee_year TEXT', 'code TEXT', 'group_name TEXT', 'ingredient TEXT', 'form TEXT',
                          'strength TEXT', 'start_month TEXT', 'end_month TEXT', 'billed_total TEXT',
                          'all_total TEXT'], rows)
    total = one(db, "SELECT decsum(billed_total) FROM tw WHERE fee_year = '113' AND upper(ingredient) = 'METFORMIN' "
                    "AND form = '一般錠劑膠囊劑' AND strength REGEXP '^500(\\.0+)?\\s*mg$'")
    return half_up(total)


def singapore_atorvastatin(db):
    rows = []
    ings = []
    for r in csv_dicts(src('hsa_singapore', 'ListingofRegisteredTherapeuticProducts.csv')):
        lic = r['LicenceNo'].strip()
        m = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', r['Approvaldate'].strip())
        rows.append((lic, r['Productname'], r['Approvaldate'], int(m.group(3)) if m else None, r['ATCCode']))
        for part in r['Activeingredients'].split('&&'):
            if part.strip():
                ings.append((lic, part.strip()))
    make_table(db, 'sg', ['licence TEXT', 'name TEXT', 'approval TEXT', 'approval_year INTEGER', 'atc TEXT'], rows)
    make_table(db, 'sg_ing', ['licence TEXT', 'ingredient TEXT'], ings)
    return one(db, "SELECT COUNT(DISTINCT s.licence) FROM sg s WHERE s.approval_year BETWEEN 2020 AND 2024 "
                   "AND (SELECT COUNT(*) FROM sg_ing i WHERE i.licence = s.licence) = 1 "
                   "AND EXISTS (SELECT 1 FROM sg_ing i WHERE i.licence = s.licence "
                   "AND i.ingredient REGEXP '^atorvastatin\\b')")


def hongkong_metformin(db):
    root = ET.parse(src('hk_drug_office', 'DrugList.xml')).getroot()
    drugs = []
    ings = []
    for d in root.iter('drug'):
        permit = (d.findtext('permitNo') or '').strip()
        drugs.append((permit, (d.findtext('productName') or '').strip()))
        for a in d.iter('activeIng'):
            if (a.text or '').strip():
                ings.append((permit, a.text.strip()))
    make_table(db, 'hk_drug', ['permit TEXT', 'name TEXT'], drugs)
    make_table(db, 'hk_ing', ['permit TEXT', 'ingredient TEXT'], ings)
    return one(db, "SELECT COUNT(*) FROM (SELECT permit FROM hk_ing GROUP BY permit "
                   "HAVING COUNT(DISTINCT lower(ingredient)) = 1 "
                   "AND MIN(lower(ingredient)) = 'metformin hydrochloride')")


def purplebook_stelara(db):
    with open(src('fda_purple_book', 'purplebook-search-November-data-download.csv'), newline='',
              encoding='utf-8') as f:
        recs = list(csv.reader(f))
    header = None
    section = 0
    rows = []
    for rec in recs:
        if rec and rec[0].strip() == 'N/R/U':
            header = [h.strip() for h in rec]
            section += 1
            continue
        if header is None or len(rec) != len(header):
            continue
        d = dict(zip(header, rec))
        if not re.fullmatch(r'\d+', d['BLA Number'].strip()):
            continue
        rows.append((section, d['BLA Number'].strip(), d['Proprietary Name'].strip(), d['Proper Name'].strip(),
                     d['License Type'].strip(), d['Ref. Product Proper Name'].strip(),
                     d['Ref. Product Proprietary Name'].strip()))
    make_table(db, 'pb', ['section INTEGER', 'bla TEXT', 'proprietary TEXT', 'proper TEXT', 'license_type TEXT',
                          'ref_proper TEXT', 'ref_proprietary TEXT'], rows)
    return one(db, "SELECT COUNT(DISTINCT lower(proper)) FROM pb WHERE license_type REGEXP '^351\\(k\\)' "
                   "AND (lower(ref_proprietary) = 'stelara' OR lower(ref_proper) = 'ustekinumab')")


def tennessee_oxycodone(db):
    num = r'(-?[\d,]+(?:\.\d+)?)'
    state_line = re.compile(r'^([A-Z][A-Z .\'-]*?)\s+' + r'\s+'.join([num] * 5) + r'$')
    total_line = re.compile(r'^(\d{4})\s*-\s*(.*?)\s+' + r'\s+'.join([num] * 5) + r'$')
    rows = []
    pending = []
    seen = False
    with pdfplumber.open(src('dea_arcos', 'report_yr_2025.pdf')) as pdf:
        for page in pdf.pages:
            lines = (page.extract_text() or '').splitlines()
            page.close()
            head = lines[0] if lines else ''
            m = re.search(r'REPORT\s+(\d+)', head)
            if not m or m.group(1) != '02':
                if seen:
                    break
                continue
            seen = True
            for line in lines[1:]:
                line = line.strip()
                mt = total_line.match(line)
                if mt:
                    name = re.sub(r'\s*-\s*Total$', '', mt.group(2)).strip()
                    for state, vals in pending:
                        rows.append((mt.group(1), name, state) + tuple(vals))
                    pending = []
                    continue
                ms = state_line.match(line)
                if ms and not line.startswith('STATE '):
                    pending.append((ms.group(1).strip(), [to_cents(x) for x in ms.groups()[1:]]))
    make_table(db, 'arcos_r2', ['drug_code TEXT', 'drug_name TEXT', 'state TEXT', 'q1 INTEGER', 'q2 INTEGER',
                                'q3 INTEGER', 'q4 INTEGER', 'total INTEGER'], rows)
    cents = one(db, "SELECT SUM(total) FROM arcos_r2 WHERE drug_code = '9143' AND state = 'TENNESSEE'")
    return cents_to_amount(cents)


def va_antilipemic(db):
    sheet = sheet_rows(src('va_formulary', 'VA_National_Formulary_OCT_2026.xlsx'))
    start = next(i for i, r in enumerate(sheet) if r and cell_text(r[0]).strip() == 'VA Class')
    header = [cell_text(h).strip() for h in sheet[start]]
    pos = {h: i for i, h in enumerate(header)}

    def get(r, k):
        i = pos[k]
        return cell_text(r[i]) if i < len(r) else ''

    rows = [(get(r, 'VA Class').strip(), get(r, 'Restriction').strip(), get(r, 'Generic').strip(),
             get(r, 'Dosage Form').strip()) for r in sheet[start + 1:] if r and get(r, 'VA Class').strip()]
    make_table(db, 'va_form', ['class_code TEXT', 'restriction TEXT', 'generic TEXT', 'form TEXT'], rows)
    book = xlrd.open_workbook(src('va_formulary', 'VADrugClass2132012.xls'))
    sh = book.sheet_by_index(0)
    classes = []
    for i in range(sh.nrows):
        rv = sh.row_values(i)
        if len(rv) >= 2 and str(rv[0]).strip() and str(rv[0]).strip() != 'VA Class':
            classes.append((str(rv[0]).strip(), str(rv[1]).strip()))
    make_table(db, 'va_class', ['code TEXT', 'name TEXT'], classes)
    return one(db, "SELECT COUNT(DISTINCT upper(f.generic) || '|' || upper(f.form)) FROM va_form f "
                   "JOIN va_class c ON c.code = f.class_code WHERE upper(c.name) = 'ANTILIPEMIC AGENTS'")


def pennsylvania_opioids(db):
    rows = []
    for r in csv_dicts(src('pa_pdmp', 'rr54-ur6z_2024.csv')):
        rows.append((r['county_name'], r['county_code_text'], to_int(r['rate_or_count']) if
                     re.fullmatch(r'\d+', r['rate_or_count'].strip() or 'x') else None,
                     r['type_of_rate_or_count_measure'], r['age_group'], r['gender'], r['year'], r['time_period']))
    make_table(db, 'pa', ['county TEXT', 'county_code TEXT', 'value INTEGER', 'measure TEXT', 'age TEXT',
                          'gender TEXT', 'year TEXT', 'period TEXT'], rows)
    where = ("FROM pa WHERE county_code = '00' AND measure = 'Number of Dispensations (by pharmacy location)' "
             "AND age = 'All Ages' AND gender = 'All Genders' AND year = '2024'")
    shape = db.execute("SELECT COUNT(*), COUNT(DISTINCT period), MIN(period), MAX(period), COUNT(value) " + where).fetchone()
    if shape != (4, 4, '2024 Q1', '2024 Q4', 4):
        raise SystemExit('pennsylvania: expected the four 2024 quarters statewide, found %r' % (shape,))
    return one(db, "SELECT SUM(value) " + where)


def partb_epoetin(db):
    rows = []
    for r in csv_dicts(src('cms_part_b_spending', 'DSD_PTB_RY26_P06_V10_DYT24_HCPCS-260602_level2.csv')):
        m = re.search(r'(\d[\d,]*)\s+units\b', r['HCPCS_Desc'], re.I)
        rows.append((r['HCPCS_Cd'], r['HCPCS_Desc'], r['Brnd_Name'], r['Gnrc_Name'], r['Tot_Dsg_Unts_2024'],
                     m.group(1).replace(',', '') if m else None))
    make_table(db, 'partb', ['hcpcs TEXT', 'descr TEXT', 'brand TEXT', 'generic TEXT', 'units_2024 TEXT',
                             'unit_size TEXT'], rows)
    total = one(db, "SELECT decsum(decmul(units_2024, unit_size)) FROM partb "
                    "WHERE descr REGEXP '\\bepoetin alfa\\b'")
    return half_up(total)


def wyoming_counties(db):
    rows = []
    for r in csv_dicts(src('cms_opioid_rates', 'OMT_MDCR_RY26_P04_V10_Y24_GEO_2024.csv')):
        rows.append((r['Year'], r['Prscrbr_Geo_Lvl'], r['Prscrbr_Geo_Cd'], r['Prscrbr_Geo_Desc'], r['Breakout_Type'],
                     r['Breakout'], r['Tot_Opioid_Clms'], r['Tot_Clms'], r['Opioid_Prscrbng_Rate']))
    make_table(db, 'omt', ['year TEXT', 'level TEXT', 'geo_code TEXT', 'geo_desc TEXT', 'breakout_type TEXT',
                           'breakout TEXT', 'opioid_claims TEXT', 'claims TEXT', 'rate TEXT'], rows)
    return one(db, "SELECT COUNT(DISTINCT c.geo_code) FROM omt c JOIN omt s "
                   "ON s.level = 'State' AND s.geo_desc = 'Wyoming' AND s.breakout_type = 'Totals' "
                   "AND s.breakout = 'Overall' AND s.year = c.year "
                   "WHERE c.level = 'County' AND c.year = '2024' AND c.breakout_type = 'Totals' "
                   "AND c.breakout = 'Overall' "
                   "AND substr(c.geo_code, 1, 2) = s.geo_code AND trim(c.rate) <> '' "
                   "AND CAST(c.rate AS REAL) > CAST(s.rate AS REAL)")


def tab_split_lines(path):
    with open(path, 'rb') as f:
        return [line.split('\t') for line in decode_bytes(f.read()).splitlines()]


def france_perindopril(db):
    compo = tab_split_lines(src('ansm_bdpm', 'CIS_COMPO_bdpm.txt'))
    make_table(db, 'fr_compo', ['cis TEXT', 'substance TEXT', 'nature TEXT', 'link TEXT'],
               [(r[0], r[3], r[6].strip(), r[7].strip()) for r in compo])
    cip = tab_split_lines(src('ansm_bdpm', 'CIS_CIP_bdpm.txt'))
    make_table(db, 'fr_cip', ['cis TEXT', 'state TEXT', 'cip13 TEXT', 'rate TEXT'],
               [(r[0], r[4].strip(), r[6].strip(), r[8]) for r in cip])
    return one(db, "SELECT COUNT(DISTINCT cip13) FROM fr_cip WHERE state = 'Déclaration de commercialisation' "
                   "AND rate REGEXP '(^|;)\\s*65\\s*%' AND cis IN (SELECT cis FROM fr_compo GROUP BY cis "
                   "HAVING SUM(nature = 'SA') > 0 "
                   "AND SUM(CASE WHEN nature = 'SA' AND NOT (substance REGEXP 'P[EÉ]RINDOPRIL') THEN 1 ELSE 0 END) = 0)")


def element_rows(archive, member, tag, fields):
    out = []
    with archive.open(member) as f:
        for _, el in ET.iterparse(f):
            if local(el.tag) == tag:
                values = {local(c.tag): (c.text or '').strip() for c in el}
                out.append(tuple(values.get(k, '') for k in fields))
                el.clear()
    return out


def swiss_progesterone(db):
    with zipfile.ZipFile(src('swissmedic_ogd', 'OGD_without_ATC-Codes_and_Adressen.zip')) as z:
        make_table(db, 'ch_prod', ['auth TEXT', 'use TEXT'],
                   element_rows(z, 'OGD-Praeparate.XML', 'PRAEPARAT', ('ZULASSUNGSNUMMER', 'VERWENDUNG')))
        make_table(db, 'ch_seq', ['auth TEXT', 'seq TEXT', 'kind TEXT', 'status TEXT'],
                   element_rows(z, 'OGD-Sequenzen.XML', 'SEQUENZ',
                                ('ZULASSUNGSNUMMER', 'SEQUENZNUMMER', 'ZULASSUNGSART', 'ZULASSUNGSSTATUS')))
        make_table(db, 'ch_syn', ['sid TEXT', 'name TEXT'],
                   element_rows(z, 'OGD-Stoff-Synonyme.XML', 'SYNONYME', ('STOFF_ID', 'STOFFSYNONYM')))
        make_table(db, 'ch_decl', ['auth TEXT', 'seq TEXT', 'sid TEXT', 'cat TEXT'],
                   element_rows(z, 'OGD-Deklarationen.XML', 'DEKLARATION',
                                ('ZULASSUNGSNUMMER', 'SEQUENZNUMMER', 'STOFF_ID', 'STOFFKATEGORIE')))
    db.execute('CREATE INDEX ch_syn_sid ON ch_syn (sid)')
    db.execute('CREATE INDEX ch_prod_auth ON ch_prod (auth)')
    return one(db, "SELECT COUNT(*) FROM ch_seq s JOIN ch_prod p ON p.auth = s.auth "
                   "JOIN (SELECT d.auth, d.seq FROM ch_decl d LEFT JOIN ch_syn y ON y.sid = d.sid "
                   "WHERE d.cat = 'WIRKS' GROUP BY d.auth, d.seq "
                   "HAVING SUM(CASE WHEN lower(coalesce(y.name, '')) = 'progesteronum' THEN 0 ELSE 1 END) = 0) w "
                   "ON w.auth = s.auth AND w.seq = s.seq "
                   "WHERE p.use = 'HAM' AND s.kind = 'H' AND s.status = 'Z'")


def finland_tacrolimus(db):
    packs, subs, classes = [], [], []
    with zipfile.ZipFile(src('kela_laaketietokanta', 'laaketietokanta2022-export-2026.025.zip')) as z:
        name = [n for n in z.namelist() if n.lower().endswith('.xml')][0]
        with z.open(name) as f:
            for _, el in ET.iterparse(f):
                if local(el.tag) != 'Laakepakkaus':
                    continue
                ident = [c for c in el if local(c.tag) == 'Yksilointitiedot'][0]
                vnr = ''.join((c.text or '').strip() for c in ident if local(c.tag) == 'Yksilointitunnus')
                packs.append((vnr,))
                for va in ident:
                    if local(va.tag) == 'VaikuttavaAine':
                        for la in va:
                            if local(la.tag) == 'Laakeaine':
                                subs.append((vnr, la.get('ruotsiksi') or ''))
                for c in el:
                    if local(c.tag) == 'Korvausluokka':
                        classes.append((vnr, c.get('koodi') or ''))
                el.clear()
    make_table(db, 'fi_pack', ['vnr TEXT'], packs)
    make_table(db, 'fi_sub', ['vnr TEXT', 'name TEXT'], subs)
    make_table(db, 'fi_class', ['vnr TEXT', 'code TEXT'], classes)
    db.execute('CREATE INDEX fi_sub_vnr ON fi_sub (vnr)')
    db.execute('CREATE INDEX fi_class_vnr ON fi_class (vnr)')
    return one(db, "SELECT COUNT(DISTINCT p.vnr) FROM fi_pack p "
                   "WHERE EXISTS (SELECT 1 FROM fi_sub s WHERE s.vnr = p.vnr) "
                   "AND NOT EXISTS (SELECT 1 FROM fi_sub s WHERE s.vnr = p.vnr AND lower(s.name) NOT LIKE 'takrolimus%') "
                   "AND EXISTS (SELECT 1 FROM fi_class c WHERE c.vnr = p.vnr AND c.code LIKE '%YEK')")


def canada_clindamycin(db):
    with zipfile.ZipFile(src('health_canada_dpd', 'allfiles.zip')) as z:
        def rows(name):
            return list(csv.reader(io.StringIO(decode_bytes(z.read(name)), newline='')))
        make_table(db, 'ca_drug', ['code TEXT', 'class TEXT', 'din TEXT'],
                   [(r[0], r[2].strip(), r[3].strip()) for r in rows('drug.txt')])
        make_table(db, 'ca_ing', ['code TEXT', 'name TEXT'], [(r[0], r[2].strip()) for r in rows('ingred.txt')])
        make_table(db, 'ca_status', ['code TEXT', 'flag TEXT', 'status TEXT'],
                   [(r[0], r[1].strip(), r[2].strip()) for r in rows('status.txt')])
    return one(db, "SELECT COUNT(DISTINCT d.din) FROM ca_drug d "
                   "JOIN (SELECT code FROM ca_ing GROUP BY code HAVING COUNT(*) = 1 "
                   "AND MAX(name) LIKE 'CLINDAMYCIN%') i ON i.code = d.code "
                   "WHERE d.class = 'Human' AND d.code IN "
                   "(SELECT code FROM ca_status WHERE flag = 'Y' AND status = 'MARKETED')")


def brazil_dipyrone(db):
    with open(src('anvisa_cmed', 'TA_PRECO_MEDICAMENTO.csv'), 'rb') as f:
        rows = list(csv.reader(io.StringIO(decode_bytes(f.read()), newline=''), delimiter=';'))
    col = {h.strip(): i for i, h in enumerate(rows[0])}
    make_table(db, 'br_cmed', ['ggrem TEXT', 'substance TEXT', 'presentation TEXT', 'kind TEXT', 'marketed TEXT'],
               [(r[col['CÓDIGO GGREM']].strip(), r[col['SUBSTÂNCIA']].strip(), ' '.join(r[col['APRESENTAÇÃO']].split()),
                 r[col['TIPO DE PRODUTO (STATUS DO PRODUTO)']].strip(), r[col['COMERCIALIZAÇÃO 2025']].strip())
                for r in rows[1:]])
    return one(db, "SELECT COUNT(DISTINCT ggrem) FROM br_cmed WHERE substance IN ('DIPIRONA', 'DIPIRONA MONOIDRATADA') "
                   "AND presentation REGEXP '^(1 ?G|1000 ?MG) COM( |$)' AND kind = 'Genérico' AND marketed = 'Sim'")


def oecd_sweden_a10b(db):
    rows = [(r['REF_AREA'], r['MEASURE'], r['UNIT_MEASURE'], r['PHARMACEUTICAL'], r['TIME_PERIOD'], r['OBS_VALUE'], r['UNIT_MULT'])
            for r in csv_dicts(src('oecd_health_statistics', 'DF_PHMC_SALES.csv'))]
    make_table(db, 'oecd_sales', ['area TEXT', 'measure TEXT', 'unit TEXT', 'grp TEXT', 'period TEXT', 'value TEXT',
                                  'mult TEXT'], rows)
    found = db.execute("SELECT value, mult FROM oecd_sales WHERE area = 'SWE' AND measure = 'PH_SALES' "
                       "AND unit = 'XDC' AND grp = 'A10B' AND period = '2024'").fetchall()
    if len(found) != 1:
        raise SystemExit('expected one OECD cell')
    return int((Decimal(found[0][0]) * Decimal(10) ** int(found[0][1])).to_integral_value(rounding=ROUND_HALF_UP))


def wareki_iso(text):
    m = re.match(r'^\s*([RH])(\d+)\.(\d+)\.(\d+)', text or '')
    if not m:
        return None
    year = int(m.group(2)) + (2018 if m.group(1) == 'R' else 1988)
    return '%04d-%02d-%02d' % (year, int(m.group(3)), int(m.group(4)))


def japan_levofloxacin(db):
    folder = src('mhlw_price_list_japan')
    rows = []
    for name in sorted(os.listdir(folder)):
        if not re.fullmatch(r'tp\d{8}-01_0[1-4]\.xlsx', name):
            continue
        sheet = sheet_rows(os.path.join(folder, name))
        hdr_i = next(i for i, r in enumerate(sheet) if '薬価基準収載医薬品コード' in [cell_text(v).strip() for v in r])
        header = [cell_text(v).strip() for v in sheet[hdr_i]]
        pick = [header.index(h) for h in ('薬価基準収載医薬品コード', '成分名', '診療報酬において加算等の算定対象となる後発医薬品',
                                          '経過措置による使用期限')]
        for r in sheet[hdr_i + 1:]:
            r = list(r) + [None] * (len(header) - len(r))
            code, ingredient, flag, expiry = (cell_text(r[i]).strip() for i in pick)
            if code:
                rows.append((name, code, ingredient, flag, expiry, wareki_iso(expiry)))
    make_table(db, 'jp_price', ['file TEXT', 'code TEXT', 'ingredient TEXT', 'flag TEXT', 'expiry TEXT', 'last_day TEXT'], rows)
    if one(db, "SELECT COUNT(*) FROM jp_price WHERE expiry <> '' AND last_day IS NULL"):
        raise SystemExit('unparsed transitional date')
    return one(db, "SELECT COUNT(DISTINCT code) FROM jp_price WHERE ingredient LIKE 'レボフロキサシン%' "
                   "AND flag IN ('後発品', '★') AND (last_day IS NULL OR last_day >= '2027-04-01')")


def taiwan_mefenamic(db):
    with open(src('nhia_drug_items_taiwan', 'A21030000I-E41001-001_atc_M.csv'), 'rb') as f:
        rows = list(csv.reader(io.StringIO(decode_bytes(f.read()), newline='')))
    col = {h.strip(): i for i, h in enumerate(rows[0])}
    make_table(db, 'tw_items', ['code TEXT', 'ingredient TEXT', 'mix TEXT', 'price TEXT', 'start INTEGER', 'stop INTEGER',
                                'link TEXT'],
               [(r[col['藥品代號']].strip(), r[col['成分']].strip(), r[col['單複方']].strip(), r[col['支付價']].strip(),
                 int(r[col['有效起日']]), int(r[col['有效迄日']]), r[col['藥品代碼超連結']].strip()) for r in rows[1:]])
    return one(db, "SELECT COUNT(DISTINCT substr(link, instr(link, 'licId=') + 6)) FROM tw_items "
                   "WHERE start <= 1151201 AND stop >= 1151201 AND price <> '-' AND CAST(price AS REAL) > 0 "
                   "AND code IN (SELECT code FROM tw_items WHERE ingredient REGEXP 'mefenamic' GROUP BY code "
                   "HAVING SUM(CASE WHEN mix = '單方' AND ingredient REGEXP '^mefenamic acid [0-9.]+ mg$' "
                   "THEN 0 ELSE 1 END) = 0)")


def korea_tables(db):
    if one(db, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'kr_master'"):
        return
    with open(src('hira_korea', 'HIRA_drug_price_master_main_ingredient_20261105.csv'), 'rb') as f:
        master = list(csv.reader(io.StringIO(f.read().decode('cp949'), newline='')))
    col = {h: i for i, h in enumerate(master[0])}
    make_table(db, 'kr_master', ['code TEXT', 'name TEXT'],
               [(r[col['일반명코드']].strip(), r[col['일반명']].strip().lower()) for r in master[1:]])
    with open(src('nhis_korea', 'NHIS_antineoplastic_drug_cost_by_institution_type_20221231.csv'), 'rb') as f:
        cost = list(csv.reader(io.StringIO(f.read().decode('cp949'), newline='')))
    col = {h: i for i, h in enumerate(cost[0])}
    make_table(db, 'kr_cost', ['year TEXT', 'code TEXT', 'kind TEXT', 'thousand_won INTEGER'],
               [(r[col['진료년도']].strip(), r[col['약제주성분코드']].strip(), r[col['요양기관종별']].strip(),
                 int(r[col['약품비(천원)']])) for r in cost[1:]])


def korea_rituximab(db):
    korea_tables(db)
    return one(db, "SELECT SUM(thousand_won) * 1000 FROM kr_cost WHERE year = '2022' AND kind = '상급종합병원' "
                   "AND code IN (SELECT code FROM kr_master GROUP BY code "
                   "HAVING MIN(name) = 'rituximab' AND MAX(name) = 'rituximab')")


def korea_amlodipine(db):
    korea_tables(db)
    return one(db, "SELECT COUNT(*) FROM (SELECT code FROM kr_master GROUP BY code "
                   "HAVING COUNT(DISTINCT name) = 1 AND MIN(name) REGEXP '^amlodipine\\b')")


def dk_cell(text):
    text = (text or '').strip()
    if not re.fullmatch(r'\d+(?:\.\d{3})*(?:,\d+)?', text):
        return None
    return Decimal(text.replace('.', '').replace(',', '.'))


def dk_age_span(label):
    nums = [int(x) for x in re.findall(r'\d+', label or '')]
    if not nums:
        return None, None
    if len(nums) == 1:
        return (nums[0], None) if re.search(r'derover|\+', label) else (nums[0], nums[0])
    return nums[0], nums[1]


def denmark_kolding_under60(db):
    cells = []
    for r in semicolon_rows(src('statistics_denmark', 'MEDI1_2024_C10_bulk.csv'))[1:]:
        if len(r) < 6:
            continue
        lo, hi = dk_age_span(r[3])
        value = dk_cell(r[5])
        cells.append((r[0].strip(), r[1].strip(), r[2].strip(), r[3].strip(), lo, hi, r[4].strip(),
                      None if value is None else str(value), 1 if value is None else 0))
    make_table(db, 'dk_cell', ['area TEXT', 'measure TEXT', 'medicine TEXT', 'age TEXT', 'age_lo INTEGER',
                               'age_hi INTEGER', 'year TEXT', 'value TEXT', 'hidden INTEGER'], cells)
    scope = ("FROM dk_cell WHERE area = 'Kolding' AND measure = 'Recepter' AND medicine LIKE 'C10:%' "
             "AND year = '2024' ")
    total = db.execute("SELECT value, hidden " + scope + "AND age = 'Alder i alt'").fetchall()
    old = db.execute("SELECT decsum(value), SUM(hidden), COUNT(*) " + scope + "AND age_lo >= 60").fetchone()
    young = db.execute("SELECT decsum(value), SUM(hidden), COUNT(*) " + scope + "AND age_hi < 60").fetchone()
    straddle = one(db, "SELECT COUNT(*) " + scope + "AND age_lo < 60 AND (age_hi IS NULL OR age_hi >= 60)")
    if len(total) != 1 or total[0][1] or not old[2] or old[1] or straddle:
        raise SystemExit('denmark: the all-ages total or the 60-and-over class is missing or suppressed')
    under60 = Decimal(total[0][0]) - Decimal(old[0])
    visible = Decimal(young[0] or 0)
    if (young[1] == 0 and visible != under60) or visible > under60 or under60 != under60.to_integral_value():
        raise SystemExit('denmark: the age classes do not reconcile with the all-ages total')
    return int(under60)


def bdpm_price_cents(text):
    text = (text or '').strip()
    if text == '':
        return None
    whole, sep, frac = text.rpartition(',')
    if not sep:
        whole, frac = frac, '0'
    if not re.fullmatch(r'\d+(?:,\d{3})*', whole) or not re.fullmatch(r'\d+', frac):
        raise SystemExit('unexpected BDPM price %r' % text)
    return int((Decimal(whole.replace(',', '') + '.' + frac) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def france_high_price(db):
    recs = tab_split_lines(src('ansm_bdpm', 'CIS_CIP_bdpm.txt'))
    make_table(db, 'fr_pres', ['cis TEXT', 'presentation_state TEXT', 'marketing_state TEXT', 'cip13 TEXT',
                               'price_cents INTEGER'],
               [(r[0].strip(), r[3].strip(), r[4].strip(), r[6].strip(), bdpm_price_cents(r[9]))
                for r in recs if len(r) >= 10])
    return one(db, "SELECT COUNT(DISTINCT cip13) FROM fr_pres WHERE presentation_state = 'Présentation active' "
                   "AND marketing_state = 'Déclaration de commercialisation' AND price_cents >= ?", (10000 * 100,))


def scotland_chlorphenamine(db):
    target = '942911000001100'
    mangled = []
    for bnf, code in db.execute("SELECT DISTINCT bnf_code, dmd FROM pitc"):
        m = re.fullmatch(r'\s*(\d)\.(\d+)E\+(\d+)\s*', code or '', re.I)
        if m:
            mangled.append((bnf, code, m.group(1) + m.group(2), int(m.group(3)) + 1))
    make_table(db, 'pitc_sci', ['bnf_code TEXT', 'dmd TEXT', 'digits TEXT', 'width INTEGER'], mangled)
    db.execute("CREATE TABLE pitc_fix AS SELECT s.bnf_code, s.dmd, f.dmd AS full_dmd FROM pitc_sci s "
               "JOIN (SELECT DISTINCT bnf_code, dmd FROM pitc WHERE dmd REGEXP '^[0-9]+$') f "
               "ON f.bnf_code = s.bnf_code AND length(f.dmd) = s.width "
               "AND substr(f.dmd, 1, length(s.digits)) = s.digits")
    doubtful = one(db, "SELECT COUNT(*) FROM pitc_sci s WHERE length(?1) = s.width "
                       "AND substr(?1, 1, length(s.digits)) = s.digits "
                       "AND (SELECT COUNT(*) FROM pitc_fix x WHERE x.bnf_code = s.bnf_code AND x.dmd = s.dmd) <> 1",
                   (target,))
    if doubtful:
        raise SystemExit('scotland: %d scientific-notation codes cannot be repaired unambiguously' % doubtful)
    return one(db, "SELECT SUM(p.items) FROM pitc p "
                   "LEFT JOIN pitc_fix x ON x.bnf_code = p.bnf_code AND x.dmd = p.dmd "
                   "WHERE p.paid_month BETWEEN '202607' AND '202609' AND coalesce(x.full_dmd, p.dmd) = ?",
               (target,))


def va_aminopenicillins(db):
    codes = [c for (c,) in db.execute("SELECT DISTINCT code FROM va_class "
                                       "WHERE name = 'PENICILLINS,AMINO DERIVATIVES' "
                                       "AND upper(name) NOT LIKE '(INACTIVE)%'")]
    if len(codes) != 1:
        raise SystemExit('va: expected one active class code for aminopenicillins, found %r' % (codes,))
    return one(db, "SELECT COUNT(DISTINCT upper(generic) || '|' || upper(form)) FROM va_form WHERE class_code = ?",
               (codes[0],))


def canada_enoxaparin(db):
    with zipfile.ZipFile(src('health_canada_dpd', 'allfiles.zip')) as z:
        recs = list(csv.reader(io.StringIO(decode_bytes(z.read('ingred.txt')), newline='')))
    make_table(db, 'ca_dose', ['code TEXT', 'name TEXT', 'strength TEXT', 'strength_unit TEXT', 'dose_value TEXT',
                               'dose_unit TEXT'],
               [(r[0], r[2].strip(), r[4].strip(), r[5].strip(), r[7].strip(), r[9].strip()) for r in recs])
    return one(db, "SELECT COUNT(DISTINCT d.din) FROM ca_drug d "
                   "JOIN (SELECT code, MAX(name) AS name, MAX(strength) AS strength, "
                   "MAX(strength_unit) AS strength_unit, MAX(dose_value) AS dose_value, MAX(dose_unit) AS dose_unit "
                   "FROM ca_dose GROUP BY code HAVING COUNT(*) = 1) i ON i.code = d.code "
                   "WHERE d.class = 'Human' AND d.code IN "
                   "(SELECT code FROM ca_status WHERE flag = 'Y' AND status = 'MARKETED') "
                   "AND upper(i.name) = 'ENOXAPARIN SODIUM' AND upper(i.strength_unit) = 'MG' "
                   "AND upper(i.dose_unit) = 'ML' "
                   "AND decdiv(i.strength, CASE WHEN i.dose_value = '' AND upper(i.dose_unit) = 'ML' THEN '1' "
                   "ELSE i.dose_value END) = ?", (dec_text(100),))


TWO_STRENGTHS = (r'\d+(?:\.\d+)?\s*(?:mg|mcg)?\s*[/;]\s*\d+(?:\.\d+)?\s*(?:mg|mcg)\b'
                 r'|\d+(?:\.\d+)?\s*mg\s*-\s*\d+(?:\.\d+)?\s*mg\b'
                 r'|\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\s*mg\b')

CLASS_RULES = [
    ('oxycodone',
     r'oxycod|roxicodone|oxaydo|roxybond',
     r'acetaminophen|\bapap\b|\bacet\b|aspirin|\basa\b|ibuprofen|naloxone|naltrexone|&|\bw/|\band\b|\bwith\b|\+'
     r'|\ber\b|\bxr\b|\bsr\b|\bcr\b|\bxl\b|extended|controlled|sustained|oxycontin|xtampza|12\s*-?\s*h(ou)?r'
     r'|inject|\binj\b|supposit|rectal|' + TWO_STRENGTHS),
    ('irbesartan',
     r'irbesartan|avapro',
     r'avalide|hctz|hydrochlorothiazide|\bhct\b|&|\bw/|\band\b|\bwith\b|\+|' + TWO_STRENGTHS),
    ('minocycline',
     r'minocycl|minocin|solodyn|minolira|ximino|dynacin',
     r'inject|\binj\b|\biv\b|intravenous|infusion|powder|\bvial|foam|amzeeq|zilxi|arestin|microsphere|topical'
     r'|periodont|&|\bw/|\band\b|\bwith\b|\+|' + TWO_STRENGTHS),
]


def illinois(db):
    base = 'medicaid'
    util = []
    for r in csv_dicts(src(base, 'sdud_2024_illinois.csv')):
        util.append((r['Utilization Type'], r['State'], r['NDC'], r['Labeler Code'], r['Product Code'],
                     to_int(r['Year']), to_int(r['Quarter']), r['Suppression Used'].strip().lower(),
                     r['Product Name'], to_int(r['Number of Prescriptions']), to_cents(r['Total Amount Reimbursed'])))
    make_table(db, 'il_util', ['util_type TEXT', 'state TEXT', 'ndc TEXT', 'labeler TEXT', 'product TEXT',
                               'year INTEGER', 'quarter INTEGER', 'suppressed TEXT', 'label TEXT', 'rx INTEGER',
                               'total_cents INTEGER'], util)
    rebate = []
    for r in csv_dicts(src(base, 'drug_products_2024.csv')):
        rebate.append((to_int(r['Year']), to_int(r['Quarter']), r['Labeler Name'], r['NDC'], r['Labeler Code'],
                       r['Product Code'], r['FDA Product Name'], r['FDA Application Number'].strip()))
    make_table(db, 'rebate', ['year INTEGER', 'quarter INTEGER', 'labeler_name TEXT', 'ndc TEXT', 'labeler TEXT',
                              'product TEXT', 'name TEXT', 'app TEXT'], rebate)
    make_table(db, 'class_rule', ['cls TEXT', 'seed TEXT', 'excl TEXT'], CLASS_RULES)
    db.executescript("""
        CREATE TABLE rebate_latest AS
            SELECT ndc, labeler, product, name, app FROM (
                SELECT r.*, ROW_NUMBER() OVER (PARTITION BY ndc ORDER BY year DESC, quarter DESC, rowid DESC) AS rn
                FROM rebate r WHERE year = 2024
            ) WHERE rn = 1;
        CREATE INDEX rebate_latest_ndc ON rebate_latest (ndc);
        CREATE INDEX rebate_latest_app ON rebate_latest (app);
        CREATE INDEX il_util_ndc ON il_util (ndc);
        CREATE TABLE seeded AS
            SELECT c.cls, r.ndc, r.app FROM rebate_latest r JOIN class_rule c
            ON r.name REGEXP c.seed AND NOT (r.name REGEXP c.excl);
        CREATE INDEX seeded_key ON seeded (cls, ndc);
        CREATE TABLE class_app AS
            SELECT DISTINCT cls, app FROM seeded
            WHERE app REGEXP '^[0-9]{7}$' AND app <> '0000000';
        CREATE INDEX class_app_key ON class_app (cls, app);
        CREATE TABLE selected AS
            SELECT DISTINCT c.cls, r.ndc FROM rebate_latest r JOIN class_rule c
            WHERE r.ndc IN (SELECT ndc FROM il_util)
              AND NOT (r.name REGEXP c.excl)
              AND (EXISTS (SELECT 1 FROM seeded s WHERE s.cls = c.cls AND s.ndc = r.ndc)
                   OR EXISTS (SELECT 1 FROM class_app a WHERE a.cls = c.cls AND a.app = r.app));
    """)
    out = {}
    for cls, rx, cents in db.execute(
            "SELECT s.cls, SUM(u.rx), SUM(u.total_cents) FROM il_util u JOIN selected s ON s.ndc = u.ndc "
            "WHERE u.state = 'IL' AND u.year = 2024 AND u.util_type IN ('FFSU', 'MCOU') AND u.suppressed <> 'true' "
            "GROUP BY s.cls ORDER BY s.cls"):
        out[cls] = (int(rx), cents_to_amount(cents))
    return out


def illinois_single_source(db):
    cats = []
    for r in csv_dicts(src('medicaid', 'drug_products_2024.csv'), encoding='latin-1'):
        cats.append((r['NDC'].strip(), to_int(r['Year']), to_int(r['Quarter']), r['Drug Category'].strip().upper()))
    make_table(db, 'il_drug_cat', ['ndc TEXT', 'year INTEGER', 'quarter INTEGER', 'category TEXT'], cats)
    db.execute('CREATE INDEX il_drug_cat_key ON il_drug_cat (ndc, year, quarter)')
    repeated = one(db, "SELECT COUNT(*) FROM (SELECT 1 FROM il_drug_cat GROUP BY ndc, year, quarter "
                       "HAVING COUNT(*) > 1)")
    if repeated:
        raise SystemExit('illinois: %d NDC quarters appear more than once in the product file' % repeated)
    cents = one(db, "SELECT SUM(u.total_cents) FROM il_util u "
                    "JOIN il_drug_cat p ON p.ndc = u.ndc AND p.year = u.year AND p.quarter = u.quarter "
                    "WHERE u.state = 'IL' AND u.year = 2024 AND u.util_type IN ('FFSU', 'MCOU') "
                    "AND u.suppressed <> 'true' AND p.category = 'S'")
    return cents_to_amount(cents)


def main():
    db = open_db()
    result = {}
    result['england_salbutamol_100mcg_pmdi_items_oct_2026'] = int(england_salbutamol(db))
    result['england_trust_adalimumab_mg_mar_2026'] = england_adalimumab(db)
    result['scotland_salbutamol_100mcg_pmdi_items_2026q3'] = int(scotland_salbutamol(db))
    result['northern_ireland_salbutamol_pmdi_items_oct_2026'] = int(northern_ireland_salbutamol(db))
    result['cardiff_and_vale_respiratory_items_2025_26'] = int(cardiff_respiratory(db))
    result['ireland_gms_persons_r03a_2023'] = int(ireland_r03a(db))
    result['se_vg_apixaban_dispensings_women75plus_2024'] = int(sweden_apixaban(db))
    result['no_women65_74_statin_users_2024'] = int(norway_statins(db))
    result['fr_bretagne_statin_persons_2024'] = int(france_statins(db))
    result['nl_women75plus_metformin_users_2025'] = int(netherlands_metformin(db))
    result['ema_human_biosimilars_authorised_2024'] = int(ema_biosimilars(db))
    result['dk_nordjylland_c10_prescriptions_age60plus_2024'] = int(denmark_c10(db))
    result['es_metformin_only_alta_presentations'] = int(spain_metformin(db))
    result['it_lombardia_class_a_statin_packs_2025'] = int(italy_statins(db))
    result['au_pbs_rpbs_services_item_2628h_oct2026'] = int(australia_rosuvastatin(db))
    result['nz_pharmac_lipid_modifying_pharmacodes_dec2026'] = int(newzealand_lipid(db))
    result['on_odb_apixaban_tab_dins_listed_2022'] = int(ontario_apixaban(db))
    result['jp_ndb_amlodipine5mg_tab_outpatient_fy2024'] = japan_amlodipine(db)
    result['tw_nhi_metformin500_ir_billed_qty_2024'] = taiwan_metformin(db)
    result['sg_hsa_atorvastatin_single_licences_2020_24'] = int(singapore_atorvastatin(db))
    result['hk_metformin_hcl_single_ingredient_permits'] = int(hongkong_metformin(db))
    result['stelara_351k_biosimilar_proper_names_nov2026'] = int(purplebook_stelara(db))
    result['tn_oxycodone_grams_retail_2025'] = tennessee_oxycodone(db)
    result['vanf_oct2026_antilipemic_entries'] = int(va_antilipemic(db))
    result['pa_opioid_dispensations_pharmacy_2024'] = int(pennsylvania_opioids(db))
    result['epoetin_alfa_iu_partb_ffs_2024'] = partb_epoetin(db)
    result['wy_counties_opioid_rate_above_state_2024'] = int(wyoming_counties(db))
    result['fr_bdpm_perindopril_only_marketed_65pct_presentations'] = int(france_perindopril(db))
    result['ch_swissmedic_progesterone_only_sequences'] = int(swiss_progesterone(db))
    result['fi_ltk_tacrolimus_higher_special_packages'] = int(finland_tacrolimus(db))
    result['ca_dpd_clindamycin_single_human_marketed_dins'] = int(canada_clindamycin(db))
    result['br_cmed_dipyrone_1g_tablet_generic_marketed_2025'] = int(brazil_dipyrone(db))
    result['se_oecd_a10b_sales_sek_2024'] = oecd_sweden_a10b(db)
    result['jp_levofloxacin_generic_codes_apr2027'] = int(japan_levofloxacin(db))
    result['tw_nhi_mefenamic_acid_permits_paid_20261201'] = int(taiwan_mefenamic(db))
    result['kr_rituximab_tertiary_drug_cost_2022_krw'] = int(korea_rituximab(db))
    result['kr_amlodipine_single_ingredient_codes'] = int(korea_amlodipine(db))
    result['dk_kolding_c10_prescriptions_under60_2024'] = int(denmark_kolding_under60(db))
    result['fr_bdpm_marketed_presentations_price_10000eur_plus'] = int(france_high_price(db))
    result['scotland_chlorphenamine_4mg_items_2026q3'] = int(scotland_chlorphenamine(db))
    result['vanf_oct2026_aminopenicillin_entries'] = int(va_aminopenicillins(db))
    result['ca_dpd_enoxaparin_100mg_ml_marketed_dins'] = int(canada_enoxaparin(db))
    il = illinois(db)
    result['illinois_single_source_amount_usd'] = illinois_single_source(db)
    result['illinois_oxycodone_ir_prescriptions'] = il['oxycodone'][0]
    result['illinois_oxycodone_ir_amount_usd'] = il['oxycodone'][1]
    result['illinois_irbesartan_prescriptions'] = il['irbesartan'][0]
    result['illinois_irbesartan_amount_usd'] = il['irbesartan'][1]
    result['illinois_minocycline_oral_prescriptions'] = il['minocycline'][0]
    result['illinois_minocycline_oral_amount_usd'] = il['minocycline'][1]
    folder = os.path.dirname(OUT)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(json.dumps(result, indent=2))
        f.write('\n')


if __name__ == '__main__':
    main()
