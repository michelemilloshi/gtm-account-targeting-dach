"""Turn signals into a prioritised, routed account list and one morning list per BDR.

Steps:
 1. keep only employers that Claude classified as buyers (claude_review.csv), minus existing customers
 2. merge entities of the same group into one account (e.g. two Freitag companies)
 3. add group structure and size from Wikidata (enrich_wikidata.py)
 4. score, route to a BDR by territory, write a first question and the next action
Usage:  python build_accounts.py ba_signals.csv claude_review.csv accounts_dach.csv
Writes also morning_list.md. BDR names in TERRITORIES are placeholders.
"""
import csv, re, sys, time
from collections import OrderedDict
from enrich_wikidata import enrich

TERRITORIES = {"bayern": "BDR DACH South (placeholder)", "baden wuerttemberg": "BDR DACH South (placeholder)"}
DEFAULT_OWNER = "BDR DACH North/West (placeholder)"
STALE_BEFORE = "2026-09-07"  # postings older than about 90 days are a weaker signal


def headcount(text):
    m = re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d+)", text or "")
    return int(re.sub(r"[.,]", "", m.group(1))) if m else 0


def owner_for(region):
    """The API writes regions as 'Bayern' or 'Baden_Wuerttemberg': normalise before matching."""
    key = region.lower().replace("_", " ").replace("-", " ").replace("ü", "ue").strip()
    return TERRITORIES.get(key, DEFAULT_OWNER)


def pretty_region(region):
    """'Nordrhein_Westfalen' -> 'Nordrhein-Westfalen', 'Baden_Wuerttemberg' -> 'Baden-Württemberg'."""
    name = region.replace("_", "-")
    for plain, umlaut in (("Wuerttemberg", "Württemberg"), ("Thueringen", "Thüringen")):
        name = name.replace(plain, umlaut)
    return name


def lookup_names(acc):
    """Names to try on Wikidata: the entity without legal form, then the group. Never a single loose word."""
    names = []
    for raw in acc["entities"][:1] + [acc["account"]]:
        n = re.sub(r"(&|\+)\s*Co\.?\s*KG|\b(GmbH|AG|SE|KG|KGaA|mbH|WPG|01)\b", " ", raw)
        words = list(OrderedDict.fromkeys(n.split()))  # drops repeated words ("Commerz Real AG Commerz Real")
        n = " ".join(words).strip(" &+,-")
        for cand in (n, " ".join(n.split()[:2]) if len(n.split()) > 2 else ""):  # "Commerz Real Düsseldorf" -> "Commerz Real"
            if cand and cand not in names:
                names.append(cand)
    return names


def first_question(acc):
    t, title = acc["topics_in_text"], acc["signal_title"].lower()
    if "informationssicherheitsbeauftragt" in title or "isb" in title:
        q = "When the new ISB starts, which awareness measures for employees are already running, and which are planned for 2027?"
    elif "isms" in title:
        q = "Your ISMS covers the whole group: how do you prove to an auditor that employees in every company are trained?"
    else:
        q = "Who owns security awareness for employees today: the security team, IT or HR?"
    if "NIS2" in t:
        q += " Is NIS2 one of the drivers?"
    return q


def next_action(tier):
    return {"A": "Today: research the contact, call, then send the first message",
            "B": "This week: add to the email sequence",
            "C": "Monitor: re-check in 30 days"}[tier]


def main(signals, review, out):
    sig = {r["company"]: r for r in csv.DictReader(open(signals, encoding="utf-8"))}
    rev = [r for r in csv.DictReader(open(review, encoding="utf-8")) if r["verdict"] == "buyer"]
    # never prospect existing customers (in production: read them from HubSpot)
    customers = [c["company"].lower() for c in csv.DictReader(open("existing_customers.csv", encoding="utf-8"))]
    excluded = [r["company"] for r in rev if any(c in r["company"].lower() for c in customers)]
    rev = [r for r in rev if r["company"] not in excluded]
    print(f"existing customers excluded: {len(excluded)} {excluded}")

    accounts = OrderedDict()
    for r in rev:
        key = r["group"] or r["company"]
        s = sig[r["company"]]
        a = accounts.setdefault(key, {"account": key, "entities": [], "signal_title": s["signal_title"],
                                      "city": s["city"], "region": s["region"], "first_published": s["first_published"],
                                      "headcount_in_text": s["headcount_in_text"], "topics_in_text": s["topics_in_text"],
                                      "fit": r["fit"], "claude_reason": r["reason"], "source_url": s["source_url"],
                                      "ba_score": int(s["score"]), "postings": 0})
        a["entities"].append(r["company"])
        a["postings"] += int(s["security_postings"])
        if int(s["score"]) > a["ba_score"]:  # keep the strongest signal of the group
            a.update(signal_title=s["signal_title"], source_url=s["source_url"], ba_score=int(s["score"]),
                     city=s["city"], region=s["region"])

    rows = []
    for a in accounts.values():
        wd = {}
        for name in lookup_names(a):
            try:
                wd = enrich(name) or {}
            except Exception:
                wd = {k: "ERROR, run again" for k in ("parent", "subsidiaries_listed", "employees_wikidata",
                                                      "industry", "wikidata")}
            time.sleep(2)
            if wd:
                break
        score, why = a["ba_score"], [f"job board signal {a['ba_score']}"]
        if a["fit"] == "high":
            score += 1; why.append("Claude: awareness/training fit high +1")
        elif a["fit"] == "low":
            score -= 1; why.append("Claude: fit low -1")
        size = max(headcount(a["headcount_in_text"]), headcount(wd.get("employees_wikidata", "")))
        if size >= 1000:
            score += 1; why.append(f"{size:,} employees stated +1")
        if a["first_published"] and a["first_published"] < STALE_BEFORE:
            score -= 1; why.append(f"posting open since {a['first_published']} -1")
        if len(a["entities"]) > 1:
            why.append(f"{len(a['entities'])} group entities hiring")
        tier = "A" if score >= 5 else "B" if score >= 4 else "C"
        # name the account after the group only when several group entities are hiring
        name = a["account"] if len(a["entities"]) > 1 else a["entities"][0]
        rows.append({"tier": tier, "score": score, "account": name, "group_in_posting": a["account"] if a["account"] != name else "",
                     "entities": "; ".join(a["entities"]), "owner": owner_for(a["region"]),
                     "city": a["city"], "region": pretty_region(a["region"]), "signal_title": a["signal_title"],
                     "first_published": a["first_published"], "source_url": a["source_url"],
                     "claude_reason": a["claude_reason"], "topics_in_text": a["topics_in_text"],
                     "headcount_in_text": a["headcount_in_text"],
                     "parent_wikidata": wd.get("parent", "NOT FOUND"),
                     "subsidiaries_listed": wd.get("subsidiaries_listed", "NOT FOUND"),
                     "employees_wikidata": wd.get("employees_wikidata", "NOT FOUND"),
                     "industry_wikidata": wd.get("industry", "NOT FOUND"),
                     "wikidata": wd.get("wikidata", "NOT FOUND"),
                     "score_breakdown": "; ".join(why), "first_question": "", "next_action": ""})
    rows.sort(key=lambda r: (-r["score"], r["account"]))
    for r in rows:
        r["first_question"] = first_question(r)
        r["next_action"] = next_action(r["tier"])

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    with open("morning_list.md", "w", encoding="utf-8") as f:
        f.write("# Morning list\n\nGenerated by build_accounts.py from public job postings. Drafts for review, nothing is sent.\n")
        for owner in sorted({r["owner"] for r in rows}):
            mine = [r for r in rows if r["owner"] == owner][:5]
            f.write(f"\n## {owner}\n")
            for i, r in enumerate(mine, 1):
                f.write(f"\n**{i}. {r['account']}** (tier {r['tier']}, {r['city']})  \n"
                        f"Signal: {r['signal_title']}, published {r['first_published']} ([posting]({r['source_url']}))  \n"
                        f"Why: {r['claude_reason']}  \n"
                        f"Group: {r['parent_wikidata']} | employees: {r['headcount_in_text']} (posting), "
                        f"{r['employees_wikidata']} (Wikidata)  \n"
                        f"Ask: {r['first_question']}  \n"
                        f"Next: {r['next_action']}\n")
    print(f"{len(rows)} accounts, A={sum(r['tier']=='A' for r in rows)}, B={sum(r['tier']=='B' for r in rows)}, "
          f"C={sum(r['tier']=='C' for r in rows)} -> {out}, morning_list.md")
    for r in rows:
        print(f"  {r['tier']} {r['score']} {r['account'][:28]:28} {r['owner'][:22]:22} {r['score_breakdown']}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
