"""Map group structure and size for each account from Wikidata (public, free).

For every company it searches Wikidata, accepts a match only if the normalised
name is equal and the entity is located in Germany, then reads:
parent organisation (P749), number of subsidiaries listed (P355), employees (P1128,
latest value), industry (P452), headquarters (P159) and website (P856).
Unmatched companies stay NOT FOUND: no guessing. (A first version matched "Freitag" to a
newspaper and "Scheidt" to a village; the organisation filter and exact-name rule fix that.)

Usage:  python enrich_wikidata.py accounts_in.csv accounts_out.csv
The input needs a 'company' column; the other columns are kept.
"""
import csv, json, re, sys, time, urllib.error, urllib.parse, urllib.request

UA = {"User-Agent": "account-research-prototype/0.2 (educational prototype)"}
LEGAL = r"\b(gmbh|ag|se|kg|kgaa|co|mbh|ug|wpg|01)\b"


def norm(name):
    n = re.sub(r"[&+.,()\-]", " ", name.lower())
    return re.sub(r"\s+", " ", re.sub(LEGAL, " ", n)).strip()


def get(url, tries=5):
    """GET with backoff: Wikidata answers 429 when called too fast."""
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After", "0") or 0) or 5 * (attempt + 1))


def candidates(name):
    q = urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "de",
                                "type": "item", "limit": 7, "format": "json"})
    return get("https://www.wikidata.org/w/api.php?" + q).get("search", [])


QUERY = """
SELECT ?item ?itemLabel ?parentLabel ?industryLabel ?hqLabel ?website
       (COUNT(DISTINCT ?sub) AS ?subs) (MAX(?empDate) AS ?lastDate) WHERE {
  VALUES ?item { %s }
  ?item wdt:P17|wdt:P159/wdt:P17 wd:Q183 .
  # must look like a company (legal form, industry, headcount, revenue, subsidiaries, parent, CEO, products or headquarters)
  FILTER EXISTS { ?item wdt:P1454|wdt:P452|wdt:P1128|wdt:P2139|wdt:P355|wdt:P749|wdt:P169|wdt:P1056|wdt:P159 ?companyFact }
  OPTIONAL { ?item wdt:P749 ?parent }
  OPTIONAL { ?item wdt:P355 ?sub }
  OPTIONAL { ?item wdt:P452 ?industry }
  OPTIONAL { ?item wdt:P159 ?hq }
  OPTIONAL { ?item wdt:P856 ?website }
  OPTIONAL { ?item p:P1128 ?st . ?st pq:P585 ?empDate }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,de". }
} GROUP BY ?item ?itemLabel ?parentLabel ?industryLabel ?hqLabel ?website
"""

EMP = """
SELECT ?emp ?date WHERE { wd:%s p:P1128 ?st . ?st ps:P1128 ?emp . OPTIONAL { ?st pq:P585 ?date } }
ORDER BY DESC(?date) LIMIT 1
"""


def sparql(q):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    return get(url)["results"]["bindings"]


def enrich(name):
    target = norm(name)
    ids = [c["id"] for c in candidates(name)
           if norm(c.get("label", "")) == target or norm(c.get("match", {}).get("text", "")) == target]
    if not ids:
        return None
    rows = sparql(QUERY % " ".join("wd:" + i for i in ids))
    if not rows:
        return None
    qid = rows[0]["item"]["value"].rsplit("/", 1)[1]
    v = lambda k: sorted({r[k]["value"] for r in rows if k in r})
    emp = sparql(EMP % qid)
    employees = ""
    if emp:
        employees = emp[0]["emp"]["value"].split(".")[0]
        if "date" in emp[0]:
            employees += f" ({emp[0]['date']['value'][:4]})"
    return {"wikidata": "https://www.wikidata.org/wiki/" + qid,
            "parent": "; ".join(p for p in v("parentLabel") if p != rows[0]["itemLabel"]["value"]) or "none listed",
            "subsidiaries_listed": rows[0].get("subs", {}).get("value", "0"),
            "employees_wikidata": employees or "NOT FOUND",
            "industry": "; ".join(v("industryLabel")) or "NOT FOUND",
            "hq": "; ".join(v("hqLabel")) or "NOT FOUND",
            "website": "; ".join(v("website"))[:120] or "NOT FOUND"}


def main(src, dst):
    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    extra = ["wikidata", "parent", "subsidiaries_listed", "employees_wikidata", "industry", "hq", "website"]
    for r in rows:
        try:
            e = enrich(r["company"])
        except Exception as ex:  # network problem: mark it, do not pretend the data does not exist
            e = {k: "ERROR, run again" for k in extra}
            print(f"  {r['company']}: error {ex}", file=sys.stderr)
        e = e or {k: "NOT FOUND" for k in extra}
        r.update(e)
        print(f"  {r['company'][:40]:40} -> {e['wikidata'][-12:]:12} parent: {e['parent'][:30]:30} emp: {e['employees_wikidata']}")
        time.sleep(2)
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
