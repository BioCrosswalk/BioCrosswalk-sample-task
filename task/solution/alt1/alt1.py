#!/usr/bin/env python3
import glob
import json
import os
import re
import sys
import warnings
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import parse_qs, urlsplit

import pandas as pd
from lxml import etree
from pypdf import PdfReader

warnings.simplefilter("ignore")


def whole_half_up(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents_half_up(value):
    return float(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def text_frame(path, **kwargs):
    return pd.read_csv(path, dtype=str, keep_default_na=False, **kwargs)


def stripped(series):
    return series.astype(str).str.strip()


def frame_from_header_row(raw, first_cell):
    hits = raw.index[stripped(raw.iloc[:, 0]) == first_cell]
    top = hits[0]
    body = raw.iloc[top + 1:].copy()
    body.columns = [re.sub(r"\s+", "", str(c)) for c in raw.loc[top]]
    return body.reset_index(drop=True)


def england_salbutamol(root):
    df = text_frame(os.path.join(root, "nhsbsa_pca", "pca_202610_bnf_chapter_03.csv"))
    df = df[stripped(df["YEAR_MONTH"]) == "202610"]
    generic = stripped(df["GENERIC_BNF_EQUIVALENT_NAME"])
    pmdi = generic.str.fullmatch(r"Salbutamol 100micrograms/dose inhaler( CFC free)?", case=False)
    chem = stripped(df["BNF_CHEMICAL_SUBSTANCE_CODE"]) == "0301011R0"
    return int(pd.to_numeric(df.loc[pmdi & chem, "ITEMS"]).sum())


def england_adalimumab(root):
    df = text_frame(os.path.join(root, "nhsbsa_scmd", "scmd_final_202603_injection_products.csv"))
    df = df[stripped(df["YEAR_MONTH"]) == "202603"]
    ada = df[stripped(df["VMP_PRODUCT_NAME"]).str.match(r"(?i)adalimumab\b")].copy()
    strength = ada["VMP_PRODUCT_NAME"].str.extract(r"(?i)(\d+(?:\.\d+)?)\s*mg\s*/\s*(\d+(?:\.\d+)?)\s*ml")
    ada["mg"] = strength[0]
    ada["ml"] = strength[1]
    total = Decimal(0)
    for qty, unit, mg, ml in ada[["TOTAL_QUANITY_IN_VMP_UNIT", "UNIT_OF_MEASURE_NAME", "mg", "ml"]].itertuples(index=False):
        quantity = Decimal(qty.strip())
        if unit.strip().upper() in ("ML", "MILLILITRE", "MILLILITER"):
            total += quantity * Decimal(mg) / Decimal(ml)
        else:
            total += quantity * Decimal(mg)
    return whole_half_up(total)


def scotland_salbutamol(root):
    df = text_frame(os.path.join(root, "phs_scotland", "hb_pitc2026_07_09_bnf_03.csv"))
    df = df[stripped(df["PaidDateMonth"]).isin(["202607", "202608", "202609"])]
    code = stripped(df["BNFItemCode"])
    sal = df[code.str.startswith("0301011R0") & (code.str.len() == 15)].copy()
    sal["code"] = stripped(sal["BNFItemCode"])
    sal["equivalent"] = sal["code"].str[:9] + "AA" + sal["code"].str[13:15] + sal["code"].str[13:15]
    generics = sal[sal["code"].str[9:11] == "AA"]
    pmdi_desc = stripped(generics["BNFItemDescription"]).str.fullmatch(
        r"SALBUTAMOL 100MICROGRAMS/DOSE INHALER( CFC FREE)?", case=False)
    pmdi_codes = set(generics.loc[pmdi_desc, "code"])
    chosen = sal[sal["equivalent"].isin(pmdi_codes)]
    return int(pd.to_numeric(chosen["NumberOfPaidItems"]).sum())


def scotland_chlorphenamine(root):
    target = "942911000001100"
    df = text_frame(os.path.join(root, "phs_scotland", "hb_pitc2026_07_09_bnf_03.csv"))
    df = df[stripped(df["PaidDateMonth"]).isin(["202607", "202608", "202609"])].copy()
    df["bnf"] = stripped(df["BNFItemCode"])
    df["dmd"] = stripped(df["DMDCode"])
    mangled = df["dmd"].str.fullmatch(r"\d(?:\.\d+)?[eE]\+\d+")
    keys = df.loc[mangled, ["bnf", "dmd"]].drop_duplicates()
    sci = keys["dmd"].str.extract(r"^(\d)(?:\.(\d+))?[eE]\+(\d+)$")
    keys["prefix"] = sci[0] + sci[1].fillna("")
    keys["width"] = sci[2].astype(int) + 1
    full = df.loc[df["dmd"].str.fullmatch(r"\d+"), ["bnf", "dmd"]].drop_duplicates().rename(columns={"dmd": "full"})
    pairs = keys.merge(full, on="bnf")
    fits = [f.startswith(p) and len(f) == w for f, p, w in zip(pairs["full"], pairs["prefix"], pairs["width"])]
    pairs = pairs[fits].drop_duplicates(["bnf", "dmd", "full"])
    pairs = pairs[~pairs.duplicated(["bnf", "dmd"], keep=False)]
    repair = dict(zip(zip(pairs["bnf"], pairs["dmd"]), pairs["full"]))
    for bnf, dmd, prefix, width in keys[["bnf", "dmd", "prefix", "width"]].itertuples(index=False):
        if (bnf, dmd) not in repair and target.startswith(prefix) and len(target) == width:
            raise ValueError("scotland: cannot repair dm+d code %s under BNF %s" % (dmd, bnf))
    df["code"] = [repair.get((b, d), d) for b, d in zip(df["bnf"], df["dmd"])]
    return int(pd.to_numeric(df.loc[df["code"] == target, "NumberOfPaidItems"]).sum())


def northern_ireland_salbutamol(root):
    path = os.path.join(root, "bso_northern_ireland", "gp-prescribing-october-2026_bnf_chapter_3.csv")
    df = text_frame(path, encoding="cp1252")
    df = df[stripped(df["Practice"]) != ""]
    df = df[(stripped(df["Year"]) == "2026") & (stripped(df["Month"]) == "10")]
    vmp = stripped(df["VMP_NM"])
    pmdi = vmp.str.fullmatch(r"Salbutamol 100micrograms/dose inhaler( CFC free)?", case=False)
    return int(pd.to_numeric(df.loc[pmdi, "Total Items"]).sum())


def cardiff_respiratory(root):
    path = os.path.join(root, "statswales",
                        "prescription-items-and-cost-by-area-gp-cluster-bnf-chapter-and-year-v2-en-gb.csv")
    df = text_frame(path)
    mask = (
        (stripped(df["Data description"]) == "Items (number)")
        & (stripped(df["Area"]) == "Cardiff and Vale University Health Board")
        & (stripped(df["BNF"]) == "Respiratory System")
        & (stripped(df["Year"]) == "2025-26")
    )
    values = pd.to_numeric(df.loc[mask, "Data values"]).drop_duplicates()
    if len(values) != 1:
        raise ValueError("cardiff")
    return whole_half_up(str(values.iloc[0]))


def px_statements(header_text):
    parts = []
    buf = []
    quoted = False
    for ch in header_text:
        if ch == '"':
            quoted = not quoted
        if ch == ";" and not quoted:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    meta = {}
    for part in parts:
        m = re.match(r'^([A-Z0-9-]+)(?:\("([^"]*)"\))?\s*=\s*(.*)$', part, re.S)
        if m:
            meta[(m.group(1), m.group(2))] = re.findall(r'"([^"]*)"', m.group(3)) or [m.group(3).strip()]
    return meta


def read_px(path):
    text = open(path, encoding="utf-8-sig").read()
    split = re.search(r"(?m)^DATA=", text)
    meta = px_statements(text[:split.start()])
    body = text[split.end():].split(";")[0]
    cells = re.findall(r'"[^"]*"|[^\s"]+', body)
    dims = meta[("STUB", None)] + meta[("HEADING", None)]
    levels = []
    for dim in dims:
        levels.append(meta.get(("CODES", dim), meta[("VALUES", dim)]))
    index = pd.MultiIndex.from_product(levels, names=dims)
    if len(index) != len(cells):
        raise ValueError("px size")
    values = pd.to_numeric(pd.Series([c.strip('"') for c in cells], index=index), errors="coerce")
    return values, meta


def ireland_r03a(root):
    values, meta = read_px(os.path.join(root, "cso_ireland", "GMSA02.px"))
    frame = values.rename("value").reset_index()
    stat_labels = meta[("VALUES", "Statistic")]
    stat_codes = meta[("CODES", "Statistic")]
    persons = [c for c, lab in zip(stat_codes, stat_labels) if lab.lower().startswith("persons")][0]
    sexes = dict(zip(meta[("VALUES", "Sex")], meta[("CODES", "Sex")]))
    regions = dict(zip(meta[("VALUES", "HSE Health Regions")], meta[("CODES", "HSE Health Regions")]))
    ages = dict(zip(meta[("VALUES", "Age Group")], meta[("CODES", "Age Group")]))
    mask = (
        (frame["Statistic"] == persons)
        & (frame["Year"] == "2023")
        & (frame["Sex"] == sexes["All sexes"])
        & (frame["HSE Health Regions"] == regions["Ireland"])
        & (frame["Anatomical Therapeutic Chemical 3"] == "R03A")
        & (frame["Age Group"] == ages["All ages"])
    )
    picked = frame.loc[mask, "value"]
    if len(picked) != 1 or picked.isna().any():
        raise ValueError("ireland")
    return int(picked.iloc[0])


def sweden_apixaban(root):
    folder = os.path.join(root, "socialstyrelsen_sweden")

    def semicolon(name, cols):
        df = text_frame(os.path.join(folder, name), sep=";", encoding="utf-8-sig")
        df.columns = cols
        return df.apply(lambda c: c.str.strip())

    data = semicolon("lakemedel_data_antal_expedieringar_2024_B01.csv",
                     ["measure", "year", "region", "atc", "sex", "age", "value"])
    regions = semicolon("lakemedel_meta_regioner.csv", ["code", "text"])
    ages = semicolon("lakemedel_meta_aldrar.csv", ["code", "text"])
    sexes = semicolon("lakemedel_meta_kon.csv", ["code", "text"])
    measures = semicolon("lakemedel_meta_matt.csv", ["code", "text"])
    atcs = semicolon("lakemedel_meta_ATC_B01.csv", ["code", "text"])
    region = int(regions.loc[regions["text"] == "Västra Götalands län", "code"].iloc[0])
    sex = int(sexes.loc[sexes["text"] == "Kvinnor", "code"].iloc[0])
    measure = int(measures.loc[measures["text"] == "Antal expedieringar", "code"].iloc[0])
    atc = atcs.loc[atcs["text"].str.lower() == "apixaban", "code"].iloc[0]
    lower = pd.to_numeric(ages["text"].str.extract(r"^(\d+)")[0], errors="coerce")
    age_codes = set(pd.to_numeric(ages.loc[lower >= 75, "code"]).astype(int))
    for col in ["measure", "year", "region", "sex", "age"]:
        data[col] = pd.to_numeric(data[col])
    mask = (
        (data["measure"] == measure)
        & (data["year"] == 2024)
        & (data["region"] == region)
        & (data["atc"] == atc)
        & (data["sex"] == sex)
        & (data["age"].isin(age_codes))
    )
    return int(pd.to_numeric(data.loc[mask, "value"]).sum())


def norway_statins(root):
    df = text_frame(os.path.join(root, "fhi_norway", "lmr825_C10AA_B01AF_2023_2025.csv"), sep=";")
    df = df.apply(lambda c: c.str.strip())
    atc = df["ATC-kode"].str.split(" - ").str[0].str.strip()
    band = df["Alder"].str.extract(r"^(\d+)\s*-\s*(\d+)")
    low = pd.to_numeric(band[0])
    high = pd.to_numeric(band[1])
    mask = (atc == "C10AA") & (df["Kjønn"] == "Kvinne") & (df["År"] == "2024") & (low >= 65) & (high <= 74)
    picked = df[mask]
    if len(picked) != 2 or (picked["FLAGG"] != "").any():
        raise ValueError("norway")
    return int(pd.to_numeric(picked["Antall individ"]).sum())


def france_statins(root):
    path = os.path.join(root, "cnam_open_medic", "NB_2024_atc4_reg.CSV.gz")
    df = pd.read_csv(path, sep=";", encoding="cp1252", compression="gzip", thousands=".", decimal=",",
                     dtype={"ATC4": str, "BEN_REG": str, "l_atc4": str})
    mask = (stripped(df["ATC4"]) == "C10AA") & (stripped(df["BEN_REG"]) == "53")
    picked = df.loc[mask, "nbc"]
    if len(picked) != 1:
        raise ValueError("france")
    return int(picked.iloc[0])


def netherlands_metformin(root):
    df = text_frame(os.path.join(root, "gip_netherlands", "gip_farmacie_zvw_lftgesl_2025_11052026.csv"), sep="#")
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda c: c.str.strip())
    mask = (df["atclaatst"] == "A10BA02") & (df["gesl"] == "V") & (df["lftkls"].str.replace(" ", "") == "75+")
    picked = pd.to_numeric(df.loc[mask, "gebruikers"].str.replace(",", ".", regex=False), errors="coerce")
    if len(picked) != 1 or picked.isna().any():
        raise ValueError("netherlands")
    return int(picked.iloc[0])


def parse_day_first(series):
    text = stripped(series)
    first = pd.to_datetime(text, format="%d/%m/%Y", errors="coerce")
    second = pd.to_datetime(text.str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    return first.fillna(second)


def ema_biosimilars(root):
    raw = pd.read_excel(os.path.join(root, "ema", "medicines-output-medicines-report_en.xlsx"),
                        header=None, dtype=str, engine="openpyxl")
    df = frame_from_header_row(raw, "Category")
    authorised = parse_day_first(df["Marketingauthorisationdate"])
    mask = (stripped(df["Category"]) == "Human") & (stripped(df["Biosimilar"]) == "Yes") & (authorised.dt.year == 2024)
    return int(stripped(df.loc[mask, "EMAproductnumber"]).nunique())


def denmark_c10(root):
    df = text_frame(os.path.join(root, "statistics_denmark", "MEDI1_2024_C10_bulk.csv"), sep=";")
    df = df.apply(lambda c: c.str.strip())
    mask = (
        (df["KOMMUNEDK"] == "Region Nordjylland")
        & (df["BNØGLE"] == "Recepter")
        & (df["MEDICINTYPE"].str.startswith("C10:"))
        & (df["ALERAMS"] == "60 år og derover")
        & (df["TID"] == "2024")
    )
    picked = pd.to_numeric(df.loc[mask, "INDHOLD"].str.replace(",", ".", regex=False), errors="coerce")
    if len(picked) != 1 or picked.isna().any():
        raise ValueError("denmark")
    return whole_half_up(str(picked.iloc[0]))


def denmark_kolding_c10(root):
    df = text_frame(os.path.join(root, "statistics_denmark", "MEDI1_2024_C10_bulk.csv"), sep=";")
    df = df.apply(lambda c: c.str.strip())
    df = df[(df["KOMMUNEDK"] == "Kolding") & (df["BNØGLE"] == "Recepter") & df["MEDICINTYPE"].str.startswith("C10:")
            & (df["TID"] == "2024")].copy()
    df["suppressed"] = df["INDHOLD"] == ".."
    df["value"] = df["INDHOLD"].where(~df["suppressed"], "0").str.replace(",", ".", regex=False).map(Decimal)
    df["low"] = pd.to_numeric(df["ALERAMS"].str.extract(r"^(\d+)")[0], errors="coerce")
    total = df[df["ALERAMS"] == "Alder i alt"]
    older = df[df["low"] >= 60]
    younger = df[df["low"] < 60]
    if len(total) != 1 or len(older) != 1 or total["suppressed"].any() or older["suppressed"].any():
        raise ValueError("denmark kolding: all-ages or 60+ cell missing or suppressed")
    under60 = total["value"].iloc[0] - older["value"].iloc[0]
    if not younger["suppressed"].any() and sum(younger["value"], Decimal(0)) != under60:
        raise ValueError("denmark kolding: age classes do not add up to the all-ages total")
    return whole_half_up(under60)


def spain_metformin(root):
    df = text_frame(os.path.join(root, "spain_nomenclator", "20261223_Nomenclator_de_Facturacion.csv"),
                    encoding="utf-8-sig")
    ingredients = stripped(df["Principio activo o asociación de principios activos"]).str.upper()
    parts = ingredients.str.split(",")
    single = parts.str.len() == 1
    metformin = ingredients.str.match(r"METFORMINA\b")
    mask = (stripped(df["Estado"]) == "ALTA") & single & metformin
    return int(stripped(df.loc[mask, "Código Nacional"]).nunique())


def italy_statins(root):
    df = text_frame(os.path.join(root, "aifa_italy", "dati_2025_260514.zip"), sep="|", encoding="latin-1",
                    compression="zip")
    df = df.apply(lambda c: c.str.strip())
    mask = (
        (df["anno"] == "2025")
        & (df["regione"].str.upper() == "LOMBARDIA")
        & (df["classe"] == "A")
        & (df["atc4"] == "C10AA")
    )
    picked = df[mask]
    if picked["mese"].nunique() != 12:
        raise ValueError("italy months")
    return int(pd.to_numeric(picked["numero_confezioni_convenzionata"].replace("", "0")).sum())


def australia_item(root):
    path = os.path.join(root, "services_australia_pbs", "october-2026-pbs-item-data.csv")
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    top = next(i for i, line in enumerate(lines) if line.startswith('"Year"'))
    df = text_frame(path, skiprows=top)
    df = df.apply(lambda c: c.str.strip())
    item = df["Item Number"].str.lstrip("0").str.upper()
    mask = (item == "2628H") & (df["Year"] == "2026") & (df["Month of Processing"] == "October")
    return int(pd.to_numeric(df.loc[mask, "Services"].str.replace(",", "", regex=False)).sum())


def nz_lipid_packs(root):
    tree = etree.parse(os.path.join(root, "pharmac_nz", "Schedule_2026-12-01.xml"))
    top = tree.getroot()
    ns = {"s": top.tag[1:].split("}")[0]}
    rows = []
    for section in top.findall("s:Section", ns):
        for group in section.iterfind(".//s:ATC2", ns):
            name = (group.findtext("s:Name", namespaces=ns) or "").strip()
            for pack in group.iterfind(".//s:Pack", ns):
                rows.append({"section": section.get("ID"), "group": name, "pack": pack.get("ID")})
    df = pd.DataFrame(rows)
    mask = (df["section"] == "B") & (df["group"] == "Lipid-Modifying Agents")
    return int(df.loc[mask, "pack"].nunique())


def ontario_apixaban(root):
    path = os.path.join(root, "ontario_odb", "moh-ontario-drug-benefit-odb-formulary-edition-43-data-extract-en-2026-11-26.xml")
    tree = etree.parse(path)
    rows = []
    for generic in tree.iter("genericName"):
        gname = (generic.findtext("name") or "").strip()
        for group in generic.iter("pcg9"):
            form = (group.findtext("dosageForm") or "").strip()
            strength = (group.findtext("strength") or "").strip()
            for drug in group.iter("drug"):
                rows.append({"generic": gname, "form": form, "strength": strength, "din": drug.get("id"),
                             "listed": (drug.findtext("listingDate") or "").strip()})
    df = pd.DataFrame(rows)
    listed = pd.to_datetime(df["listed"], format="%Y-%m-%d", errors="coerce")
    mask = (df["generic"].str.upper() == "APIXABAN") & df["form"].str.match(r"(?i)tab") & (listed.dt.year == 2022)
    return int(df.loc[mask, "din"].nunique())


def japan_amlodipine(root):
    files = sorted(glob.glob(os.path.join(root, "mhlw_ndb_japan", "*.xlsx")))
    total = Decimal(0)
    used = 0
    for path in files:
        name = os.path.basename(path)
        if "公費含む" not in name or "外来" not in name:
            continue
        raw = pd.read_excel(path, header=None, dtype=str, engine="openpyxl")
        title = str(raw.iloc[0, 0])
        if "公費レセプトは除く" in title:
            continue
        df = frame_from_header_row(raw, "薬効\n分類")
        code = stripped(df["薬価基準収載医薬品コード"])
        picked = df.loc[code.str.startswith("2171022F2"), "総計(処方数量)"]
        for cell in stripped(picked):
            if not re.fullmatch(r"-?\d+(\.\d+)?([eE][-+]?\d+)?", cell):
                raise ValueError("japan: suppressed twelve-month total " + repr(cell))
            total += Decimal(cell)
        used += 1
    if used != 2:
        raise ValueError("japan tables")
    return whole_half_up(total)


def taiwan_metformin(root):
    df = text_frame(os.path.join(root, "nhia_taiwan", "A21030000I-E41005-003.csv"), encoding="utf-8-sig")
    df = df.apply(lambda c: c.str.strip())
    pieces = df["藥品分類分組名稱"].str.split("，")
    ingredient = pieces.str[0].str.strip().str.upper()
    form = pieces.str[1].str.strip()
    strength = pieces.str[2].str.strip().str.upper().str.replace(" ", "", regex=False)
    dose = pd.to_numeric(strength.str.extract(r"^(\d+(?:\.\d+)?)MG$")[0], errors="coerce")
    mask = (
        (df["費用年"] == "113")
        & (df["申報起始年月"] == "11301")
        & (df["申報結束年月"] == "11312")
        & (pieces.str.len() == 3)
        & (ingredient == "METFORMIN")
        & (form == "一般錠劑膠囊劑")
        & (dose == 500)
    )
    total = sum((Decimal(v) for v in df.loc[mask, "醫令量_合計"] if v != ""), Decimal(0))
    return whole_half_up(total)


def singapore_atorvastatin(root):
    df = text_frame(os.path.join(root, "hsa_singapore", "ListingofRegisteredTherapeuticProducts.csv"))
    parts = df["Activeingredients"].str.split("&&").apply(lambda xs: [x.strip() for x in xs if x.strip()])
    single = parts.str.len() == 1
    atorva = parts.str[0].fillna("").str.upper().str.startswith("ATORVASTATIN")
    approved = pd.to_datetime(stripped(df["Approvaldate"]), format="%d/%m/%Y", errors="coerce")
    mask = single & atorva & approved.dt.year.between(2020, 2024)
    return int(stripped(df.loc[mask, "LicenceNo"]).nunique())


def hongkong_metformin(root):
    tree = etree.parse(os.path.join(root, "hk_drug_office", "DrugList.xml"))
    rows = []
    for drug in tree.getroot().iter("drug"):
        ings = [(x.text or "").strip().lower() for x in drug.iter("activeIng")]
        rows.append({"permit": (drug.findtext("permitNo") or "").strip(), "n": len(ings),
                     "first": ings[0] if ings else ""})
    df = pd.DataFrame(rows)
    mask = (df["n"] == 1) & (df["first"] == "metformin hydrochloride")
    return int(df.loc[mask, "permit"].nunique())


def stelara_biosimilars(root):
    raw = text_frame(os.path.join(root, "fda_purple_book", "purplebook-search-November-data-download.csv"),
                     header=None)
    heads = raw.index[stripped(raw[0]) == "N/R/U"].tolist()
    top = heads[-1]
    df = raw.iloc[top + 1:].copy()
    df.columns = stripped(raw.loc[top])
    df = df[stripped(df["BLA Number"]) != ""]
    licence = stripped(df["License Type"])
    reference = stripped(df["Ref. Product Proprietary Name"]).str.lower()
    mask = licence.str.startswith("351(k)") & (reference == "stelara")
    return int(stripped(df.loc[mask, "Proper Name"]).str.lower().nunique())


def tennessee_oxycodone(root):
    reader = PdfReader(os.path.join(root, "dea_arcos", "report_yr_2025.pdf"))
    number = r"[\d,]+(?:\.\d+)?"
    row_pattern = re.compile(r"^([A-Z][A-Z .]*?)\s+(" + number + r")\s+(" + number + r")\s+(" + number + r")\s+("
                             + number + r")\s+(" + number + r")$")
    records = []
    drug = None
    for page in reader.pages:
        plain = page.extract_text() or ""
        if not re.search(r"ARCOS\s*3\s*-\s*REPORT\s*02", plain):
            continue
        for line in page.extract_text(extraction_mode="layout").splitlines():
            flat = re.sub(r"\s+", " ", line).strip()
            label = re.match(r"^DRUG:\s*(\d{4})\b", flat)
            if label:
                drug = label.group(1)
                continue
            hit = row_pattern.match(flat)
            if hit and drug:
                values = [Decimal(v.replace(",", "")) for v in hit.groups()[1:]]
                records.append({"drug": drug, "state": hit.group(1).replace(" ", ""), "quarters": sum(values[:4]),
                                "total": values[4]})
    df = pd.DataFrame(records)
    picked = df[(df["drug"] == "9143") & (df["state"] == "TENNESSEE")]
    if len(picked) != 1 or abs(picked["quarters"].iloc[0] - picked["total"].iloc[0]) > Decimal("0.05"):
        raise ValueError("arcos")
    return cents_half_up(picked["total"].iloc[0])


def va_class_index(folder):
    classes = pd.read_excel(os.path.join(folder, "VADrugClass2132012.xls"), dtype=str, engine="xlrd")
    classes.columns = [str(c).strip() for c in classes.columns]
    return classes


def va_formulary_entries(folder, code):
    raw = pd.read_excel(os.path.join(folder, "VA_National_Formulary_OCT_2026.xlsx"), header=None, dtype=str,
                        engine="openpyxl")
    df = frame_from_header_row(raw, "VA Class")
    picked = df[stripped(df["VAClass"]) == code]
    entries = picked[["Generic", "DosageForm"]].apply(lambda c: stripped(c).str.upper()).drop_duplicates()
    return int(len(entries))


def va_antilipemic(root):
    folder = os.path.join(root, "va_formulary")
    classes = va_class_index(folder)
    codes = stripped(classes.loc[stripped(classes["VA Category"]).str.upper() == "ANTILIPEMIC AGENTS", "VA Class"]).unique()
    if len(codes) != 1:
        raise ValueError("va: expected one ANTILIPEMIC AGENTS class code, found %r" % list(codes))
    return va_formulary_entries(folder, codes[0])


def va_aminopenicillins(root):
    folder = os.path.join(root, "va_formulary")
    classes = va_class_index(folder)
    names = stripped(classes["VA Category"]).str.upper()
    live = ~names.str.startswith("(INACTIVE)")
    codes = stripped(classes.loc[live & (names == "PENICILLINS,AMINO DERIVATIVES"), "VA Class"]).unique()
    if len(codes) != 1:
        raise ValueError("va: expected one active PENICILLINS,AMINO DERIVATIVES class code, found %r" % list(codes))
    return va_formulary_entries(folder, codes[0])


def pa_dispensations(root):
    df = text_frame(os.path.join(root, "pa_pdmp", "rr54-ur6z_2024.csv"))
    df = df.apply(lambda c: c.str.strip())
    mask = (
        (df["county_code_text"] == "00")
        & (df["type_of_rate_or_count_measure"] == "Number of Dispensations (by pharmacy location)")
        & (df["age_group"] == "All Ages")
        & (df["gender"] == "All Genders")
        & (df["year"] == "2024")
        & df["time_period"].str.fullmatch(r"2024 Q[1-4]")
    )
    picked = df[mask]
    if picked["time_period"].nunique() != 4 or len(picked) != 4:
        raise ValueError("pa")
    return int(pd.to_numeric(picked["rate_or_count"]).sum())


def epoetin_alfa_units(root):
    df = text_frame(os.path.join(root, "cms_part_b_spending", "DSD_PTB_RY26_P06_V10_DYT24_HCPCS-260602_level2.csv"))
    desc = df["HCPCS_Desc"]
    mask = (desc.str.contains(r"(?i)\bepoetin alfa\b") & ~desc.str.contains(r"(?i)darbepoetin")
            & ~desc.str.contains(r"(?i)epoetin beta"))
    picked = df[mask].copy()
    picked["per_unit"] = picked["HCPCS_Desc"].str.extract(r"(?i)([\d,]+)\s*units")[0].str.replace(",", "", regex=False)
    total = Decimal(0)
    for per_unit, qty in picked[["per_unit", "Tot_Dsg_Unts_2024"]].itertuples(index=False):
        if qty.strip():
            total += Decimal(per_unit) * Decimal(qty.strip())
    return whole_half_up(total)


def wyoming_counties(root):
    df = text_frame(os.path.join(root, "cms_opioid_rates", "OMT_MDCR_RY26_P04_V10_Y24_GEO_2024.csv"))
    df = df.apply(lambda c: c.str.strip())
    df = df[(df["Year"] == "2024") & (df["Breakout_Type"] == "Totals") & (df["Breakout"] == "Overall")]
    state = df[(df["Prscrbr_Geo_Lvl"] == "State") & (df["Prscrbr_Geo_Desc"] == "Wyoming")]
    if len(state) != 1:
        raise ValueError("wyoming state")
    fips = state["Prscrbr_Geo_Cd"].iloc[0]
    state_rate = float(state["Opioid_Prscrbng_Rate"].iloc[0])
    counties = df[(df["Prscrbr_Geo_Lvl"] == "County") & df["Prscrbr_Geo_Cd"].str.startswith(fips)
                  & (df["Prscrbr_Geo_Cd"].str.len() == 5)]
    above = counties[pd.to_numeric(counties["Opioid_Prscrbng_Rate"]) > state_rate]
    return int(above["Prscrbr_Geo_Cd"].nunique())


def headerless_tsv(path, encoding):
    return pd.read_csv(path, sep="\t", header=None, dtype=str, keep_default_na=False, encoding=encoding, quoting=3)


def ascii_upper(series):
    return series.str.normalize("NFKD").str.encode("ascii", "ignore").str.decode("ascii").str.upper()


def france_perindopril(root):
    folder = os.path.join(root, "ansm_bdpm")
    compo = headerless_tsv(os.path.join(folder, "CIS_COMPO_bdpm.txt"), "cp1252")
    sa = compo[stripped(compo[6]) == "SA"].copy()
    sa["peri"] = ascii_upper(sa[3]).str.contains("PERINDOPRIL", regex=False)
    every = sa.groupby(0)["peri"].all()
    cip = headerless_tsv(os.path.join(folder, "CIS_CIP_bdpm.txt"), "utf-8")
    rate65 = cip[8].str.replace(" ", "", regex=False).str.split(";").apply(lambda parts: "65%" in parts)
    mask = cip[0].isin(every[every].index) & (stripped(cip[4]) == "Déclaration de commercialisation") & rate65
    return int(stripped(cip.loc[mask, 6]).nunique())


def france_expensive_presentations(root):
    cip = headerless_tsv(os.path.join(root, "ansm_bdpm", "CIS_CIP_bdpm.txt"), "utf-8")
    price = stripped(cip[9])
    priced = price != ""
    if not price[priced].str.fullmatch(r"\d{1,3}(?:,\d{3})*,\d{2}").all():
        raise ValueError("bdpm: unexpected price layout")
    halves = price.str.rsplit(",", n=1)
    euros = (halves.str[0].str.replace(",", "", regex=False) + "." + halves.str[1]).where(priced, "0").map(Decimal)
    mask = (
        (stripped(cip[3]) == "Présentation active")
        & (stripped(cip[4]) == "Déclaration de commercialisation")
        & priced
        & (euros >= Decimal(10000))
    )
    return int(stripped(cip.loc[mask, 6]).nunique())


def swiss_frame(archive, member, tag):
    records = []
    with archive.open(member) as handle:
        for _, el in etree.iterparse(handle, events=("end",), tag=tag):
            records.append({etree.QName(c).localname: (c.text or "").strip() for c in el})
            el.clear()
    return pd.DataFrame(records)


def swiss_progesterone(root):
    path = os.path.join(root, "swissmedic_ogd", "OGD_without_ATC-Codes_and_Adressen.zip")
    with zipfile.ZipFile(path) as archive:
        products = swiss_frame(archive, "OGD-Praeparate.XML", "PRAEPARAT")
        sequences = swiss_frame(archive, "OGD-Sequenzen.XML", "SEQUENZ")
        synonyms = swiss_frame(archive, "OGD-Stoff-Synonyme.XML", "SYNONYME")
        declared = swiss_frame(archive, "OGD-Deklarationen.XML", "DEKLARATION")
    keys = ["ZULASSUNGSNUMMER", "SEQUENZNUMMER"]
    active = declared[declared["STOFFKATEGORIE"] == "WIRKS"].merge(
        synonyms[["STOFF_ID", "STOFFSYNONYM"]], on="STOFF_ID", how="left")
    active["prog"] = active["STOFFSYNONYM"].fillna("").str.lower().eq("progesteronum")
    only = active.groupby(keys)["prog"].all().reset_index()
    seq = sequences.merge(products[["ZULASSUNGSNUMMER", "VERWENDUNG"]], on="ZULASSUNGSNUMMER").merge(only, on=keys)
    mask = seq["prog"] & (seq["VERWENDUNG"] == "HAM") & (seq["ZULASSUNGSART"] == "H") & (seq["ZULASSUNGSSTATUS"] == "Z")
    return int(seq.loc[mask, keys].drop_duplicates().shape[0])


def finland_tacrolimus(root):
    ns = {"k": "http://www.kanta.fi/skeemat/laaketietokanta/2022"}
    with zipfile.ZipFile(os.path.join(root, "kela_laaketietokanta", "laaketietokanta2022-export-2026.025.zip")) as archive:
        member = [n for n in archive.namelist() if n.lower().endswith(".xml")][0]
        tree = etree.fromstring(archive.read(member), parser=etree.XMLParser(huge_tree=True))
    rows = []
    for pack in tree.iterfind(".//k:Laakepakkaus", ns):
        sv = [s.get("ruotsiksi") or "" for s in pack.iterfind("k:Yksilointitiedot/k:VaikuttavaAine/k:Laakeaine", ns)]
        labels = [c.get("suomeksi") or "" for c in pack.iterfind("k:Korvausluokka", ns)]
        rows.append({"vnr": (pack.findtext("k:Yksilointitiedot/k:Yksilointitunnus", namespaces=ns) or "").strip(),
                     "tac": bool(sv) and all(s.lower().startswith("takrolimus") for s in sv),
                     "higher": any("ylempi erityiskorvaus" in label for label in labels)})
    df = pd.DataFrame(rows)
    return int(df.loc[df["tac"] & df["higher"], "vnr"].nunique())


DPD_ARCHIVES = (("allfiles.zip", ""), ("allfiles_ap.zip", "_ap"), ("allfiles_dr.zip", "_dr"), ("allfiles_ia.zip", "_ia"))


def dpd_tables(root):
    parts = {"drug": [], "ingred": [], "status": []}
    for zname, suffix in DPD_ARCHIVES:
        with zipfile.ZipFile(os.path.join(root, "health_canada_dpd", zname)) as archive:
            for table in parts:
                with archive.open(table + suffix + ".txt") as handle:
                    parts[table].append(pd.read_csv(handle, header=None, dtype=str, keep_default_na=False, encoding="utf-8"))
    return [pd.concat(parts[t], ignore_index=True) for t in ("drug", "ingred", "status")]


def canada_clindamycin(root):
    drug, ingred, status = dpd_tables(root)
    current = status.loc[(stripped(status[1]) == "Y") & (stripped(status[2]) == "MARKETED"), 0].unique()
    names = ingred.assign(name=stripped(ingred[2])).groupby(0)["name"].agg(list)
    single = names[names.apply(lambda xs: len(xs) == 1 and xs[0].startswith("CLINDAMYCIN"))].index
    mask = drug[0].isin(current) & drug[0].isin(single) & (stripped(drug[2]) == "Human")
    return int(stripped(drug.loc[mask, 3]).nunique())


def canada_enoxaparin(root):
    drug, ingred, status = dpd_tables(root)
    current = status.loc[(stripped(status[1]) == "Y") & (stripped(status[2]) == "MARKETED"), 0].unique()
    ingred = ingred.drop_duplicates()
    names = ingred.assign(name=stripped(ingred[2]).str.upper()).groupby(0)["name"].agg(list)
    only = names[names.apply(lambda xs: xs == ["ENOXAPARIN SODIUM"])].index
    rows = ingred[ingred[0].isin(only)]
    per_ml = (stripped(rows[5]).str.upper() == "MG") & (stripped(rows[9]).str.upper() == "ML")
    rows = rows[per_ml].copy()
    volume = stripped(rows[7])
    rows["volume"] = volume.where(volume != "", "1")
    rows["mg_per_ml"] = [Decimal(s) / Decimal(v) for s, v in zip(stripped(rows[4]), rows["volume"])]
    hundred = rows.loc[rows["mg_per_ml"] == Decimal(100), 0]
    mask = drug[0].isin(current) & drug[0].isin(hundred) & (stripped(drug[2]) == "Human")
    return int(stripped(drug.loc[mask, 3]).nunique())


def brazil_dipyrone(root):
    df = pd.read_csv(os.path.join(root, "anvisa_cmed", "TA_PRECO_MEDICAMENTO.csv"), sep=";", dtype=str,
                     keep_default_na=False, encoding="utf-8-sig")
    pres = df["APRESENTAÇÃO"].str.replace("\xa0", " ", regex=False).str.split().str.join(" ")
    head = pres.str.extract(r"^(\d+(?:,\d+)?)\s*(G|MG)\s+COM\b")
    amount = pd.to_numeric(head[0].str.replace(",", ".", regex=False), errors="coerce")
    grams = amount.where(head[1] == "G", amount / 1000)
    single = stripped(df["SUBSTÂNCIA"]).str.fullmatch(r"DIPIRONA( MONOIDRATADA)?")
    mask = (single & (grams == 1) & (stripped(df["TIPO DE PRODUTO (STATUS DO PRODUTO)"]) == "Genérico")
            & (stripped(df["COMERCIALIZAÇÃO 2025"]) == "Sim"))
    return int(stripped(df.loc[mask, "CÓDIGO GGREM"]).nunique())


def sweden_a10b_sales(root):
    folder = os.path.join(root, "oecd_health_statistics")
    tree = etree.parse(os.path.join(folder, "DF_PHMC_SALES_structure.xml"))
    ns = {"s": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure",
          "c": "http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common"}

    def code(codelist, name):
        hits = set(tree.xpath("//s:Codelist[@id=$cl]/s:Code[c:Name[@xml:lang='en']=$n]/@id", namespaces=ns, cl=codelist, n=name))
        if len(hits) != 1:
            raise ValueError(codelist)
        return hits.pop()

    df = text_frame(os.path.join(folder, "DF_PHMC_SALES.csv"))
    cell = df[(df["REF_AREA"] == code("CL_AREA", "Sweden")) & (df["MEASURE"] == code("CL_MEASURE_PHMC", "Pharmaceutical sales"))
              & (df["UNIT_MEASURE"] == code("CL_UNIT_MEASURE", "National currency"))
              & (df["PHARMACEUTICAL"] == code("CL_PHARMACEUTICAL", "Blood glucose lowering drugs, excluding insulins"))
              & (df["TIME_PERIOD"] == "2024")]
    if len(cell) != 1:
        raise ValueError("oecd cell")
    return whole_half_up(Decimal(cell["OBS_VALUE"].iloc[0]) * (Decimal(10) ** int(cell["UNIT_MULT"].iloc[0])))


def japan_levofloxacin(root):
    frame = pd.read_excel(os.path.join(root, "mhlw_price_list_japan", "tp20261215-01_05.xlsx"), dtype=str).fillna("")
    frame.columns = [re.sub(r"\s+", "", str(c)) for c in frame.columns]
    expiry = frame["経過措置による使用期限"].str.strip()
    parts = expiry.str.extract(r"^R(\d+)\.(\d+)\.(\d+)まで$")
    if (expiry.ne("") & parts[0].isna()).any():
        raise SystemExit("unparsed transitional date")
    last_day = pd.to_datetime(pd.DataFrame({"year": parts[0].astype(float) + 2018, "month": parts[1].astype(float),
                                            "day": parts[2].astype(float)}), errors="coerce")
    claimable = last_day.isna() | (last_day >= pd.Timestamp("2027-04-01"))
    category = frame["各先発医薬品の後発医薬品の有無に関する情報"].str.strip()
    chosen = frame[frame["成分名"].str.contains("レボフロキサシン") & category.isin(["3", "★"]) & claimable]
    return int(chosen["薬価基準収載医薬品コード"].str.strip().nunique())


def roc_key(series):
    digits = series.str.strip().str.zfill(7)
    return (digits.str[:3].astype(int) + 1911) * 10000 + digits.str[3:].astype(int)


def taiwan_mefenamic(root):
    frame = text_frame(os.path.join(root, "nhia_drug_items_taiwan", "A21030000I-E41001-001_atc_M.csv"), encoding="utf-8-sig")
    mentions = frame["成分"].str.contains("MEFENAMIC", case=False)
    single = frame["單複方"].str.strip().eq("單方") & frame["成分"].str.strip().str.fullmatch(r"(?i)mefenamic acid\s+[\d.]+\s*mg")
    codes = set(frame.loc[mentions, "藥品代號"]) - set(frame.loc[mentions & ~single, "藥品代號"])
    on_day = (roc_key(frame["有效起日"]) <= 20261201) & (roc_key(frame["有效迄日"]) >= 20261201)
    paid = pd.to_numeric(frame["支付價"].str.strip(), errors="coerce").fillna(0) > 0
    links = frame.loc[frame["藥品代號"].isin(codes) & on_day & paid, "藥品代碼超連結"].str.strip()
    permits = links.map(lambda url: parse_qs(urlsplit(url).query)["licId"][0])
    return int(permits.nunique())


def hira_master(root):
    master = pd.read_csv(os.path.join(root, "hira_korea", "HIRA_drug_price_master_main_ingredient_20261105.csv"),
                         encoding="cp949", dtype=str, keep_default_na=False)
    return master.assign(name=master["일반명"].str.strip().str.casefold())


def korea_rituximab(root):
    master = hira_master(root)
    per_code = master.assign(hit=master["name"].eq("rituximab")).groupby("일반명코드")["hit"].all()
    codes = set(per_code[per_code].index)
    cost = pd.read_csv(os.path.join(root, "nhis_korea", "NHIS_antineoplastic_drug_cost_by_institution_type_20221231.csv"),
                       encoding="cp949", dtype=str, keep_default_na=False)
    chosen = cost[cost["약제주성분코드"].isin(codes) & cost["진료년도"].str.strip().eq("2022")
                  & cost["요양기관종별"].str.strip().eq("상급종합병원")]
    return int(chosen["약품비(천원)"].astype(int).sum()) * 1000


def korea_amlodipine(root):
    master = hira_master(root)
    racemic = master["name"].str.contains(r"\bamlodipine") & ~master["name"].str.contains("s-amlodipine", regex=False)
    per_code = master.assign(hit=racemic).groupby("일반명코드")["hit"].all()
    return int(per_code.sum())


COMBINATION_WORDS = r"\bAND\b|&|\bW/|\bWITH\b|\+|\d\s*(?:MG)?\s*[/;-]\s*\d+(?:\.\d+)?\s*MG\b"

ILLINOIS_CLASSES = [
    ("oxycodone_ir",
     r"OXYCODONE|ROXICODONE|OXAYDO|ROXYBOND",
     COMBINATION_WORDS + r"|ACETAMINOPHEN|\bAPAP\b|\bACET\b|ASPIRIN|IBUPROFEN|NALOXONE|NALTREXONE"
     r"|\bER\b|\bCR\b|\bSR\b|\bXR\b|EXTENDED|CONTROLLED|SUSTAINED|OXYCONTIN|XTAMPZA|12 ?HR"
     r"|INJECT|\bINJ\b|SUPPOSIT|RECTAL"),
    ("irbesartan",
     r"IRBESARTAN|AVAPRO",
     COMBINATION_WORDS + r"|HCTZ|HYDROCHLOROTHIAZIDE|AVALIDE"),
    ("minocycline_oral",
     r"MINOCYCLINE|MINOCIN|SOLODYN|MINOLIRA|XIMINO|DYNACIN",
     COMBINATION_WORDS + r"|\bINJ|INJECTION|\bIV\b|INTRAVENOUS|POWDER|FOAM|AMZEEQ|ZILXI|ARESTIN|MICROSPHERE"
     r"|PERIODONTAL|TOPICAL|\bGEL\b|CREAM|OINTMENT"),
]


def illinois_utilization(folder):
    sdud = text_frame(os.path.join(folder, "sdud_2024_illinois.csv"))
    sdud = sdud.apply(lambda c: c.str.strip())
    sdud = sdud[(sdud["State"] == "IL") & (sdud["Year"] == "2024") & sdud["Utilization Type"].isin(["FFSU", "MCOU"])]
    sdud = sdud[sdud["Suppression Used"].str.lower() != "true"].copy()
    sdud["prescriptions"] = pd.to_numeric(sdud["Number of Prescriptions"])
    sdud["cents"] = (pd.to_numeric(sdud["Total Amount Reimbursed"]) * 100).round().astype("int64")
    return sdud


def illinois_classes(root):
    folder = os.path.join(root, "medicaid")
    rebate = text_frame(os.path.join(folder, "drug_products_2024.csv"))
    rebate = rebate[stripped(rebate["Year"]) == "2024"].copy()
    rebate["quarter_no"] = pd.to_numeric(rebate["Quarter"])
    rebate["NDC"] = stripped(rebate["NDC"])
    rebate = rebate.sort_values(["NDC", "quarter_no"], kind="mergesort").drop_duplicates("NDC", keep="last")
    rebate["name"] = rebate["FDA Product Name"].str.upper().str.replace(r"\s+", " ", regex=True).str.strip()
    rebate["app"] = stripped(rebate["FDA Application Number"])
    real_app = (stripped(rebate["COD Status"]).isin(["01", "02", "03", "04"])
                & rebate["app"].str.fullmatch(r"\d{7}") & (rebate["app"] != "0000000"))
    rebate["app_key"] = rebate["app"].where(real_app, "")
    rebate["segment"] = stripped(rebate["Labeler Code"]) + "-" + stripped(rebate["Product Code"])
    rebate = rebate[["NDC", "name", "app_key", "segment"]]

    sdud = illinois_utilization(folder)
    lines = sdud.merge(rebate, on="NDC", how="left", validate="many_to_one")
    if lines["name"].isna().any():
        raise ValueError("unmatched ndc")

    results = {}
    for label, include, exclude in ILLINOIS_CLASSES:
        named = rebate["name"].str.contains(include, regex=True)
        excluded = rebate["name"].str.contains(exclude, regex=True)
        seeds = rebate[named & ~excluded]
        class_apps = sorted(set(seeds["app_key"]) - {""})
        class_segments = sorted(set(seeds["segment"]))
        linked = (lines["app_key"].isin(class_apps) & (lines["app_key"] != "")) | lines["segment"].isin(class_segments)
        own_exclusion = lines["name"].str.contains(exclude, regex=True)
        chosen = lines[linked & ~own_exclusion]
        results[label] = (int(chosen["prescriptions"].sum()), int(chosen["cents"].sum()))
    return results


def illinois_single_source(root):
    folder = os.path.join(root, "medicaid")
    keys = ["NDC", "Year", "Quarter"]
    products = text_frame(os.path.join(folder, "drug_products_2024.csv"), encoding="latin-1")
    products = products[keys + ["Drug Category"]].apply(lambda c: c.str.strip())
    if products.duplicated(keys).any():
        raise ValueError("illinois: product file lists an NDC twice in one quarter")
    lines = illinois_utilization(folder).merge(products, on=keys, how="left", validate="many_to_one")
    single = lines[lines["Drug Category"] == "S"]
    return cents_half_up(Decimal(int(single["cents"].sum())) / 100)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "/app/data"
    dest = sys.argv[2] if len(sys.argv) > 2 else "/app/output/answer.json"
    illinois = illinois_classes(root)
    answer = {
        "england_salbutamol_100mcg_pmdi_items_oct_2026": england_salbutamol(root),
        "england_trust_adalimumab_mg_mar_2026": england_adalimumab(root),
        "scotland_salbutamol_100mcg_pmdi_items_2026q3": scotland_salbutamol(root),
        "northern_ireland_salbutamol_pmdi_items_oct_2026": northern_ireland_salbutamol(root),
        "cardiff_and_vale_respiratory_items_2025_26": cardiff_respiratory(root),
        "ireland_gms_persons_r03a_2023": ireland_r03a(root),
        "se_vg_apixaban_dispensings_women75plus_2024": sweden_apixaban(root),
        "no_women65_74_statin_users_2024": norway_statins(root),
        "fr_bretagne_statin_persons_2024": france_statins(root),
        "nl_women75plus_metformin_users_2025": netherlands_metformin(root),
        "ema_human_biosimilars_authorised_2024": ema_biosimilars(root),
        "dk_nordjylland_c10_prescriptions_age60plus_2024": denmark_c10(root),
        "es_metformin_only_alta_presentations": spain_metformin(root),
        "it_lombardia_class_a_statin_packs_2025": italy_statins(root),
        "au_pbs_rpbs_services_item_2628h_oct2026": australia_item(root),
        "nz_pharmac_lipid_modifying_pharmacodes_dec2026": nz_lipid_packs(root),
        "on_odb_apixaban_tab_dins_listed_2022": ontario_apixaban(root),
        "jp_ndb_amlodipine5mg_tab_outpatient_fy2024": japan_amlodipine(root),
        "tw_nhi_metformin500_ir_billed_qty_2024": taiwan_metformin(root),
        "sg_hsa_atorvastatin_single_licences_2020_24": singapore_atorvastatin(root),
        "hk_metformin_hcl_single_ingredient_permits": hongkong_metformin(root),
        "stelara_351k_biosimilar_proper_names_nov2026": stelara_biosimilars(root),
        "tn_oxycodone_grams_retail_2025": tennessee_oxycodone(root),
        "vanf_oct2026_antilipemic_entries": va_antilipemic(root),
        "pa_opioid_dispensations_pharmacy_2024": pa_dispensations(root),
        "epoetin_alfa_iu_partb_ffs_2024": epoetin_alfa_units(root),
        "wy_counties_opioid_rate_above_state_2024": wyoming_counties(root),
        "fr_bdpm_perindopril_only_marketed_65pct_presentations": france_perindopril(root),
        "ch_swissmedic_progesterone_only_sequences": swiss_progesterone(root),
        "fi_ltk_tacrolimus_higher_special_packages": finland_tacrolimus(root),
        "ca_dpd_clindamycin_single_human_marketed_dins": canada_clindamycin(root),
        "br_cmed_dipyrone_1g_tablet_generic_marketed_2025": brazil_dipyrone(root),
        "se_oecd_a10b_sales_sek_2024": sweden_a10b_sales(root),
        "jp_levofloxacin_generic_codes_apr2027": japan_levofloxacin(root),
        "tw_nhi_mefenamic_acid_permits_paid_20261201": taiwan_mefenamic(root),
        "kr_rituximab_tertiary_drug_cost_2022_krw": korea_rituximab(root),
        "kr_amlodipine_single_ingredient_codes": korea_amlodipine(root),
        "dk_kolding_c10_prescriptions_under60_2024": denmark_kolding_c10(root),
        "fr_bdpm_marketed_presentations_price_10000eur_plus": france_expensive_presentations(root),
        "scotland_chlorphenamine_4mg_items_2026q3": scotland_chlorphenamine(root),
        "vanf_oct2026_aminopenicillin_entries": va_aminopenicillins(root),
        "ca_dpd_enoxaparin_100mg_ml_marketed_dins": canada_enoxaparin(root),
        "illinois_single_source_amount_usd": illinois_single_source(root),
        "illinois_oxycodone_ir_prescriptions": illinois["oxycodone_ir"][0],
        "illinois_oxycodone_ir_amount_usd": cents_half_up(Decimal(illinois["oxycodone_ir"][1]) / 100),
        "illinois_irbesartan_prescriptions": illinois["irbesartan"][0],
        "illinois_irbesartan_amount_usd": cents_half_up(Decimal(illinois["irbesartan"][1]) / 100),
        "illinois_minocycline_oral_prescriptions": illinois["minocycline_oral"][0],
        "illinois_minocycline_oral_amount_usd": cents_half_up(Decimal(illinois["minocycline_oral"][1]) / 100),
    }
    folder = os.path.dirname(dest)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(answer, fh, indent=2, ensure_ascii=True)
        fh.write("\n")


if __name__ == "__main__":
    main()
