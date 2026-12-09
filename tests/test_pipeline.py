"""Offline tests: python -m unittest discover tests"""
import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crm_check, ba_scan, enrich_wikidata, build_accounts

TODAY = dt.date(2026, 12, 6)


def deal(**kw):
    base = {"deal_id": "1", "company": "A GmbH", "domain": "", "owner": "Anna", "stage": "Discovery",
            "amount_eur": "1000", "last_activity": "2026-12-01", "next_step": "Call", "next_step_date": "2026-12-10"}
    base.update(kw)
    return base


class CrmCheck(unittest.TestCase):
    def kinds(self, rows):
        return sorted(i["issue"] for i in crm_check.check(rows, TODAY, 21))

    def test_clean_deal_has_no_issues(self):
        self.assertEqual(self.kinds([deal()]), [])

    def test_duplicate_by_name_ignores_legal_form(self):
        rows = [deal(deal_id="1", company="Alpenwerk SE"), deal(deal_id="2", company="Alpenwerk")]
        self.assertEqual(self.kinds(rows), ["duplicate", "duplicate"])

    def test_duplicate_by_domain_ignores_www(self):
        rows = [deal(deal_id="1", company="X", domain="x.de"), deal(deal_id="2", company="Y", domain="https://www.x.de/")]
        self.assertEqual(self.kinds(rows), ["duplicate", "duplicate"])

    def test_overdue_stale_and_missing_fields(self):
        rows = [deal(next_step_date="2026-11-20", last_activity="2026-10-01", owner="", amount_eur="")]
        self.assertEqual(self.kinds(rows), ["no amount", "no owner", "overdue next step", "stale"])

    def test_closed_deals_are_not_flagged_for_pipeline_hygiene(self):
        self.assertEqual(self.kinds([deal(stage="Closed lost", next_step="", owner="")]), [])

    def test_hubspot_headers_and_datetime(self):
        row = crm_check.standardise({"Record ID": "9", "Deal Name": "X - Pilot", "Associated Company": "X GmbH",
                                     "Deal owner": "Ben", "Deal Stage": "Discovery", "Amount": "5",
                                     "Last Activity Date": "2026-12-01 10:15", "Next step": "Demo",
                                     "Next Activity Date": "2026-12-09"})
        self.assertEqual(row["company"], "X GmbH")
        self.assertEqual(crm_check.parse_date(row["last_activity"]), dt.date(2026, 12, 1))
        self.assertEqual(self.kinds([row]), [])


class BaFilters(unittest.TestCase):
    def test_agency_names(self):
        self.assertTrue(ba_scan.AGENCY.search("Hays AG"))
        self.assertFalse(ba_scan.AGENCY.search("Vaillant GmbH"))

    def test_security_title_filter(self):
        self.assertTrue(ba_scan.SECURITY.search("Informationssicherheitsbeauftragter (m/w/d)"))
        self.assertTrue(ba_scan.NOT_SECURITY.search("Fachkraft für Arbeitssicherheit"))

    def test_provider_titles(self):
        self.assertTrue(ba_scan.PROVIDER_TITLE.search("Berater Informationssicherheit"))
        self.assertTrue(ba_scan.PROVIDER_FIRM.search("Deloitte GmbH"))


class Wikidata(unittest.TestCase):
    def test_norm_keeps_group_word(self):
        # "Freitag Gruppe" must not shrink to "freitag", or it matches the newspaper "der Freitag"
        self.assertEqual(enrich_wikidata.norm("Freitag Gruppe"), "freitag gruppe")

    def test_lookup_names_never_single_loose_word(self):
        names = build_accounts.lookup_names({"entities": ["Commerz Real AG Commerz Real Düsseldorf"], "account": "Commerzbank"})
        self.assertEqual(names[:2], ["Commerz Real Düsseldorf", "Commerz Real"])
        self.assertTrue(all(len(n.split()) > 1 or n == "Commerzbank" for n in names))


class Routing(unittest.TestCase):
    def test_region_is_shown_in_its_german_spelling(self):
        self.assertEqual(build_accounts.pretty_region("Nordrhein_Westfalen"), "Nordrhein-Westfalen")
        self.assertEqual(build_accounts.pretty_region("Baden_Wuerttemberg"), "Baden-Württemberg")

    def test_region_spellings_from_the_api(self):
        south = "BDR DACH South (placeholder)"
        self.assertEqual(build_accounts.owner_for("Baden_Wuerttemberg"), south)
        self.assertEqual(build_accounts.owner_for("Baden-Württemberg"), south)
        self.assertEqual(build_accounts.owner_for("Bayern"), south)
        self.assertEqual(build_accounts.owner_for("Nordrhein_Westfalen"), build_accounts.DEFAULT_OWNER)


class Questions(unittest.TestCase):
    def test_isb_question_and_nis2(self):
        q = build_accounts.first_question({"signal_title": "Informationssicherheitsbeauftragter (m/w/d)",
                                           "topics_in_text": "ISO27001, NIS2"})
        self.assertIn("new ISB", q)
        self.assertIn("NIS2", q)


if __name__ == "__main__":
    unittest.main()
