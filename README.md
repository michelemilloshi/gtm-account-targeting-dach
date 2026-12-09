# Account targeting and CRM hygiene for revel8 (prototype)

[![tests](https://github.com/michelemilloshi/gtm-account-targeting-dach/actions/workflows/tests.yml/badge.svg)](https://github.com/michelemilloshi/gtm-account-targeting-dach/actions/workflows/tests.yml)

A go-to-market workflow I built in Claude Code on 6 December 2026, as a work sample for the Applied AI Intern – Go-to-Market role. It covers four tasks from the job posting: **smarter account targeting**, **group structure mapping**, **routing with a morning list for each BDR**, and **pipeline hygiene**.

The idea: a German company that hires an information security officer (ISB), an ISMS manager or a NIS2 lead is working on security right now. Employee awareness is part of that job, so these companies are the right accounts for revel8 this month.

## The output in 30 seconds

From 1,534 public job postings to 18 accounts, 6 of them in tier A ([accounts_dach.csv](accounts_dach.csv)):

| Account | Region | Signal (public job posting) | Published |
|---|---|---|---|
| Freitag Gruppe | Bayern | Informationssicherheitsbeauftragter (ISB), IT Security & ISMS | 2026-12-04 |
| Vaillant | Nordrhein-Westfalen | Group ISMS Manager | 2026-12-01 |
| FENECON | Bayern | Informationssicherheitsbeauftragter (ISB) | 2026-09-28 |
| Knorr-Bremse | Bayern | Security Architect & Program Office Lead | 2026-11-06 |
| Pharmatechnik | Bayern | Informationssicherheitsbeauftragter | 2026-11-26 |
| Telair International | Bayern | Cyber Security Engineer | 2026-11-23 |

Each BDR gets a card like this one in [morning_list.md](morning_list.md):

> **1. Freitag Gruppe** (tier A, Parsberg, Oberpfalz)  
> Signal: Informationssicherheitsbeauftragter (ISB) (m/w/d) - IT Security & ISMS, published 2026-12-04  
> Why: "Teil der Freitag Gruppe", "über 3000 Mitarbeitern"; ISMS, ISO 27001, NIS2, awareness. Same posting as Ing. Ludwig Freitag Elektro: one account  
> Ask: When the new ISB starts, which awareness measures for employees are already running, and which are planned for 2027? Is NIS2 one of the drivers?  
> Next: Today: research the contact, call, then send the first message

The CRM check reads a deals export and lists what needs attention ([crm_issues_demo.csv](crm_issues_demo.csv), demo data).

## How it works

```
ba_scan.py              public job board of the German Federal Employment Agency
     |                  -> 1,534 security postings (8 search terms, last 30 days)
     |                  -> filters: staffing agencies, security vendors, non-security titles
     v
ba_signals.csv          346 employers, scored by signal strength, postings, region
     |
classify_with_claude.py Claude reads each posting: buyer, staffing agency, vendor,
     |                  competitor or public sector? group? fit? (JSON schema output)
     v
claude_review.csv       top 45 employers with verdict and the quote that decided it
     |
build_accounts.py       buyers only, minus existing revel8 customers
     |                  + merges entities of the same group (Freitag, WVV, Diehl)
     |                  + group and size from Wikidata (enrich_wikidata.py)
     |                  + score, owner by territory, first question, next action
     v
accounts_dach.csv  and  morning_list.md (top 5 accounts per BDR)

crm_check.py            reads a deals export (own format or HubSpot labels) and flags
                        duplicates, stale deals, missing or overdue next steps,
                        missing owners and amounts
```

## Run it

```
python ba_scan.py ba_signals.csv --days 30 --details 60
python classify_with_claude.py ba_signals.csv claude_review.csv --top 45   # needs an Anthropic API key
python build_accounts.py ba_signals.csv claude_review.csv accounts_dach.csv
python crm_check.py crm_demo_hubspot.csv --today 2026-12-06
python -m unittest discover tests                                          # 14 offline tests
```
Python 3 standard library, except `classify_with_claude.py` (`pip install -r requirements.txt`). The tests run on GitHub Actions at every push.

## Results on 6 December 2026
- **Signals:** 1,534 postings, 346 employers left after removing 85 staffing agencies, 110 security vendors or consultancies, student roles and non-security titles.
- **Claude review of the top 45:**
  - 21 buyers;
  - 7 staffing agencies (one names its client: Rheinmetall Electronics);
  - 7 security vendors;
  - 6 public bodies, kept apart until sales confirms they are in the ICP;
  - 2 competitors (8com and Hornetsecurity, both sell security awareness);
  - 2 unclear.
  - Keywords alone had put agencies like Peak One and YER at the top.
- **Accounts:** 18 after merging group entities, 6 in tier A. Examples:
  - Freitag Gruppe: 28 companies, 3,000+ employees, ISB with NIS2 and awareness;
  - Vaillant: group ISMS manager, about 16,000 employees;
  - Knorr-Bremse in Munich;
  - FENECON, Pharmatechnik and Telair, all in Bavaria.
- **Routing:** 9 accounts for the south (Bavaria, Baden-Württemberg), 9 for north and west. BDR names are placeholders.
- **Wikidata:** matched 14 of 18 accounts, but it lists a parent company for only 3 and a headcount for only 3. Most group and size data comes from the posting text. The other 4 accounts stay NOT FOUND.
- **CRM demo:** 7 deals, 11 issues; HubSpot-format demo: 3 deals, 7 issues. **Both demo files are invented test data.**

## Errors I found and fixed
- **Keyword search pulled in the wrong jobs.** It returned occupational safety ("Arbeitssicherheit"), export compliance and consultancies hiring consultants for their clients. Fixed with a security-title filter, an exclude list and the Claude review.
- **Wikidata matched the wrong entities.** "Freitag" matched a newspaper and "Scheidt" a village. Matches now need the exact company name, a German location and a company fact (legal form, industry, headcount, parent and so on). A network error is written as "ERROR, run again", never as NOT FOUND.
- **Baden-Württemberg accounts went to the wrong BDR.** The API writes the region as "Baden_Wuerttemberg" and the routing table did not match that spelling. Regions are now normalised, and a test covers it.
- **Old postings scored too high.** DKV's posting was first published in May. Postings older than about 90 days now lose a point.
- **v1 (folder `v1-scaleups/`) targeted the wrong companies.** It scanned tech scale-ups on Greenhouse, Lever, Ashby and Personio. revel8's customers are enterprises and the Mittelstand, and those post on the federal job board, so v2 uses that.

## Limits and next steps
- **The Claude review in `claude_review.csv` was not made through the API.** I made it in a Claude Code session with the same rules as `classify_with_claude.py`. The script is ready, but I did not run it because it needs an API key and costs money per request.
- **The HubSpot column names are not checked against a real export yet.** They come from HubSpot's list of default deal properties. "Associated Company" in particular still has to be checked.
- **Next steps:**
  - read accounts and customers from HubSpot instead of CSV files;
  - write the signal into a HubSpot property and create a task for the owner;
  - run the scan every Monday in Make or n8n;
  - find the contact person for each account;
  - draft the first message in the language of the contact.
