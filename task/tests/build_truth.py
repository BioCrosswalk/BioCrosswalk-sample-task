import csv
import gzip
import io
import json
import re
import subprocess
import sys
import unicodedata
import zipfile
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.etree import ElementTree

import openpyxl
import xlrd


def whole(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents(value):
    return float(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def dict_rows(path, encoding="utf-8", delimiter=","):
    with open(path, newline="", encoding=encoding) as handle:
        return list(csv.DictReader(handle, delimiter=delimiter))


PMDI_GENERIC_NAMES = {"Salbutamol 100micrograms/dose inhaler CFC free", "Salbutamol 100micrograms/dose inhaler"}
PMDI_GENERIC_FORMS = {"AP", "AA"}


def england_pmdi(data):
    rows = dict_rows(data / "nhsbsa_pca" / "pca_202610_bnf_chapter_03.csv")
    return sum(int(r["ITEMS"]) for r in rows
               if r["YEAR_MONTH"] == "202610" and r["BNF_CHEMICAL_SUBSTANCE_CODE"] == "0301011R0"
               and r["GENERIC_BNF_EQUIVALENT_NAME"] in PMDI_GENERIC_NAMES)


def england_adalimumab(data):
    strength = re.compile(r"(\d+(?:\.\d+)?)mg/(\d+(?:\.\d+)?)ml")
    total = Decimal(0)
    for r in dict_rows(data / "nhsbsa_scmd" / "scmd_final_202603_injection_products.csv"):
        if r["YEAR_MONTH"] != "202603" or "adalimumab" not in r["VMP_PRODUCT_NAME"].lower():
            continue
        if r["UNIT_OF_MEASURE_NAME"].strip().lower() != "ml":
            raise SystemExit("adalimumab quantity not in ml: " + r["UNIT_OF_MEASURE_NAME"])
        m = strength.search(r["VMP_PRODUCT_NAME"])
        total += Decimal(r["TOTAL_QUANITY_IN_VMP_UNIT"]) * Decimal(m.group(1)) / Decimal(m.group(2))
    return whole(total)


def scotland_pmdi(data):
    total = 0
    for r in dict_rows(data / "phs_scotland" / "hb_pitc2026_07_09_bnf_03.csv"):
        code = r["BNFItemCode"]
        if r["PaidDateMonth"] not in ("202607", "202608", "202609") or not code.startswith("0301011R0"):
            continue
        if code[13:15] in PMDI_GENERIC_FORMS:
            total += int(Decimal(r["NumberOfPaidItems"]))
    return total


def ni_pmdi(data):
    total = 0
    for r in dict_rows(data / "bso_northern_ireland" / "gp-prescribing-october-2026_bnf_chapter_3.csv", "cp1252"):
        if r["Year"] == "2026" and r["Month"] == "10" and r["VMP_NM"] in PMDI_GENERIC_NAMES:
            total += int(r["Total Items"])
    return total


def wales_respiratory(data):
    rows = dict_rows(data / "statswales" / "prescription-items-and-cost-by-area-gp-cluster-bnf-chapter-and-year-v2-en-gb.csv")
    hits = [r for r in rows if r["Data description"] == "Items (number)" and r["Area"] == "Cardiff and Vale University Health Board"
            and r["Area_hierarchy"] == "Wales" and r["BNF"] == "Respiratory System" and r["Year"] == "2025-26"]
    if len(hits) != 1:
        raise SystemExit("expected one Cardiff and Vale row, found %d" % len(hits))
    return whole(hits[0]["Data values"])


def px_statements(text):
    out, buf, quoted = [], [], False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch == ";" and not quoted:
            out.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    return out


def ireland_r03a(data):
    raw = (data / "cso_ireland" / "GMSA02.px").read_bytes().decode("utf-8-sig")
    head, body = re.split(r"(?m)^DATA=", raw, maxsplit=1)
    key_rx = re.compile(r'^([A-Z0-9-]+)(?:\[([a-z]+)\])?(?:\("(.*)"\))?$')
    token_rx = re.compile(r'"([^"]*)"|([^\s",;]+)')
    meta = {}
    for statement in px_statements(head):
        if not statement:
            continue
        key, value = statement.split("=", 1)
        m = key_rx.match(key.strip())
        if m.group(2):
            continue
        meta[(m.group(1), m.group(3))] = [a if a or not b else b for a, b in token_rx.findall(value)]
    variables = meta[("STUB", None)] + meta[("HEADING", None)]
    cells = [a if not b else b for a, b in token_rx.findall(body.split(";", 1)[0])]
    want = {"Statistic": "GMSA02C01", "Year": "2023", "Sex": "-", "HSE Health Regions": "Ireland",
            "Anatomical Therapeutic Chemical 3": "R03A", "Age Group": "-"}
    index = 0
    for v in variables:
        values = meta[("VALUES", v)]
        codes = meta.get(("CODES", v), values)
        index = index * len(values) + (codes.index(want[v]) if want[v] in codes else values.index(want[v]))
    return whole(cells[index])


def text_lines(raw):
    return [line for line in raw.replace("\r\n", "\n").split("\n") if line]


def semicolon_table(path):
    return [line.split(";") for line in text_lines(Path(path).read_bytes().decode("utf-8-sig"))]


def sweden_apixaban(data):
    folder = data / "socialstyrelsen_sweden"

    def code(name, label):
        hits = [r[0] for r in semicolon_table(folder / name)[1:] if r[1] == label]
        if len(hits) != 1:
            raise SystemExit("label %r matched %r" % (label, hits))
        return hits[0]

    region = int(code("lakemedel_meta_regioner.csv", "Västra Götalands län"))
    women = int(code("lakemedel_meta_kon.csv", "Kvinnor"))
    measure = int(code("lakemedel_meta_matt.csv", "Antal expedieringar"))
    apixaban = code("lakemedel_meta_ATC_B01.csv", "Apixaban")
    ages = {int(r[0]) for r in semicolon_table(folder / "lakemedel_meta_aldrar.csv")[1:] if r[1] in ("75-79", "80-84", "85+")}
    if len(ages) != 3:
        raise SystemExit("age codes not found")
    total = 0
    for r in semicolon_table(folder / "lakemedel_data_antal_expedieringar_2024_B01.csv")[1:]:
        if (int(r[0]), int(r[1]), int(r[2]), r[3], int(r[4])) == (measure, 2024, region, apixaban, women) and int(r[5]) in ages:
            total += int(r[6])
    return total


def norway_statins(data):
    rows = list(csv.reader(io.StringIO((data / "fhi_norway" / "lmr825_C10AA_B01AF_2023_2025.csv").read_bytes().decode("utf-8")), delimiter=";"))
    col = {h: i for i, h in enumerate(rows[0])}
    total = 0
    for r in rows[1:]:
        if r[col["ATC-kode"]].startswith("C10AA ") and r[col["Kjønn"]] == "Kvinne" and r[col["År"]] == "2024" \
                and r[col["Alder"]] in ("65 - 69 år", "70 - 74 år"):
            if r[col["FLAGG"]]:
                raise SystemExit("flagged cell")
            total += whole(r[col["Antall individ"]])
    return total


def french_number(text):
    return Decimal(text.replace(".", "").replace(",", "."))


def france_statins(data):
    raw = gzip.decompress((data / "cnam_open_medic" / "NB_2024_atc4_reg.CSV.gz").read_bytes())
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))
    col = {h: i for i, h in enumerate(rows[0])}
    hits = [r for r in rows[1:] if r[col["ATC4"]] == "C10AA" and r[col["BEN_REG"]] == "53"]
    if len(hits) != 1:
        raise SystemExit("expected one C10AA row for region 53")
    return whole(french_number(hits[0][col["nbc"]]))


def netherlands_metformin(data):
    text = (data / "gip_netherlands" / "gip_farmacie_zvw_lftgesl_2025_11052026.csv").read_bytes().decode("ascii")
    lines = text_lines(text)
    header = [h.strip() for h in lines[0].split("#")]
    col = {h: i for i, h in enumerate(header)}
    for line in lines[1:]:
        r = [f.strip() for f in line.split("#")]
        if r[col["atclaatst"]] == "A10BA02" and r[col["gesl"]] == "V" and r[col["lftkls"]] == "75 +":
            return int(r[col["gebruikers"]])
    raise SystemExit("Dutch row not found")


def ema_biosimilars(data):
    workbook = openpyxl.load_workbook(data / "ema" / "medicines-output-medicines-report_en.xlsx", read_only=True)
    rows = list(workbook[workbook.sheetnames[0]].iter_rows(values_only=True))
    start = next(i for i, r in enumerate(rows) if r and r[0] == "Category")
    header = [c for c in rows[start] if c is not None]
    col = {h: i for i, h in enumerate(header)}
    found = set()
    for r in rows[start + 1:]:
        if not r or r[col["Category"]] != "Human" or r[col["Biosimilar"]] != "Yes":
            continue
        granted = r[col["Marketing authorisation date"]]
        if isinstance(granted, str) and granted.strip():
            granted = datetime.strptime(granted.strip(), "%d/%m/%Y")
        if isinstance(granted, datetime) and granted.year == 2024:
            found.add(r[col["EMA product number"]])
    return len(found)


def denmark_c10(data):
    lines = text_lines((data / "statistics_denmark" / "MEDI1_2024_C10_bulk.csv").read_bytes().decode("utf-8"))
    header = lines[0].split(";")
    col = {h: i for i, h in enumerate(header)}
    group = "C10: Lipid-modificerende midler (kolesterolsænkende medicin)"
    for line in lines[1:]:
        r = line.split(";")
        if r[:5] == ["Region Nordjylland", "Recepter", group, "60 år og derover", "2024"]:
            return whole(r[col["INDHOLD"]].replace(",", "."))
    raise SystemExit("Danish cell not found")


def spain_metformin(data):
    rows = list(csv.reader(io.StringIO((data / "spain_nomenclator" / "20261223_Nomenclator_de_Facturacion.csv").read_bytes().decode("utf-8-sig"), newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    active = col["Principio activo o asociación de principios activos"]
    found = set()
    for r in rows[1:]:
        parts = [p.strip() for p in r[active].split(",") if p.strip()]
        if r[col["Estado"]] == "ALTA" and len(parts) == 1 and parts[0].split()[0] == "METFORMINA":
            found.add(r[col["Código Nacional"]])
    return len(found)


def italy_statins(data):
    with zipfile.ZipFile(data / "aifa_italy" / "dati_2025_260514.zip") as archive:
        member = archive.read(archive.namelist()[0])
    rows = list(csv.reader(io.StringIO(member.decode("latin-1"), newline=""), delimiter="|"))
    col = {h: i for i, h in enumerate(rows[0])}
    total = Decimal(0)
    months = set()
    for r in rows[1:]:
        if r[col["codreg"]] == "030" and r[col["atc4"]] == "C10AA" and r[col["anno"]] == "2025" and r[col["classe"]] == "A":
            months.add(r[col["mese"]])
            total += Decimal(r[col["numero_confezioni_convenzionata"]] or "0")
    if len(months) != 12:
        raise SystemExit("Lombardia months: %r" % sorted(months))
    return whole(total)


def australia_rosuvastatin(data):
    text = (data / "services_australia_pbs" / "october-2026-pbs-item-data.csv").read_bytes().decode("ascii")
    rows = list(csv.reader(io.StringIO(text)))
    start = next(i for i, r in enumerate(rows) if r and r[0] == "Year")
    col = {h: i for i, h in enumerate(rows[start])}
    total = Decimal(0)
    for r in rows[start + 1:]:
        if (r and r[col["Item Number"]] == "2628H" and r[col["Year"]] == "2026" and r[col["Month of Processing"]] == "October"
                and r[col["Scheme"]] in ("PBS", "RPBS")):
            total += Decimal(r[col["Services"]].replace(",", ""))
    return whole(total)


def nz_lipid_packs(data):
    ns = "{http://schedule.pharmac.govt.nz/2006/07/Schedule#}"
    root = ElementTree.parse(data / "pharmac_nz" / "Schedule_2026-12-01.xml").getroot()
    groups = [a2 for section in root.findall(ns + "Section") if section.get("ID") == "B"
              for a2 in section.iter(ns + "ATC2") if (a2.findtext(ns + "Name") or "").strip() == "Lipid-Modifying Agents"]
    if len(groups) != 1:
        raise SystemExit("expected one Lipid-Modifying Agents group in Section B")
    return len({pack.get("ID") for pack in groups[0].iter(ns + "Pack")})


def ontario_apixaban(data):
    path = data / "ontario_odb" / "moh-ontario-drug-benefit-odb-formulary-edition-43-data-extract-en-2026-11-26.xml"
    root = ElementTree.parse(path).getroot()
    found = set()
    for generic in root.iter("genericName"):
        if (generic.findtext("name") or "").strip() != "APIXABAN":
            continue
        for pcg9 in generic.iter("pcg9"):
            if (pcg9.findtext("dosageForm") or "").strip() != "Tab":
                continue
            for drug in pcg9.findall("drug"):
                if (drug.findtext("listingDate") or "").strip().startswith("2022-"):
                    found.add(drug.get("id"))
    return len(found)


def japan_amlodipine(data):
    folder = data / "mhlw_ndb_japan"
    total = Decimal(0)
    for name in ("【内服】外来（院内）_診療月別薬効分類別数量(公費含む).xlsx", "【内服】外来（院外）_診療月別薬効分類別数量(公費含む).xlsx"):
        workbook = openpyxl.load_workbook(folder / name, read_only=True, data_only=True)
        rows = list(workbook.worksheets[0].iter_rows(values_only=True))
        workbook.close()
        header = [str(h).replace("\n", "") if h is not None else None for h in rows[2]]
        col = {h: i for i, h in enumerate(header) if h}
        for r in rows[4:]:
            code = r[col["薬価基準収載医薬品コード"]]
            if isinstance(code, str) and code.startswith("2171022F2"):
                value = r[col["総計(処方数量)"]]
                if not isinstance(value, (int, float)):
                    raise SystemExit("suppressed twelve-month total for " + code)
                total += Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    return whole(total)


def taiwan_metformin(data):
    text = (data / "nhia_taiwan" / "A21030000I-E41005-003.csv").read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    group = "METFORMIN ， 一般錠劑膠囊劑 ， 500.00 MG"
    total = Decimal(0)
    for r in rows[1:]:
        if len(r) != 11:
            if "METFORMIN" in ",".join(r).upper():
                raise SystemExit("malformed metformin row")
            continue
        if r[col["費用年"]] == "113" and r[col["藥品分類分組名稱"]] == group:
            total += Decimal(r[col["醫令量_合計"]])
    return whole(total)


def singapore_atorvastatin(data):
    rows = list(csv.reader(io.StringIO((data / "hsa_singapore" / "ListingofRegisteredTherapeuticProducts.csv").read_bytes().decode("utf-8"), newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    found = set()
    for r in rows[1:]:
        parts = [p.strip() for p in r[col["Activeingredients"]].split("&&")]
        date = r[col["Approvaldate"]].strip().split("/")
        if len(parts) == 1 and "ATORVASTATIN" in parts[0].upper() and len(date) == 3 and date[2].isdigit() and 2020 <= int(date[2]) <= 2024:
            found.add(r[col["LicenceNo"]])
    return len(found)


def hong_kong_metformin(data):
    root = ElementTree.parse(data / "hk_drug_office" / "DrugList.xml").getroot()
    found = set()
    for drug in root.findall("drug"):
        ingredients = [(a.text or "").strip().lower() for a in drug.findall("activeIngs/activeIng")]
        if ingredients == ["metformin hydrochloride"]:
            found.add((drug.findtext("permitNo") or "").strip())
    return len(found)


def stelara_biosimilars(data):
    rows = list(csv.reader(io.StringIO((data / "fda_purple_book" / "purplebook-search-November-data-download.csv").read_bytes().decode("ascii"), newline="")))
    starts = [i for i, r in enumerate(rows) if r and r[0] == "N/R/U"]
    header = rows[starts[-1]]
    col = {h: i for i, h in enumerate(header) if h}
    names = set()
    for r in rows[starts[-1] + 1:]:
        r = r + [""] * (len(header) - len(r))
        if r[col["License Type"]].strip().startswith("351(k)") and r[col["Ref. Product Proprietary Name"]].strip().lower() == "stelara":
            names.add(r[col["Proper Name"]].strip().lower())
    return len(names)


def tennessee_oxycodone(data):
    text = subprocess.run(["pdftotext", "-layout", str(data / "dea_arcos" / "report_yr_2025.pdf"), "-"],
                          check=True, capture_output=True, text=True).stdout
    number = r"(-?[\d,]+(?:\.\d+)?)"
    row_rx = re.compile(r"^TENNESSEE\s+" + r"\s+".join([number] * 5) + r"$")
    report, drug, found = None, None, []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        m = re.search(r"REPORT (0\d) \(ORACLE\)", line)
        if m:
            report = m.group(1)
        m = re.match(r"^DRUG:\s+(\d{4}) - ", line)
        if m:
            drug = m.group(1)
        m = row_rx.match(line)
        if m and report == "02" and drug == "9143":
            found.append(Decimal(m.group(5).replace(",", "")))
    if len(set(found)) != 1:
        raise SystemExit("Tennessee oxycodone rows: %r" % found)
    return cents(found[0])


def va_antilipemic(data):
    return va_class_entries(data, "ANTILIPEMIC AGENTS")


def va_aminopenicillins(data):
    return va_class_entries(data, "PENICILLINS,AMINO DERIVATIVES")


def va_class_entries(data, class_name):
    book = xlrd.open_workbook(data / "va_formulary" / "VADrugClass2132012.xls")
    sheet = book.sheet_by_index(0)
    codes = {str(sheet.cell_value(i, 0)).strip() for i in range(1, sheet.nrows) if str(sheet.cell_value(i, 1)).strip() == class_name}
    workbook = openpyxl.load_workbook(data / "va_formulary" / "VA_National_Formulary_OCT_2026.xlsx", read_only=True, data_only=True)
    rows = [["" if v is None else str(v) for v in r] for r in workbook[workbook.sheetnames[0]].iter_rows(values_only=True)]
    start = next(i for i, r in enumerate(rows) if r and r[0].strip() == "VA Class")
    return sum(1 for r in rows[start + 1:] if r and r[0].strip() in codes)


def pennsylvania_opioids(data):
    rows = dict_rows(data / "pa_pdmp" / "rr54-ur6z_2024.csv", "ascii")
    hits = [r for r in rows if r["county_code_text"] == "00" and r["age_group"] == "All Ages" and r["gender"] == "All Genders"
            and r["year"] == "2024" and r["type_of_rate_or_count_measure"] == "Number of Dispensations (by pharmacy location)"]
    if sorted(r["time_period"] for r in hits) != ["2024 Q1", "2024 Q2", "2024 Q3", "2024 Q4"]:
        raise SystemExit("statewide quarters missing")
    return sum(int(r["rate_or_count"]) for r in hits)


def epoetin_units(data):
    total = 0
    for r in dict_rows(data / "cms_part_b_spending" / "DSD_PTB_RY26_P06_V10_DYT24_HCPCS-260602_level2.csv", "ascii"):
        if not r["Gnrc_Name"].lower().startswith("epoetin alfa"):
            continue
        sizes = re.findall(r"(\d+)\s*units", r["HCPCS_Desc"].lower())
        if len(sizes) != 1:
            raise SystemExit("unit size not readable: " + r["HCPCS_Desc"])
        total += Decimal(r["Tot_Dsg_Unts_2024"]) * int(sizes[0])
    return whole(total)


def wyoming_counties(data):
    rows = dict_rows(data / "cms_opioid_rates" / "OMT_MDCR_RY26_P04_V10_Y24_GEO_2024.csv", "ascii")
    overall = [r for r in rows if r["Year"] == "2024" and r["Breakout_Type"] == "Totals" and r["Breakout"] == "Overall"]
    state = [r for r in overall if r["Prscrbr_Geo_Lvl"] == "State" and r["Prscrbr_Geo_Cd"] == "56"]
    if len(state) != 1:
        raise SystemExit("expected one Wyoming state row")
    rate = Decimal(state[0]["Opioid_Prscrbng_Rate"])
    return sum(1 for r in overall if r["Prscrbr_Geo_Lvl"] == "County" and r["Prscrbr_Geo_Cd"].startswith("56")
               and r["Opioid_Prscrbng_Rate"] and Decimal(r["Opioid_Prscrbng_Rate"]) > rate)


def tab_lines(path, encoding):
    return [line.split("\t") for line in path.read_bytes().decode(encoding).splitlines()]


def unaccented_upper(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).upper()


def france_perindopril(data):
    folder = data / "ansm_bdpm"
    links = defaultdict(lambda: defaultdict(list))
    for r in tab_lines(folder / "CIS_COMPO_bdpm.txt", "cp1252"):
        links[r[0]][r[7].strip()].append("PERINDOPRIL" in unaccented_upper(r[3]))
    only = {cis for cis, groups in links.items() if all(any(flags) for flags in groups.values())}
    found = set()
    for r in tab_lines(folder / "CIS_CIP_bdpm.txt", "utf-8"):
        rates = {part.replace(" ", "") for part in r[8].split(";")}
        if r[0] in only and r[4] == "Déclaration de commercialisation" and "65%" in rates:
            found.add(r[6].strip())
    return len(found)


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def swiss_records(archive, member, tag):
    rows = []
    with archive.open(member) as handle:
        for _, element in ElementTree.iterparse(handle):
            if local_name(element.tag) == tag:
                rows.append({local_name(c.tag): (c.text or "").strip() for c in element})
                element.clear()
    return rows


def swiss_progesterone(data):
    with zipfile.ZipFile(data / "swissmedic_ogd" / "OGD_without_ATC-Codes_and_Adressen.zip") as archive:
        products = {r["ZULASSUNGSNUMMER"]: r for r in swiss_records(archive, "OGD-Praeparate.XML", "PRAEPARAT")}
        sequences = swiss_records(archive, "OGD-Sequenzen.XML", "SEQUENZ")
        progesterone = {r["STOFF_ID"] for r in swiss_records(archive, "OGD-Stoff-Synonyme.XML", "SYNONYME")
                        if r["STOFFSYNONYM"].lower() == "progesteronum"}
        actives = defaultdict(set)
        for r in swiss_records(archive, "OGD-Deklarationen.XML", "DEKLARATION"):
            if r["STOFFKATEGORIE"] == "WIRKS":
                actives[(r["ZULASSUNGSNUMMER"], r["SEQUENZNUMMER"])].add(r["STOFF_ID"])
    found = set()
    for s in sequences:
        key = (s["ZULASSUNGSNUMMER"], s["SEQUENZNUMMER"])
        if (products[key[0]]["VERWENDUNG"] == "HAM" and s["ZULASSUNGSART"] == "H" and s["ZULASSUNGSSTATUS"] == "Z"
                and actives[key] and actives[key] <= progesterone):
            found.add(key)
    return len(found)


KANTA = "{http://www.kanta.fi/skeemat/laaketietokanta/2022}"


def finland_tacrolimus(data):
    found = set()
    with zipfile.ZipFile(data / "kela_laaketietokanta" / "laaketietokanta2022-export-2026.025.zip") as archive:
        (member,) = archive.namelist()
        with archive.open(member) as handle:
            for _, element in ElementTree.iterparse(handle):
                if element.tag != KANTA + "Laakepakkaus":
                    continue
                ident = element.find(KANTA + "Yksilointitiedot")
                substances = [s.get("suomeksi") or "" for s in ident.findall(KANTA + "VaikuttavaAine/" + KANTA + "Laakeaine")]
                classes = {k.get("koodi") for k in element.findall(KANTA + "Korvausluokka")}
                if substances and all(s.startswith("takrolimuusi") for s in substances) and classes & {"YEK", "RRYEK"}:
                    found.add(ident.findtext(KANTA + "Yksilointitunnus").strip())
                element.clear()
    return len(found)


def canada_clindamycin(data):
    with zipfile.ZipFile(data / "health_canada_dpd" / "allfiles.zip") as archive:
        def table(name):
            return list(csv.reader(io.StringIO(archive.read(name).decode("utf-8"), newline="")))
        drugs = table("drug.txt")
        ingredients = defaultdict(list)
        for r in table("ingred.txt"):
            ingredients[r[0]].append(r[2].strip())
        current = {r[0] for r in table("status.txt") if r[1] == "Y" and r[2] == "MARKETED"}
    found = set()
    for r in drugs:
        names = ingredients[r[0]]
        if (r[2] == "Human" and r[0] in current and len(names) == 1
                and re.fullmatch(r"CLINDAMYCIN( .+)?", names[0])):
            found.add(r[3].strip())
    return len(found)


def brazil_dipyrone(data):
    text = (data / "anvisa_cmed" / "TA_PRECO_MEDICAMENTO.csv").read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))
    col = {h: i for i, h in enumerate(rows[0])}
    found = set()
    for r in rows[1:]:
        presentation = " ".join(r[col["APRESENTAÇÃO"]].replace("\xa0", " ").split())
        if (r[col["SUBSTÂNCIA"]].strip() in {"DIPIRONA", "DIPIRONA MONOIDRATADA"}
                and re.match(r"(1 ?G|1000 ?MG) COM\b", presentation)
                and r[col["TIPO DE PRODUTO (STATUS DO PRODUTO)"]].strip() == "Genérico"
                and r[col["COMERCIALIZAÇÃO 2025"]].strip() == "Sim"):
            found.add(r[col["CÓDIGO GGREM"]].strip())
    return len(found)


def sweden_a10b_sales(data):
    rows = dict_rows(data / "oecd_health_statistics" / "DF_PHMC_SALES.csv")
    cell = [r for r in rows if r["REF_AREA"] == "SWE" and r["MEASURE"] == "PH_SALES" and r["UNIT_MEASURE"] == "XDC"
            and r["PHARMACEUTICAL"] == "A10B" and r["TIME_PERIOD"] == "2024"]
    if len(cell) != 1:
        raise SystemExit("expected one Swedish A10B sales cell for 2024")
    return whole(Decimal(cell[0]["OBS_VALUE"]) * Decimal(10) ** int(cell[0]["UNIT_MULT"]))


ERA_START = {"R": 2018, "H": 1988}


def claimable_on(expiry, day):
    if not expiry:
        return True
    era, year, month, date = re.fullmatch(r"([RH])(\d+)\.(\d+)\.(\d+)まで", expiry.strip()).groups()
    return (ERA_START[era] + int(year), int(month), int(date)) >= day


def japan_levofloxacin(data):
    folder = data / "mhlw_price_list_japan"
    found = set()
    for name in ("tp20261215-01_01.xlsx", "tp20261215-01_02.xlsx", "tp20261204-01_03.xlsx", "tp20260401-01_04.xlsx"):
        workbook = openpyxl.load_workbook(folder / name, read_only=True, data_only=True)
        rows = list(workbook.worksheets[0].iter_rows(values_only=True))
        workbook.close()
        col = {h: i for i, h in enumerate(rows[0]) if h}
        for r in rows[1:]:
            if (r[col["成分名"]] == "レボフロキサシン水和物"
                    and r[col["診療報酬において加算等の算定対象となる後発医薬品"]] in ("後発品", "★")
                    and claimable_on(r[col["経過措置による使用期限"]], (2027, 4, 1))):
                found.add(r[col["薬価基準収載医薬品コード"]])
    return len(found)


def taiwan_mefenamic(data):
    text = (data / "nhia_drug_items_taiwan" / "A21030000I-E41001-001_atc_M.csv").read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    history = defaultdict(list)
    for r in rows[1:]:
        history[r[col["藥品代號"]]].append(r)
    permits = set()
    for code, periods in history.items():
        if not all(r[col["單複方"]] == "單方" and re.fullmatch(r"MEFENAMIC ACID [\d.]+ MG", r[col["成分"]].strip())
                   for r in periods):
            continue
        current = [r for r in periods if int(r[col["有效起日"]]) <= 1151201 <= int(r[col["有效迄日"]])]
        if len(current) > 1:
            raise SystemExit("overlapping price periods for " + code)
        if current and current[0][col["支付價"]].strip() != "-" and Decimal(current[0][col["支付價"]]) > 0:
            permits.add(re.search(r"licId=(\d+)", current[0][col["藥品代碼超連結"]]).group(1))
    return len(permits)


def hira_ingredient_names(data):
    text = (data / "hira_korea" / "HIRA_drug_price_master_main_ingredient_20261105.csv").read_bytes().decode("cp949")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    names = defaultdict(set)
    for r in rows[1:]:
        names[r[col["일반명코드"]]].add(r[col["일반명"]].strip().lower())
    return names


def korea_rituximab(data):
    codes = {code for code, names in hira_ingredient_names(data).items() if names == {"rituximab"}}
    text = (data / "nhis_korea" / "NHIS_antineoplastic_drug_cost_by_institution_type_20221231.csv").read_bytes().decode("cp949")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    col = {h: i for i, h in enumerate(rows[0])}
    total = 0
    for r in rows[1:]:
        if r[col["약제주성분코드"]] in codes and r[col["진료년도"]] == "2022" and r[col["요양기관종별"]] == "상급종합병원":
            total += int(r[col["약품비(천원)"]])
    return total * 1000


def korea_amlodipine(data):
    return sum(1 for names in hira_ingredient_names(data).values() if all(n.startswith("amlodipine") for n in names))


def denmark_kolding_under60(data):
    cells = {}
    for line in text_lines((data / "statistics_denmark" / "MEDI1_2024_C10_bulk.csv").read_bytes().decode("utf-8"))[1:]:
        r = line.split(";")
        if r[0] == "Kolding" and r[1] == "Recepter" and r[2].startswith("C10:") and r[4] == "2024":
            cells[r[3]] = r[5]
    total, older = (Decimal(cells[age].replace(",", ".")) for age in ("Alder i alt", "60 år og derover"))
    return whole(total - older)


def bdpm_price(text):
    text = text.strip()
    if not text:
        return None
    units, hundredths = text.rsplit(",", 1)
    return Decimal(units.replace(",", "") + "." + hundredths)


def france_high_price(data):
    found = set()
    for r in tab_lines(data / "ansm_bdpm" / "CIS_CIP_bdpm.txt", "utf-8"):
        price = bdpm_price(r[9])
        if r[3] == "Présentation active" and r[4] == "Déclaration de commercialisation" and price is not None and price >= 10000:
            found.add(r[6].strip())
    return len(found)


def scotland_chlorphenamine(data):
    target = "942911000001100"
    rows = dict_rows(data / "phs_scotland" / "hb_pitc2026_07_09_bnf_03.csv")
    bnf = {r["BNFItemCode"] for r in rows if r["DMDCode"] == target}
    full = {r["DMDCode"] for r in rows if r["BNFItemCode"] in bnf and r["DMDCode"].isdigit()}

    def repaired(code):
        m = re.fullmatch(r"(\d)\.(\d+)E\+(\d+)", code)
        if not m:
            return code
        hits = {c for c in full if len(c) == int(m.group(3)) + 1 and c.startswith(m.group(1) + m.group(2))}
        if len(hits) != 1:
            raise SystemExit("cannot repair the dm+d code " + code)
        return hits.pop()
    return sum(int(Decimal(r["NumberOfPaidItems"])) for r in rows if r["BNFItemCode"] in bnf
               and r["PaidDateMonth"] in ("202607", "202608", "202609") and repaired(r["DMDCode"]) == target)


def canada_enoxaparin(data):
    with zipfile.ZipFile(data / "health_canada_dpd" / "allfiles.zip") as archive:
        def table(name):
            return list(csv.reader(io.StringIO(archive.read(name).decode("utf-8"), newline="")))
        drugs = table("drug.txt")
        ingredients = defaultdict(list)
        for r in table("ingred.txt"):
            ingredients[r[0]].append(r)
        current = {r[0] for r in table("status.txt") if r[1] == "Y" and r[2] == "MARKETED"}
    found = set()
    for r in drugs:
        parts = ingredients[r[0]]
        if r[2] != "Human" or r[0] not in current or len(parts) != 1 or parts[0][2].strip() != "ENOXAPARIN SODIUM":
            continue
        strength, unit, volume, per = parts[0][4].strip(), parts[0][5].strip(), parts[0][7].strip(), parts[0][9].strip()
        if unit == "MG" and per == "ML" and Decimal(strength) / (Decimal(volume) if volume else Decimal(1)) == 100:
            found.add(r[3].strip())
    return len(found)


SECOND_INGREDIENT = r"&|\+|\bw/|\band\b|\bwith\b|\d+(\.\d+)?\s*(mg|mcg)?\s*[/;-]\s*\d+(\.\d+)?\s*(mg|mcg)\b"
ILLINOIS = {
    "oxycodone_ir": (
        re.compile(r"oxycodone|roxicodone|oxaydo|roxybond", re.I),
        re.compile(r"\bER\b|\bCR\b|\bSR\b|\bXR\b|\bXL\b|extended|controlled|sustained|contin|xtampza|12\s*-?\s*h(ou)?r"
                   r"|acetaminophen|apap|\bacet\b|aspirin|\basa\b|ibuprofen|naloxone|naltrexone|inject|\binj\b|supposit|rectal|"
                   + SECOND_INGREDIENT, re.I),
    ),
    "irbesartan": (
        re.compile(r"irbesartan|avapro", re.I),
        re.compile(r"hctz|\bhct\b|hydrochlorothiazide|avalide|" + SECOND_INGREDIENT, re.I),
    ),
    "minocycline_oral": (
        re.compile(r"minocycline|minocin|solodyn|minolira|ximino|dynacin", re.I),
        re.compile(r"inj|powder|i\.v|\biv\b|intraven|infusion|\bvial|foam|amzeeq|zilxi|arestin|microsphere|topical|\bgel\b|cream"
                   r"|ointment|periodont|" + SECOND_INGREDIENT, re.I),
    ),
}


def real_application(number):
    return re.fullmatch(r"\d{7}", number) is not None and number != "0000000"


def illinois_products(data):
    latest = {}
    for r in dict_rows(data / "medicaid" / "drug_products_2024.csv", "latin-1"):
        old = latest.get(r["NDC"])
        if old is None or (old["Year"], old["Quarter"]) < (r["Year"], r["Quarter"]):
            latest[r["NDC"]] = r
    return latest


def illinois_use(data):
    use = defaultdict(lambda: [0, Decimal(0)])
    for r in dict_rows(data / "medicaid" / "sdud_2024_illinois.csv", "latin-1"):
        if r["State"] != "IL" or r["Year"] != "2024" or r["Suppression Used"].strip().lower() == "true":
            continue
        use[r["NDC"]][0] += int(r["Number of Prescriptions"])
        use[r["NDC"]][1] += Decimal(r["Total Amount Reimbursed"])
    return use


def illinois_class(latest, use, include, exclude):
    name = lambda n: latest[n]["FDA Product Name"]
    seed = {n for n in latest if include.search(name(n)) and not exclude.search(name(n))}
    applications = {latest[n]["FDA Application Number"] for n in seed if real_application(latest[n]["FDA Application Number"])}
    products = {(latest[n]["Labeler Code"], latest[n]["Product Code"]) for n in seed}
    chosen = set()
    for n in use:
        if n not in latest or exclude.search(name(n)):
            continue
        r = latest[n]
        if n in seed or r["FDA Application Number"] in applications or (r["Labeler Code"], r["Product Code"]) in products:
            chosen.add(n)
    return sum(use[n][0] for n in chosen), sum((use[n][1] for n in chosen), Decimal(0))


def illinois_single_source(data):
    category = {(r["NDC"], r["Year"], r["Quarter"]): r["Drug Category"].strip()
                for r in dict_rows(data / "medicaid" / "drug_products_2024.csv", "latin-1")}
    total = Decimal(0)
    for r in dict_rows(data / "medicaid" / "sdud_2024_illinois.csv", "latin-1"):
        if r["State"] != "IL" or r["Year"] != "2024" or r["Suppression Used"].strip().lower() == "true":
            continue
        if category.get((r["NDC"], r["Year"], r["Quarter"])) == "S":
            total += Decimal(r["Total Amount Reimbursed"])
    return cents(total)


def illinois(data):
    latest = illinois_products(data)
    use = illinois_use(data)
    out = {}
    for key, (include, exclude) in ILLINOIS.items():
        prescriptions, amount = illinois_class(latest, use, include, exclude)
        out[key] = (prescriptions, cents(amount))
    return out


def answer(data):
    il = illinois(data)
    return {
        "england_salbutamol_100mcg_pmdi_items_oct_2026": england_pmdi(data),
        "england_trust_adalimumab_mg_mar_2026": england_adalimumab(data),
        "scotland_salbutamol_100mcg_pmdi_items_2026q3": scotland_pmdi(data),
        "northern_ireland_salbutamol_pmdi_items_oct_2026": ni_pmdi(data),
        "cardiff_and_vale_respiratory_items_2025_26": wales_respiratory(data),
        "ireland_gms_persons_r03a_2023": ireland_r03a(data),
        "se_vg_apixaban_dispensings_women75plus_2024": sweden_apixaban(data),
        "no_women65_74_statin_users_2024": norway_statins(data),
        "fr_bretagne_statin_persons_2024": france_statins(data),
        "nl_women75plus_metformin_users_2025": netherlands_metformin(data),
        "ema_human_biosimilars_authorised_2024": ema_biosimilars(data),
        "dk_nordjylland_c10_prescriptions_age60plus_2024": denmark_c10(data),
        "es_metformin_only_alta_presentations": spain_metformin(data),
        "it_lombardia_class_a_statin_packs_2025": italy_statins(data),
        "au_pbs_rpbs_services_item_2628h_oct2026": australia_rosuvastatin(data),
        "nz_pharmac_lipid_modifying_pharmacodes_dec2026": nz_lipid_packs(data),
        "on_odb_apixaban_tab_dins_listed_2022": ontario_apixaban(data),
        "jp_ndb_amlodipine5mg_tab_outpatient_fy2024": japan_amlodipine(data),
        "tw_nhi_metformin500_ir_billed_qty_2024": taiwan_metformin(data),
        "sg_hsa_atorvastatin_single_licences_2020_24": singapore_atorvastatin(data),
        "hk_metformin_hcl_single_ingredient_permits": hong_kong_metformin(data),
        "stelara_351k_biosimilar_proper_names_nov2026": stelara_biosimilars(data),
        "tn_oxycodone_grams_retail_2025": tennessee_oxycodone(data),
        "vanf_oct2026_antilipemic_entries": va_antilipemic(data),
        "pa_opioid_dispensations_pharmacy_2024": pennsylvania_opioids(data),
        "epoetin_alfa_iu_partb_ffs_2024": epoetin_units(data),
        "wy_counties_opioid_rate_above_state_2024": wyoming_counties(data),
        "fr_bdpm_perindopril_only_marketed_65pct_presentations": france_perindopril(data),
        "ch_swissmedic_progesterone_only_sequences": swiss_progesterone(data),
        "fi_ltk_tacrolimus_higher_special_packages": finland_tacrolimus(data),
        "ca_dpd_clindamycin_single_human_marketed_dins": canada_clindamycin(data),
        "br_cmed_dipyrone_1g_tablet_generic_marketed_2025": brazil_dipyrone(data),
        "se_oecd_a10b_sales_sek_2024": sweden_a10b_sales(data),
        "jp_levofloxacin_generic_codes_apr2027": japan_levofloxacin(data),
        "tw_nhi_mefenamic_acid_permits_paid_20261201": taiwan_mefenamic(data),
        "kr_rituximab_tertiary_drug_cost_2022_krw": korea_rituximab(data),
        "kr_amlodipine_single_ingredient_codes": korea_amlodipine(data),
        "dk_kolding_c10_prescriptions_under60_2024": denmark_kolding_under60(data),
        "fr_bdpm_marketed_presentations_price_10000eur_plus": france_high_price(data),
        "scotland_chlorphenamine_4mg_items_2026q3": scotland_chlorphenamine(data),
        "vanf_oct2026_aminopenicillin_entries": va_aminopenicillins(data),
        "ca_dpd_enoxaparin_100mg_ml_marketed_dins": canada_enoxaparin(data),
        "illinois_single_source_amount_usd": illinois_single_source(data),
        "illinois_oxycodone_ir_prescriptions": il["oxycodone_ir"][0],
        "illinois_oxycodone_ir_amount_usd": il["oxycodone_ir"][1],
        "illinois_irbesartan_prescriptions": il["irbesartan"][0],
        "illinois_irbesartan_amount_usd": il["irbesartan"][1],
        "illinois_minocycline_oral_prescriptions": il["minocycline_oral"][0],
        "illinois_minocycline_oral_amount_usd": il["minocycline_oral"][1],
    }


VERIFIER_MARKER = "verifier-only-c36493d45b698781"
NUMBER_TOLERANCE = {
    "england_trust_adalimumab_mg_mar_2026": 1,
    "jp_ndb_amlodipine5mg_tab_outpatient_fy2024": 1,
    "tw_nhi_metformin500_ir_billed_qty_2024": 1,
    "epoetin_alfa_iu_partb_ffs_2024": 1,
    "se_oecd_a10b_sales_sek_2024": 1,
    "tn_oxycodone_grams_retail_2025": 0.05,
    "illinois_single_source_amount_usd": 0.05,
    "illinois_oxycodone_ir_amount_usd": 0.02,
    "illinois_irbesartan_amount_usd": 0.02,
    "illinois_minocycline_oral_amount_usd": 0.02,
}
CRUX_KEYS = {
    "oxycodone_ir": ("illinois_oxycodone_ir_prescriptions", "illinois_oxycodone_ir_amount_usd"),
    "irbesartan": ("illinois_irbesartan_prescriptions", "illinois_irbesartan_amount_usd"),
    "minocycline_oral": ("illinois_minocycline_oral_prescriptions", "illinois_minocycline_oral_amount_usd"),
}


def name_route(data):
    latest = illinois_products(data)
    use = illinois_use(data)
    out = {}
    for key, (include, exclude) in ILLINOIS.items():
        chosen = {n for n in use if n in latest and include.search(latest[n]["FDA Product Name"])
                  and not exclude.search(latest[n]["FDA Product Name"])}
        out[key] = (sum(use[n][0] for n in chosen), cents(sum((use[n][1] for n in chosen), Decimal(0))))
    return out


LEGACY_PMDI = "Salbutamol 100micrograms/dose inhaler"
EXPECTED_LEGACY = {"england_items": 4, "scotland_generic_items": 20, "scotland_brand_items": 0, "northern_ireland_rows": 0}
LINKED_ONLY = {"00406055201", "10702000801", "33342004710", "33342004810", "00591569550", "65862020901", "65862021001"}
COUNTED = {
    "oxycodone_ir": {
        "00054039063", "00406055201", "00406055262", "00406851001", "00406851501", "00406852001", "00406853001", "00406855605",
        "00904667840", "10702000801", "10702000850", "10702000901", "10702000950", "10702001801", "10702001850", "10702002301",
        "10702005601", "10702005650", "10702005701", "10702005750", "42858000201", "42858000301", "42858000401", "42858000501",
        "47781026305", "47781026401", "47781026501", "62559015116", "62559016701", "64380025901", "64950035450", "65162004710",
        "65162004750", "65162004810", "65162004910", "65162005110",
    },
    "irbesartan": {
        "31722072930", "31722072990", "31722073030", "31722073090", "31722073130", "31722073190", "33342004707", "33342004710",
        "33342004810", "33342004910", "42658012204", "42658012304", "43547037409", "43547037503", "43547037509", "43547037609",
        "62332004390",
    },
    "minocycline_oral": {
        "00591569550", "13668048201", "13668048301", "13668048405", "13668048450", "13668048501", "13668048750", "57664085385",
        "59651033701", "59651033950", "65862020901", "65862021001", "65862021105", "65862021150", "68382031601", "68382031818",
    },
}


def uk_legacy_rows(data):
    england = sum(int(r["ITEMS"]) for r in dict_rows(data / "nhsbsa_pca" / "pca_202610_bnf_chapter_03.csv")
                  if r["YEAR_MONTH"] == "202610" and r["BNF_CHEMICAL_SUBSTANCE_CODE"] == "0301011R0"
                  and r["GENERIC_BNF_EQUIVALENT_NAME"] == LEGACY_PMDI)
    generic = brand = 0
    for r in dict_rows(data / "phs_scotland" / "hb_pitc2026_07_09_bnf_03.csv"):
        code = r["BNFItemCode"]
        if r["PaidDateMonth"] in ("202607", "202608", "202609") and code.startswith("0301011R0") and code[13:15] == "AA":
            if code[9:11] == "AA":
                generic += int(Decimal(r["NumberOfPaidItems"]))
            else:
                brand += int(Decimal(r["NumberOfPaidItems"]))
    ni = sum(1 for r in dict_rows(data / "bso_northern_ireland" / "gp-prescribing-october-2026_bnf_chapter_3.csv", "cp1252")
             if r["Year"] == "2026" and r["Month"] == "10" and r["VMP_NM"] == LEGACY_PMDI)
    return {"england_items": england, "scotland_generic_items": generic, "scotland_brand_items": brand, "northern_ireland_rows": ni}


def illinois_candidates(data):
    latest = illinois_products(data)
    use = illinois_use(data)
    present = {r["NDC"] for r in dict_rows(data / "medicaid" / "sdud_2024_illinois.csv", "latin-1")
               if r["State"] == "IL" and r["Year"] == "2024"}
    report = {}
    for key, (include, exclude) in ILLINOIS.items():
        name = lambda n: latest[n]["FDA Product Name"]
        seed = {n for n in latest if include.search(name(n)) and not exclude.search(name(n))}
        applications = {latest[n]["FDA Application Number"] for n in seed if real_application(latest[n]["FDA Application Number"])}
        products = {(latest[n]["Labeler Code"], latest[n]["Product Code"]) for n in seed}
        rows = []
        for n in sorted(present & set(latest)):
            r = latest[n]
            links = [label for label, hit in (("name_match", include.search(name(n)) is not None),
                                              ("application_link", r["FDA Application Number"] in applications),
                                              ("labeler_product_link", (r["Labeler Code"], r["Product Code"]) in products)) if hit]
            if not links:
                continue
            terms = list(dict.fromkeys(m.group(0) for m in exclude.finditer(name(n))))
            if terms:
                disposition = "excluded_by_name_terms: " + ", ".join(terms)
            elif n not in use:
                disposition = "all_illinois_rows_suppressed"
            else:
                disposition = "counted_in_class"
            rows.append({"ndc": n, "name": name(n), "application": r["FDA Application Number"], "linked_by": links,
                         "disposition": disposition, "prescriptions": use[n][0] if n in use else 0,
                         "amount_usd": str(cents(use[n][1])) if n in use else "0.00"})
        report[key] = rows
    return report


def main():
    data, target = Path(sys.argv[1]), Path(sys.argv[2])
    legacy = uk_legacy_rows(data)
    if legacy != EXPECTED_LEGACY:
        raise SystemExit("legacy salbutamol inhaler rows changed: %r" % legacy)
    items = {}
    for key, value in answer(data).items():
        if key in NUMBER_TOLERANCE:
            items[key] = {"kind": "number", "value": value, "crux": False, "tol_abs": NUMBER_TOLERANCE[key]}
        else:
            items[key] = {"kind": "integer", "value": value, "crux": False}
    for cls, (count_key, amount_key) in CRUX_KEYS.items():
        familiar = name_route(data)[cls]
        items[count_key].update(crux=True, familiar=familiar[0])
        items[amount_key].update(crux=True, familiar=familiar[1])
    candidates = illinois_candidates(data)
    linked_only = set()
    for cls, (count_key, amount_key) in CRUX_KEYS.items():
        counted = [row for row in candidates[cls] if row["disposition"] == "counted_in_class"]
        if sum(row["prescriptions"] for row in counted) != items[count_key]["value"]:
            raise SystemExit("candidate prescriptions disagree with the truth for " + cls)
        if sum(Decimal(row["amount_usd"]) for row in counted) != Decimal(str(items[amount_key]["value"])):
            raise SystemExit("candidate amounts disagree with the truth for " + cls)
        linked_only |= {row["ndc"] for row in counted if "name_match" not in row["linked_by"]}
        changed = {row["ndc"] for row in counted} ^ COUNTED[cls]
        if changed:
            raise SystemExit("the counted NDCs changed for %s: %r" % (cls, sorted(changed)))
    if linked_only != LINKED_ONLY:
        raise SystemExit("the links add other NDCs than the seven named ones: %r" % sorted(linked_only))
    truth = {"marker": VERIFIER_MARKER, "deliverable": "answer.json", "items": items}
    target.write_text(json.dumps(truth, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    audit = {"uk_legacy_salbutamol_inhaler_rows": legacy, "illinois_candidates": candidates}
    (target.parent / "illinois_candidates.json").write_text(json.dumps(audit, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
