"""CRM hygiene check for a deals export (for example a HubSpot deals CSV).

Flags the problems that make a pipeline unreliable for BDRs and AEs:
  - duplicate companies (same domain, or same name after removing GmbH, AG, SE, www, ...)
  - open deals with no next step, or a next step date already in the past
  - open deals with no activity for more than N days (default 21)
  - open deals with no owner or no amount

Usage:  python crm_check.py deals.csv [--today 2026-12-06] [--stale-days 21] [--out issues.csv]
Columns: either the short names (deal_id, company, domain, owner, stage, amount_eur,
last_activity, next_step, next_step_date) or the labels of a HubSpot deals export
("Record ID", "Deal Name", "Deal owner", "Deal Stage", "Amount", "Last Activity Date",
"Next step", "Next Activity Date", "Associated Company"). Header case does not matter.
The script only reads the file; it never writes back to the CRM.
"""
import argparse, csv, datetime as dt, re
from collections import defaultdict

CLOSED = {"closed won", "closed lost"}
LEGAL_FORMS = r"\b(gmbh|ag|se|kg|ug|ltd|inc|llc|sa|srl|spa|co)\b"


# HubSpot default deal property labels (knowledge.hubspot.com, "HubSpot's default deal properties")
ALIASES = {
    "deal_id": ["deal_id", "record id", "deal id"],
    "company": ["company", "associated company", "company name", "deal name"],
    "domain": ["domain", "company domain name", "website url"],
    "owner": ["owner", "deal owner"],
    "stage": ["stage", "deal stage"],
    "amount_eur": ["amount_eur", "amount"],
    "last_activity": ["last_activity", "last activity date"],
    "next_step": ["next_step", "next step"],
    "next_step_date": ["next_step_date", "next activity date"],
}


def standardise(row):
    """Map any supported header to the short names; missing columns become empty strings."""
    low = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    return {key: next((low[a] for a in names if a in low), "") for key, names in ALIASES.items()}


def norm_name(name):
    n = re.sub(LEGAL_FORMS, " ", name.lower())
    return re.sub(r"[^a-z0-9]+", "", n)


def norm_domain(domain):
    d = domain.lower().strip()
    d = re.sub(r"^https?://", "", d)
    return re.sub(r"^www\.", "", d).split("/")[0]


def parse_date(value):
    """Accepts 2026-11-28, 2026-11-28 10:15 and 28.11.2026."""
    value = (value or "").strip()
    for fmt, part in (("%Y-%m-%d", value[:10]), ("%d.%m.%Y", value[:10])):
        try:
            return dt.datetime.strptime(part, fmt).date()
        except ValueError:
            pass
    return None


def check(rows, today, stale_days):
    issues = []
    add = lambda r, kind, detail: issues.append(
        {"deal_id": r["deal_id"], "company": r["company"], "issue": kind, "detail": detail})

    # 1. duplicates, grouped by normalised domain and by normalised name
    groups = defaultdict(list)
    for r in rows:
        if r.get("domain"):
            groups["domain:" + norm_domain(r["domain"])].append(r)
        groups["name:" + norm_name(r["company"])].append(r)
    seen = set()
    for key, members in groups.items():
        ids = tuple(sorted(m["deal_id"] for m in members))
        if len(members) > 1 and ids not in seen:
            seen.add(ids)
            for m in members:
                add(m, "duplicate", f"same {key.split(':')[0]} as {', '.join(i for i in ids if i != m['deal_id'])}")

    # 2-4. checks on open deals only
    for r in rows:
        if r["stage"].strip().lower() in CLOSED:
            continue
        nxt = parse_date(r.get("next_step_date"))
        if not r.get("next_step", "").strip():
            add(r, "no next step", "open deal without a next step")
        elif nxt is None:
            add(r, "no next step date", f"next step '{r['next_step']}' has no date")
        elif nxt < today:
            add(r, "overdue next step", f"'{r['next_step']}' was due {nxt} ({(today - nxt).days} days ago)")
        last = parse_date(r.get("last_activity"))
        if last and (today - last).days > stale_days:
            add(r, "stale", f"no activity for {(today - last).days} days (stage: {r['stage']})")
        if not r.get("owner", "").strip():
            add(r, "no owner", "nobody owns this deal")
        if not r.get("amount_eur", "").strip():
            add(r, "no amount", "amount missing, pipeline value is understated")
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deals")
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--stale-days", type=int, default=21)
    ap.add_argument("--out", default="crm_issues.csv")
    a = ap.parse_args()

    with open(a.deals, newline="", encoding="utf-8") as f:
        rows = [standardise(r) for r in csv.DictReader(f)]
    issues = check(rows, dt.date.fromisoformat(a.today), a.stale_days)

    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["deal_id", "company", "issue", "detail"])
        w.writeheader()
        w.writerows(issues)

    affected = {i["deal_id"] for i in issues}
    print(f"{len(rows)} deals checked, {len(affected)} with at least one issue, {len(issues)} issues -> {a.out}")
    for i in issues:
        print(f"  {i['deal_id']:6} {i['company'][:26]:26} {i['issue']:18} {i['detail']}")


if __name__ == "__main__":
    main()
