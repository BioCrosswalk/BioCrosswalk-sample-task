I need the drug-utilization reference sheet brought up to date from the publishers' own files. The figures are defined below, and they go into /app/output/answer.json.

Everything is under /app/data, one folder per publisher. Nothing in the files has been edited, but some of them keep only part of the publisher's original lines, and I didn't keep every document a publisher puts out alongside its data. Every publisher has its own codes, units, reporting periods and conventions. There's no internet access.

england_salbutamol_100mcg_pmdi_items_oct_2026 (nhsbsa_pca): prescription items of salbutamol 100 micrograms per dose pressurised metered-dose inhalers of the press-and-breathe type, dispensed in the community in England in October 2026. That means the generic product and every brand of that type, whether or not the name says CFC free and whether it was prescribed generically or by brand, across every integrated care board and every kind of dispensing contractor. Breath-actuated and dry-powder inhalers are out.

england_trust_adalimumab_mg_mar_2026 (nhsbsa_scmd): the adalimumab NHS trusts in England issued in March 2026 according to the finalised secondary care data, in milligrams of adalimumab, over every trust and every adalimumab presentation (pre-filled syringes and pens of all strengths).

scotland_salbutamol_100mcg_pmdi_items_2026q3 (phs_scotland): paid items with the same inhaler scope as the England figure, dispensed in the community in Scotland and paid in July, August or September 2026, across every NHS board, special health boards included.

northern_ireland_salbutamol_pmdi_items_oct_2026 (bso_northern_ireland): items with that same inhaler scope prescribed in GP practices in Northern Ireland, dispensed and paid for October 2026.

cardiff_and_vale_respiratory_items_2025_26 (statswales): prescription items in BNF chapter 3 (Respiratory System) prescribed through general practices in Cardiff and Vale University Health Board and dispensed in the financial year 2025-26 (April 2025 to March 2026), as published for the health board as a whole.

ireland_gms_persons_r03a_2023 (cso_ireland): persons on the General Medical Services scheme who received at least one item in ATC level-3 group R03A (adrenergics, inhalants) during 2023, taken as the single national figure published for all ages and both sexes.

se_vg_apixaban_dispensings_women75plus_2024 (socialstyrelsen_sweden): dispensings of apixaban (ATC B01AF02) on prescription at Swedish pharmacies in 2024 to women aged 75 or older registered in Vastra Gotaland county, each pick-up of a prescribed pack counting once. Age is 2024 minus the year of birth.

no_women65_74_statin_users_2024 (fhi_norway): women aged 65 to 74 (2024 minus the year of birth) who had at least one plain statin (ATC group C10AA, combinations excluded) dispensed on prescription from a Norwegian pharmacy in 2024, each woman counted once however many statins she got.

fr_bretagne_statin_persons_2024 (cnam_open_medic): people living in Bretagne (INSEE region 53) who had at least one reimbursed box of a plain statin (ATC group C10AA; the combinations in C10BA and C10BX are out) dispensed by a community pharmacy in 2024, all insurance schemes together, each person counted once however many statins they got.

nl_women75plus_metformin_users_2025 (gip_netherlands): women aged 75 and over, insured under the Dutch Health Insurance Act, who received at least one dispensing of single-ingredient metformin (ATC A10BA02) in 2025, each woman counted once.

ema_human_biosimilars_authorised_2024 (ema): human medicines in the EMA medicines table, one per product number, flagged as biosimilars and with an EU marketing authorisation date (the date the authorisation was first granted) in 2024, whatever their current status.

dk_nordjylland_c10_prescriptions_age60plus_2024 (statistics_denmark): prescriptions for lipid-modifying agents (ATC group C10) redeemed in 2024 by people aged 60 or over living in Region Nordjylland, as Statistics Denmark publishes them.

es_metformin_only_alta_presentations (spain_nomenclator): distinct presentations (national codes) in the December 2026 billing nomenclator whose status is ALTA and whose only active ingredient is metformin, in any salt form.

it_lombardia_class_a_statin_packs_2025 (aifa_italy): packs of reimbursement class A plain statins (ATC group C10AA) dispensed on SSN prescription by community pharmacies, public and private pharmacies under agreement with the SSN, in Lombardia over the twelve months of 2025. Packs that went through hospital purchasing or direct and on-behalf distribution don't count.

au_pbs_rpbs_services_item_2628h_oct2026 (services_australia_pbs): services processed in October 2026 for PBS item 2628H (rosuvastatin 10 mg tablet), general PBS and RPBS together, all states, territories and patient categories.

nz_pharmac_lipid_modifying_pharmacodes_dec2026 (pharmac_nz): distinct Pharmacodes (listed packs) in Section B of the Pharmaceutical Schedule effective 1 December 2026 under the therapeutic group Lipid-Modifying Agents. Every pack listed in that edition counts, including packs left out of the printed schedule, packs of brands due to be delisted and packs of Section 29 brands.

on_odb_apixaban_tab_dins_listed_2022 (ontario_odb): distinct DINs for apixaban tablets, any strength, in the Ontario Drug Benefit formulary extract whose listing date falls in calendar 2022.

jp_ndb_amlodipine5mg_tab_outpatient_fy2024 (mhlw_ndb_japan): amlodipine besilate 5 mg conventional tablets prescribed in outpatient care in treatment months April 2024 to March 2025 according to the 11th NDB Open Data, meaning the products whose drug price listing code starts with 2171022F2 (generics, originators and the originators' patient-choice entries alike), in-house and community-pharmacy dispensing together. The figure is the sum of those products' published twelve-month totals in the tables that include claims with public-expense funding, rounded to the nearest whole tablet.

tw_nhi_metformin500_ir_billed_qty_2024 (nhia_taiwan): tablets and capsules of single-ingredient immediate-release metformin 500 mg claimed under Taiwan's National Health Insurance for fee year 2024 (claim months January to December 2024), both sexes, counting only drug orders billed to the insurer (orders reported at zero charge under bundled payments are out), with the total rounded to the nearest whole unit.

sg_hsa_atorvastatin_single_licences_2020_24 (hsa_singapore): distinct product licence numbers in the Listing of Registered Therapeutic Products for products whose only active ingredient is atorvastatin, in any salt form, approved in 2020 to 2024.

hk_metformin_hcl_single_ingredient_permits (hk_drug_office): distinct registration permit numbers in the list of registered pharmaceutical products for products whose only listed active ingredient is metformin hydrochloride, any strength and release form.

stelara_351k_biosimilar_proper_names_nov2026 (fda_purple_book): distinct proper names (the nonproprietary name with its four-letter suffix) among products licensed under section 351(k), biosimilar or interchangeable, whose reference product is Stelara (ustekinumab), in the November 2026 Purple Book download. A proper name counts once however many BLAs or presentations it has, and the reference product itself doesn't count.

tn_oxycodone_grams_retail_2025 (dea_arcos): grams of oxycodone (DEA drug code 9143) distributed in 2025 to retail registrants in Tennessee, all business activities together, as published in the 2025 ARCOS Retail Drug Summary, to two decimals.

vanf_oct2026_antilipemic_entries (va_formulary): line entries, one per generic name and dosage form, on the October 2026 VA National Formulary in the VA drug class ANTILIPEMIC AGENTS, entries with a prior-authorization restriction included.

pa_opioid_dispensations_pharmacy_2024 (pa_pdmp): opioid dispensations in 2024 (Q1 to Q4) by pharmacies in Pennsylvania, statewide, all ages and genders, as the Pennsylvania PDMP reports them, each counted at the dispensing pharmacy's location.

epoetin_alfa_iu_partb_ffs_2024 (cms_part_b_spending): international units of epoetin alfa (the reference product and the biosimilar epoetin alfa-epbx, for ESRD on dialysis and for other use) on Medicare Part B fee-for-service claims in 2024, as published in Medicare Part B Spending by Drug. Darbepoetin alfa and methoxy polyethylene glycol-epoetin beta are out.

wy_counties_opioid_rate_above_state_2024 (cms_opioid_rates): Wyoming counties whose 2024 Medicare Part D opioid prescribing rate on all claims, not a rural or urban subset, is strictly higher than Wyoming's statewide 2024 rate on the same basis.

fr_bdpm_perindopril_only_marketed_65pct_presentations (ansm_bdpm): presentations (CIP13 codes) in the French public medicines database files that are declared as marketed at presentation level and reimbursed at the 65 percent rate, for medicines whose only active substance is perindopril, in any salt form.

ch_swissmedic_progesterone_only_sequences (swissmedic_ogd): dosage strengths (sequences) in the Swissmedic export of 30 November 2026 that belong to human medicines, hold a main Swiss authorisation rather than an export-only one, have the status authorised and declare progesterone as their only active substance.

fi_ltk_tacrolimus_higher_special_packages (kela_laaketietokanta): packages (Vnr numbers) listed in version 2026.025 of the Finnish pharmaceutical database whose only active substance is tacrolimus, in any form and by any route, and that carry the higher special reimbursement class, its restricted variant granted on a prescription annotation included. Parallel imports and packages marked as leaving the market count like any other listed package.

ca_dpd_clindamycin_single_human_marketed_dins (health_canada_dpd): distinct DINs in Health Canada's Drug Product Database extract of 1 December 2026 for human products whose current status is marketed and whose only active ingredient is clindamycin, in any salt or ester form, any dosage form and route.

br_cmed_dipyrone_1g_tablet_generic_marketed_2025 (anvisa_cmed): presentations (GGREM codes) in ANVISA's CMED consumer price list updated 9 October 2026 whose only active substance is dipyrone (metamizole), in any hydration state, sold as 1 g tablets of any kind (plain, coated, dispersible or effervescent), with product type generic and marked as marketed in 2025.

se_oecd_a10b_sales_sek_2024 (oecd_health_statistics): pharmaceutical sales of blood glucose lowering drugs other than insulins in Sweden in 2024, in national currency, as the OECD Health Statistics pharmaceutical sales data give them, written as a whole number of Swedish kronor.

jp_levofloxacin_generic_codes_apr2027 (mhlw_price_list_japan): distinct drug price listing codes in Japan's NHI drug price standard list in force from 15 December 2026 for generic levofloxacin products, any route and dosage form, that can still be claimed on 1 April 2027. Every product listed as a generic counts, including the generics that don't qualify for the generic dispensing additions.

tw_nhi_mefenamic_acid_permits_paid_20261201 (nhia_drug_items_taiwan): distinct drug permits (licences) in the NHIA list of drug items covered by Taiwan's National Health Insurance for products whose only active ingredient is mefenamic acid, any strength or dosage form, that had at least one NHI drug code with a payment price above zero on 1 December 2026. A permit counts once, however many NHI codes it has.

kr_rituximab_tertiary_drug_cost_2022_krw (nhis_korea): total National Health Insurance drug cost of rituximab, every strength and route, at tertiary general hospitals anywhere in Korea for care given in calendar 2022, according to the NHIS file of antineoplastic drug costs by type of care institution, in Korean won. That file identifies each drug by its HIRA main-ingredient code.

kr_amlodipine_single_ingredient_codes (hira_korea): distinct main-ingredient codes in HIRA's master list of drug main ingredients for products whose only active ingredient is amlodipine, in any salt, strength or dosage form. S-amlodipine (levamlodipine) is a different ingredient and isn't counted.

dk_kolding_c10_prescriptions_under60_2024 (statistics_denmark): prescriptions for lipid-modifying agents (ATC group C10) redeemed in 2024 by people under 60 living in Kolding municipality.

fr_bdpm_marketed_presentations_price_10000eur_plus (ansm_bdpm): presentations (CIP13 codes) in the French public medicines database files that are active, declared as marketed at presentation level and priced at 10,000 euros or more, going by the price of the medicine itself without the dispensing fee.

scotland_chlorphenamine_4mg_items_2026q3 (phs_scotland): paid items recorded under the dm+d code 942911000001100 (chlorphenamine 4 mg tablets) and paid in July, August or September 2026, across every NHS board, special health boards included, whatever the prescribed type. Lines under any other dm+d code don't count, even when they share its BNF code.

vanf_oct2026_aminopenicillin_entries (va_formulary): line entries, one per generic name and dosage form, on the October 2026 VA National Formulary in the VA drug class PENICILLINS,AMINO DERIVATIVES, restricted entries included.

ca_dpd_enoxaparin_100mg_ml_marketed_dins (health_canada_dpd): distinct DINs in Health Canada's Drug Product Database extract of 1 December 2026 for human products whose current status is marketed and whose only active ingredient is enoxaparin sodium at a concentration of 100 mg per mL, whatever volume the strength is stated for. A strength stated per mL with no volume figure means per 1 mL.

The Illinois figures come from the medicaid folder and cover Illinois Medicaid in calendar 2024, fee-for-service and managed care together. Amounts are the total amount reimbursed in US dollars, the Medicaid and non-Medicaid shares together, and a row whose figures were suppressed adds nothing. illinois_single_source_amount_usd is that amount for the products the drug products file lists as single source (drug category S) for the same quarter as the utilization row. The other six give, for each of three classes of products, the number of prescriptions and the amount. The classes are oxycodone as the only active ingredient in an oral form that isn't extended-release (illinois_oxycodone_ir_prescriptions, illinois_oxycodone_ir_amount_usd), irbesartan as the only active ingredient (illinois_irbesartan_prescriptions, illinois_irbesartan_amount_usd), and minocycline as the only active ingredient in any oral form, extended-release included (illinois_minocycline_oral_prescriptions, illinois_minocycline_oral_amount_usd).

The answer file is one JSON object with exactly the keys above and a number for each of them. Every figure is a whole number except the Illinois dollar amounts, which go to the cent, and the Tennessee grams, which go to two decimals. Write it as UTF-8 without a byte-order mark.
