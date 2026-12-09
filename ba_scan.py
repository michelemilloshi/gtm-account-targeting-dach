"""Find German companies that are hiring for information security right now.

Source: the public job search API of the German Federal Employment Agency
(Bundesagentur fuer Arbeit), which lists jobs from companies of every size,
including the Mittelstand and large enterprises that do not use Greenhouse or Lever.

For each search term (Informationssicherheit, ISMS, NIS2, Security Awareness, ...)
it collects the postings of the last N days, groups them by employer, drops staffing
agencies, reads the posting text for headcount and NIS2 / ISO 27001 / awareness
mentions, and scores every employer.

Usage:  python ba_scan.py ba_signals.csv [--days 30] [--details 40]
Public API, no login. Output is a research list, not a list of contacts.
"""
import argparse, base64, csv, json, re, sys, time, urllib.parse, urllib.request
from collections import defaultdict

API = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
HEAD = {"X-API-Key": "jobboerse-jobsuche", "User-Agent": "account-research-prototype/0.2"}
TERMS = ["Informationssicherheit", "Informationssicherheitsbeauftragter", "ISMS", "NIS2",
         "ISO 27001", "Security Awareness", "CISO", "Cyber Security"]

# the title must be about information security at all (the API search is fuzzy)
SECURITY = re.compile(r"(informationssicherheit|\bisms\b|\bisb\b|\bciso\b|cyber|it-sicherheit|it security|"
                      r"security|nis ?2|iso ?27001|\bgrc\b)", re.I)
NOT_SECURITY = re.compile(r"(arbeitssicherheit|arbeitsschutz|export|werkschutz|objektschutz|sicherheitsdienst|"
                          r"food|lebensmittel|brandschutz|fachkraft für arbeit)", re.I)
STRONG = re.compile(r"(informationssicherheitsbeauftragt|\bisb\b|\bciso\b|\bisms\b|awareness|nis ?2|iso ?27001|"
                    r"\bgrc\b|head of (it-)?security|leiter (der )?informationssicherheit)", re.I)
# companies that sell security work to clients are vendors or partners, not buyers
PROVIDER_TITLE = re.compile(r"(berater|consultant|beratung|auditor|pre-?sales|vertrieb|sales|account manager|"
                            r"partner manager|penetration|pentest)", re.I)
PROVIDER_FIRM = re.compile(r"(consult|beratung|berater|partners|deloitte|kpmg|pwc|\bey\b|accenture|capgemini|"
                           r"t[üu]v|dekra|bechtle|cancom|computacenter|datagroup|secunet|sopra|msg|adesso|cgi\b|system ?vertrieb|systemhaus)", re.I)
# public bodies: kept, but in a separate segment until sales confirms they are in the ICP
PUBLIC = re.compile(r"(kreis|stadt |landkreis|ministerium|landesamt|generaldirektion|bundes|gemeinde|universit|hochschule|"
                    r"kd[öo]r|\ba[öo]r\b|anstalt|körperschaft|zweckverband|landratsamt|polizei|archiv)", re.I)
# employers that place staff for others: their postings are not a buying signal of their own
AGENCY = re.compile(r"(personal|zeitarbeit|recruit|staffing|hays|randstad|adecco|experis|gulp|brunel|amadeus fire|"
                    r"etengo|solcom|ferchau|akkodis|manpower|robert half|page (group|personnel)|michael page|"
                    r"computer futures|westhouse|orizon|dis ag|jobs? ?(gmbh|ag)|stellen|karriere|headhunt|talent)", re.I)
TOPIC = re.compile(r"(NIS ?2|ISO ?27001|awareness|sensibilisier|schulung|phishing|social engineering|TISAX|KRITIS|DORA|BSI)", re.I)
HEADCOUNT = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d{2,6})\s*\+?\s*(?:Mitarbeitende|Mitarbeiter(?:innen)?|Beschäftigte|"
                       r"Kolleginnen und Kollegen|employees)", re.I)


def get(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEAD), timeout=30) as r:
                return json.load(r)
        except Exception:
            time.sleep(1 + attempt)
    return {}


def search(term, days):
    out, page = [], 1
    while page <= 5:
        d = get("/pc/v6/jobs", {"was": term, "angebotsart": 1, "veroeffentlichtseit": days,
                                "size": 100, "page": page})
        res = d.get("ergebnisliste", [])
        out += res
        if len(res) < 100:
            break
        page += 1
    return out


def details(refnr):
    d = get("/pc/v4/jobdetails/" + base64.b64encode(refnr.encode()).decode())
    return d.get("stellenangebotsBeschreibung", "") or ""


def norm(name):
    return re.sub(r"\s+", " ", re.sub(r"\b(gmbh|ag|se|kg|co|mbh|& ?co\.?|kgaa|e\.v\.)\b", "", name.lower())).strip(" .,&-")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--details", type=int, default=40, help="read the full text of the top N employers")
    a = ap.parse_args()

    jobs = {}
    for t in TERMS:
        for j in search(t, a.days):
            jobs[j["referenznummer"]] = j
    print(f"{len(jobs)} unique postings from {len(TERMS)} search terms, last {a.days} days")

    firms = defaultdict(list)
    skipped_agencies, providers = set(), set()
    for j in jobs.values():
        firm = j.get("firma", "").strip()
        title = j.get("stellenangebotsTitel", "")
        if not firm:
            continue
        if AGENCY.search(firm):
            skipped_agencies.add(firm)
            continue
        if re.search(r"(werkstudent|praktik|ausbildung|duales studium|trainee)", title, re.I):
            continue  # student roles are a weak signal of budget
        if not SECURITY.search(title) or NOT_SECURITY.search(title):
            continue
        if PROVIDER_FIRM.search(firm) or PROVIDER_TITLE.search(title):
            providers.add(firm)
            continue
        firms[norm(firm)].append(j)
    print(f"{len(firms)} employers left; removed {len(skipped_agencies)} staffing agencies, "
          f"{len(providers)} security vendors or consultancies, student roles and non-security titles")

    rows = []
    for key, js in firms.items():
        js.sort(key=lambda j: j.get("datumErsteVeroeffentlichung", ""), reverse=True)
        strong = [j for j in js if STRONG.search(j["stellenangebotsTitel"])]
        top = (strong or js)[0]
        loc = (top.get("stellenlokationen") or [{}])[0].get("adresse", {})
        score, why = 0, []
        if strong:
            score += 2; why.append("strong title (ISMS, ISB, CISO, NIS2, ISO 27001, GRC or awareness) +2")
        else:
            score += 1; why.append("other security role +1")
        if len(js) > 1:
            score += 1; why.append(f"{len(js)} security postings +1")
        if loc.get("region") == "BAYERN":
            score += 1; why.append("Bavaria +1")
        rows.append({"segment": "public sector" if PUBLIC.search(js[0]["firma"]) else "company",
                     "company": js[0]["firma"], "city": loc.get("ort", ""), "region": loc.get("region", "").title(),
                     "security_postings": len(js), "signal_title": top["stellenangebotsTitel"],
                     "first_published": top.get("datumErsteVeroeffentlichung", ""),
                     "source_url": "https://www.arbeitsagentur.de/jobsuche/jobdetail/" + top["referenznummer"],
                     "refnr": top["referenznummer"], "score": score, "score_breakdown": "; ".join(why),
                     "topics_in_text": "", "headcount_in_text": ""})

    rows.sort(key=lambda r: (-r["score"], -r["security_postings"], r["company"]))
    # read the full posting text only for the best employers (keeps the load on the API small)
    for r in rows[:a.details]:
        text = details(r["refnr"])
        topics = sorted({m.group(0).upper().replace(" ", "") for m in TOPIC.finditer(text)})
        r["topics_in_text"] = ", ".join(topics)
        hc = HEADCOUNT.search(text)
        r["headcount_in_text"] = hc.group(0) if hc else "NOT FOUND"
        if any(t in topics for t in ("NIS2", "ISO27001", "AWARENESS", "SCHULUNG", "PHISHING", "SENSIBILISIER")):
            r["score"] += 1
            r["score_breakdown"] += "; text names NIS2, ISO 27001, awareness or training +1"
        time.sleep(0.2)
    rows.sort(key=lambda r: (-r["score"], -r["security_postings"], r["company"]))
    for r in rows:
        r["tier"] = "A" if r["score"] >= 4 else "B" if r["score"] >= 3 else "C"

    cols = ["tier", "score", "segment", "company", "city", "region", "security_postings", "signal_title", "first_published",
            "headcount_in_text", "topics_in_text", "score_breakdown", "source_url", "refnr"]
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"tiers: A={sum(r['tier']=='A' for r in rows)}, B={sum(r['tier']=='B' for r in rows)}, "
          f"C={sum(r['tier']=='C' for r in rows)} -> {a.out}")
    for r in rows[:25]:
        print(f"  {r['tier']} {r['score']} {r['segment'][:7]:7} {r['company'][:38]:38} {r['city'][:18]:18} {r['signal_title'][:60]}")


if __name__ == "__main__":
    main()
