# Drug-utilization reference sheet

This is one of the tasks from BioCrosswalk, a benchmark of long-horizon biomedical data analysis across raw public releases. Every task runs on real data files kept exactly as their publishers released them.

The task asks an agent to bring a drug-utilization reference sheet up to date: 49 figures, each defined in plain words, taken from the files of 38 public publishers in Europe, North America, Asia, Oceania and Latin America. Every publisher has its own codes, units, reporting periods and conventions. The agent works offline in a container, with one bash tool, and writes one JSON file. The grader checks every figure against a reference and gives 1 only when all 49 are right.

## What's in this folder

| Path | What it is |
|---|---|
| `task/` | The task as the agent and the grader get it: `instruction.md`, `task.toml`, `environment/` (Dockerfile and the 85 data files), `solution/` (reference solution and two independent alternates), `tests/` (grader and reference values), and the task's own `README.md` |
| `results/<model>/run-N/` | One folder per run: `transcript.jsonl` (the agent's full session), `commands.jsonl` (every bash call it made), `answer.json` (the file it handed in) and `grader/` (the grader's output: `test-stdout.txt`, `verdict.json`, `ctrf.json`, `reward.txt`) |
| `controls/oracle/grader/` | The grader's output for the reference solution: reward 1 |
| `controls/noop/grader/` | The grader's output when the agent hands in nothing: reward 0 |

Everything under `results/` and `controls/` was produced by the agents or by the grader and is kept as it came out, except that in the transcripts a personal email address was replaced with the organization's address and the home-folder path was shortened to ~.

## Results

Five runs per model, all at effort xhigh, on the same version of the task. A step is one bash call.

| Model | Solved | Runs (steps, reward) |
|---|---|---|
| Claude Opus 5.5 | 3 of 5 (60%) | 148 ✓, 147 ✗, 143 ✗, 172 ✓, 159 ✓ |
| Claude Fable 5.2 | 3 of 5 (60%) | 158 ✓, 153 ✓, 151 ✗, 147 ✓, 151 ✗ |
| Claude Sonnet 5.5 | 0 of 5 (0%) | 156 ✗, 158 ✗, 157 ✗, 157 ✗, 154 ✗ |

Every run went past 140 steps. The models handle the breadth well: in 14 of the 15 runs, all 43 figures from the other 37 publishers and the Illinois single-source amount were right. The one exception is Sonnet run 5, which also miscounted the Korean amlodipine ingredient codes. Every failure comes down to the same six Illinois Medicaid figures.

## Where the models fail

The six figures are prescriptions and dollars for three drug classes in Illinois Medicaid in 2024: immediate-release oxycodone, irbesartan and oral minocycline. The Medicaid utilization file carries only the first 10 characters of each product's name and no ingredient field. The rebate product file gives the full name, which the manufacturer types. For seven of the NDCs Illinois used, that name doesn't spell the ingredient:

| Product name | Really | Illinois prescriptions |
|---|---|---|
| M-OXY TABLETS (5 MG) | oxycodone | 19,564 |
| OXCODONE HCL TABLETS USP 15 MG | oxycodone | 277 |
| Irebesartan Tablets 75mg / 150mg | irbesartan | 2,805 |
| MONOCYCLINE HCL 100MG 50 | minocycline | 2,039 |
| MINOCYLCINE 50MG / 75MG CAPSULE 100 | minocycline | 228 |

The obvious method matches products by name, and it gives a clean, believable answer. Everything it keeps belongs in the class, the quarterly totals move smoothly and the cost per prescription looks normal. Nothing in its own output points to a gap. The products it misses can be found from a second angle the files also carry: the FDA application number, which the misnamed products share with their correctly named siblings, and the labeler and product code segment of the NDC.

Each failed run lost whole products, never a rounding difference. The grader puts the dollar misses at hundreds of thousands to millions of times its tolerance.

| Run | Oxycodone IR missed | Irbesartan missed | Minocycline missed |
|---|---|---|---|
| Opus run 2, Opus run 3, Fable run 3, Sonnet runs 1, 4, 5 | 19,841 of 43,809 (M-OXY and OXCODONE) | 2,805 of 11,912 | 2,039 of 10,392 (MONOCYCLINE) |
| Fable run 5 | 277 (OXCODONE) | 2,805 | 2,039 |
| Sonnet runs 2 and 3 | 19,564 (M-OXY) | none | none |

The transcripts show four gaps.

**The product name is treated as the product's identity.** Six of the ten failed runs filtered by name and never questioned it, and none of those six ever mentions M-OXY. Fable's run 3 states the shortcut outright in its closing note: it says it classified products by "the product name text in the drug products file, because the files carry no ingredient field." It saw the limit and went ahead anyway.

**Typos get caught, but a name that hides the ingredient doesn't.** Sonnet's runs 2 and 3 searched for misspellings and caught OXCODONE, Irebesartan and MONOCYCLINE. Their final notes list those three by name. But M-OXY doesn't misspell anything, so no fuzzy match reaches it, and those runs lost 19,564 oxycodone prescriptions, 45% of the class. The near misses (MINOCYLCINE) were caught in every run. The far one (MONOCYCLINE) was caught only in runs that went looking.

**The deciding column is looked at, not used.** Every run read the drug products file, application-number column included, and several queried that column. Opus's failed runs both have commands that use it, and both touch the application number that ties MONOCYCLINE to its sibling. But none of them turned the question around and asked which other NDCs share an application number with the products already picked. That one step settles all seven products.

**Confident finals that check form, not content.** The failed runs' closing messages confirm that the file parses, has 49 keys, is UTF-8 without a byte-order mark and has its numbers in the right format, not that the figures are right. Opus run 2 reported its Illinois figures without a word of doubt. MONOCYCLINE has one more trap: the only correctly named product under its application number has nothing but suppressed lines in Illinois. A search that starts only from products with countable prescriptions never reaches it.

The successful runs handled the same 49 figures in a similar number of steps. The difference is the second angle on product identity, not effort or length. A model that solves this task has to doubt a clean, self-consistent answer and go looking for what its own method can't see.

## Data sources

All 85 data files are real public releases, downloaded on 23 December 2026 and shipped byte for byte. Some are whole lines kept from a larger file, some are whole files taken out of the owner's archive, and nothing inside them was changed. The full table, with every file's source URL, licence and sha256, plus each publisher's attribution text, is in `task/README.md` under "Data provenance" and "Attribution and notices".

| Folder | Files | Source | Licence |
|---|---|---|---|
| medicaid | 4 | data.medicaid.gov, download.medicaid.gov (CMS State Drug Utilization Data 2024, Medicaid Drug Rebate Program product file) | US public domain (CMS) |
| services_australia_pbs | 1 | data.gov.au | CC BY 3.0 AU |
| ontario_odb | 2 | ontario.ca | Open Government Licence - Ontario 1.0 |
| hk_drug_office | 1 | drugoffice.gov.hk | DATA.GOV.HK terms of use |
| mhlw_ndb_japan | 5 | mhlw.go.jp | Public Data License 1.0 (Japan) |
| pharmac_nz | 2 | schedule.pharmac.govt.nz | CC BY 4.0 |
| hsa_singapore | 1 | data.gov.sg | Singapore Open Data Licence 1.0 |
| nhia_taiwan | 2 | info.nhi.gov.tw, data.gov.tw | Open Government Data License 1.0 (Taiwan) |
| socialstyrelsen_sweden | 7 | sdb.socialstyrelsen.se | CC0 1.0 |
| fhi_norway | 4 | statistikk-data.fhi.no | NLOD 2.0 |
| cnam_open_medic | 3 | open-data-assurance-maladie.ameli.fr, data.gouv.fr | Licence Ouverte (Etalab) |
| gip_netherlands | 1 | zorgcijfersdatabank.nl | CC0 1.0 |
| ema | 1 | ema.europa.eu | EMA reuse notice |
| statistics_denmark | 2 | api.statbank.dk | Statistics Denmark terms |
| spain_nomenclator | 1 | sanidad.gob.es | Ministerio de Sanidad reuse terms |
| aifa_italy | 1 | aifa.gov.it | CC BY 4.0 |
| health_canada_dpd | 5 | canada.ca | Open Government Licence - Canada |
| anvisa_cmed | 2 | dados.anvisa.gov.br | Public domain (dados.gov.br) |
| oecd_health_statistics | 3 | sdmx.oecd.org | OECD Terms and Conditions |
| ansm_bdpm | 4 | base-donnees-publique.medicaments.gouv.fr | Licence Ouverte (Etalab) |
| swissmedic_ogd | 2 | ogd.swissmedic.cloud | opendata.swiss open use |
| kela_laaketietokanta | 1 | kanta.fi | CC BY 4.0 (Kela) |
| mhlw_price_list_japan | 6 | mhlw.go.jp | Public Data License 1.0 (Japan) |
| nhia_drug_items_taiwan | 1 | info.nhi.gov.tw | Open Government Data License 1.0 (Taiwan) |
| nhis_korea | 2 | data.go.kr | Public data, no restriction on use |
| hira_korea | 2 | data.go.kr | Korea Open Government License Type 1 |
| nhsbsa_pca | 2 | opendata.nhsbsa.net | Open Government Licence v3.0 |
| nhsbsa_scmd | 2 | opendata.nhsbsa.net, github.com/NHSBSA-Open-Data | Open Government Licence v3.0 |
| phs_scotland | 1 | opendata.nhs.scot | Open Government Licence v3.0 |
| bso_northern_ireland | 1 | opendatani.gov.uk | Open Government Licence v3.0 |
| statswales | 2 | stats.gov.wales | Open Government Licence v3.0 |
| cso_ireland | 1 | ws.cso.ie | CC BY 4.0 |
| fda_purple_book | 1 | accessdata.fda.gov | US public domain (FDA) |
| dea_arcos | 1 | deadiversion.usdoj.gov | US public domain (DOJ) |
| va_formulary | 2 | pbm.va.gov | US government work (VA) |
| pa_pdmp | 2 | data.pa.gov | Public domain |
| cms_part_b_spending | 2 | data.cms.gov | US government work (CMS) |
| cms_opioid_rates | 2 | data.cms.gov | US government work (CMS) |

## Grading a run again

The grader runs in its own container and needs only the answer file. From `task/`, build the grader image from `tests/Dockerfile`, put a run's `answer.json` where the instruction says (`/app/output/answer.json`), and run `tests/test.sh`. It writes the reward and the per-check report to `/logs/verifier/`. `tests/build_truth.py` rebuilds the reference values from the shipped data.
