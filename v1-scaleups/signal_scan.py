"""Hiring-signal scan for B2B account targeting.

Reads companies.csv (name, ats, slug), queries each company's PUBLIC job board
(Greenhouse, Lever, Personio, Ashby) and flags open roles in information security,
security awareness, GRC or compliance. An open security role is a buying signal for
a security-awareness platform: the company is investing in the topic right now.

Usage:  python signal_scan.py companies.csv signals.csv
Only public endpoints are used; no login, no scraping of protected sites.
"""
import csv, json, re, sys, urllib.request, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "account-research-prototype/0.1"}
# Strong = the role owns people-side security (awareness, GRC, CISO office); medium = broader security.
STRONG = re.compile(r"(awareness|\bciso\b|information security|informationssicherheit|\bisms\b|iso ?27001|\bgrc\b|"
                    r"governance, risk|cyber ?risk|security compliance|it-sicherheitsbeauftragt)", re.I)
MEDIUM = re.compile(r"(cyber|it[- ]security|it-sicherheit|security engineer|security architect|security analyst|cloud & security|soc\b)", re.I)
EXCLUDE = re.compile(r"(physical|werkschutz|travel security|transport security|food safety|arbeitssicherheit|ground safety)", re.I)

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read()

def jobs(ats, slug):
    """Return a list of (title, location, url, date) from a public job board."""
    if ats == "greenhouse":
        for base in ("boards-api.greenhouse.io", "boards-api.eu.greenhouse.io"):
            try:
                d = json.loads(get(f"https://{base}/v1/boards/{slug}/jobs"))
                return [(j["title"], j["location"]["name"], j["absolute_url"], j["updated_at"][:10]) for j in d["jobs"]]
            except Exception:
                continue
    if ats == "lever":
        d = json.loads(get(f"https://api.lever.co/v0/postings/{slug}?mode=json"))
        return [(j["text"], j["categories"].get("location", ""), j["hostedUrl"], "") for j in d]
    if ats == "ashby":
        d = json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
        return [(j["title"], j.get("location", ""), j["jobUrl"], (j.get("publishedAt") or "")[:10]) for j in d["jobs"]]
    if ats == "personio":
        for dom in ("de", "com"):
            try:
                x = ET.fromstring(get(f"https://{slug}.jobs.personio.{dom}/xml?language=en"))
                return [(p.findtext("name"), p.findtext("office"), f"https://{slug}.jobs.personio.{dom}/job/{p.findtext('id')}",
                         (p.findtext("createdAt") or "")[:10]) for p in x.findall("position")]
            except Exception:
                continue
    raise ValueError(f"no public board found for {ats}:{slug}")

def scan(row):
    try:
        found = jobs(row["ats"], row["slug"])
    except Exception as e:
        return row, None, str(e)
    hits = []
    for title, loc, url, date in found:
        if EXCLUDE.search(title or ""):
            continue
        if STRONG.search(title or ""):
            hits.append(("strong", title, loc, url, date))
        elif MEDIUM.search(title or ""):
            hits.append(("medium", title, loc, url, date))
    return row, (len(found), hits), ""

if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    with ThreadPoolExecutor(12) as ex:
        results = list(ex.map(scan, rows))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["company", "open_roles_total", "signal_strength", "role_title", "location", "url", "posted_or_updated"])
        for row, res, err in results:
            if res is None:
                print(f"  skipped {row['name']}: {err}")
                continue
            total, hits = res
            for h in sorted(hits, key=lambda h: h[0] != "strong"):
                w.writerow([row["name"], total, *h])
            print(f"  {row['name']}: {total} open roles, {sum(h[0]=='strong' for h in hits)} strong / {sum(h[0]=='medium' for h in hits)} medium signals")
