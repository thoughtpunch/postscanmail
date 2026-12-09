import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from postscanmail import normalize


class NormalizeTests(unittest.TestCase):
    def test_state_and_dmm_normalization(self):
        self.assertIsNone(normalize.normalize_state(None))
        self.assertEqual(normalize.normalize_state("or."), "OR")
        self.assertEqual(normalize.normalize_state("Oregon"), "OR")
        self.assertIsNone(normalize.normalize_state("Atlantis"))

        self.assertIsNone(normalize.normalize_dmm("service_class", None))
        self.assertIsNone(normalize.normalize_dmm("service_class", "   "))
        self.assertEqual(normalize.normalize_dmm("service_class", "First-Class Mail"), "first_class_mail")
        self.assertEqual(normalize.normalize_dmm("endorsements", "Return Service Requested"), "return_service_requested")
        self.assertIsNone(normalize.normalize_dmm("service_class", "alien_teleporter"))

    def test_us_address_parsing_pmb_vs_po_box_and_single_line(self):
        self.assertIsNone(normalize.parse_us_address(""))
        self.assertIsNone(normalize.parse_us_address("No zip here"))
        self.assertIsNone(normalize.parse_us_address("101 Main St\nMiami, ZZ 33101"))

        pmb = normalize.parse_us_address("101 West Main Street NW Suite 201 PMB 300\nMiami, FL 33101-1234")
        assert pmb is not None
        self.assertEqual(pmb["jscontact"]["@type"], "Address")
        self.assertEqual(pmb["jscontact"]["countryCode"], "US")
        self.assertEqual(pmb["usps_pub28"]["primary_number"], "101")
        self.assertEqual(pmb["usps_pub28"]["predirectional"], "W")
        self.assertEqual(pmb["usps_pub28"]["street_name"], "MAIN")
        self.assertEqual(pmb["usps_pub28"]["street_suffix"], "ST")
        self.assertEqual(pmb["usps_pub28"]["postdirectional"], "NW")
        self.assertEqual(pmb["usps_pub28"]["secondary_unit_designator"], "STE")
        self.assertEqual(pmb["usps_pub28"]["secondary_unit_number"], "201")
        self.assertEqual(pmb["usps_pub28"]["pmb"], "300")
        self.assertNotIn("po_box", pmb["usps_pub28"])
        kinds = [c["kind"] for c in pmb["jscontact"]["components"]]
        self.assertNotIn("postOfficeBox", kinds)
        self.assertIn("apartment", kinds)

        po = normalize.parse_us_address("PO Box 458, Asheville, NC 28801")
        assert po is not None
        self.assertEqual(po["usps_pub28"]["po_box"], "458")
        self.assertNotIn("pmb", po["usps_pub28"])
        self.assertIn({"kind": "postOfficeBox", "value": "PO BOX 458"}, po["jscontact"]["components"])

        two_part = normalize.parse_us_address("123 Oak Ave, Portland OR 97201")
        assert two_part is not None
        self.assertEqual(two_part["usps_pub28"]["street_suffix"], "AVE")

    def test_date_normalization_strict_and_fallback(self):
        self.assertIsNone(normalize.normalize_date(None))
        self.assertIsNone(normalize.normalize_date("   "))
        self.assertIsNone(normalize.normalize_date("03/04/2026"))  # ambiguous numeric rejected
        self.assertEqual(normalize.normalize_date("2026-11-04 12:00:00"), "2026-11-04")
        self.assertIsNone(normalize.normalize_date("2026-02-30"))
        self.assertEqual(normalize.normalize_date("November 4, 2026"), "2026-11-04")
        self.assertIsNone(normalize.normalize_date("February 30, 2026"))
        self.assertEqual(normalize.normalize_date("4 Nov 2026"), "2026-11-04")
        self.assertIsNone(normalize.normalize_date("31 Feb 2026"))
        self.assertIsNone(normalize.normalize_date("yesterday"))  # unanchored relative rejected
        self.assertIsNone(normalize.normalize_date("yesterday", reference_date="not-a-date"))

        # With reference_date and optional dateparser (if installed) OR fallback when absent
        with mock.patch.dict(sys.modules, {"dateparser": None}):
            self.assertIsNone(normalize.normalize_date("yesterday", reference_date="2026-11-04"))

        fake_dp = mock.MagicMock()
        fake_dp.parse.return_value = __import__("datetime").datetime(2026, 11, 3)
        with mock.patch.dict(sys.modules, {"dateparser": fake_dp}):
            self.assertEqual(normalize.normalize_date("yesterday", reference_date="2026-11-04"), "2026-11-03")

    def test_amount_normalization(self):
        self.assertEqual(normalize.normalize_amount("$1,234.50"), {"amount": "1234.50", "currency": "USD"})
        self.assertEqual(normalize.normalize_amount("EUR 42.5"), {"amount": "42.50", "currency": "EUR"})
        self.assertEqual(
            normalize.normalize_amount({"label": "Total", "amount": "19.9", "currency": "usd"}),
            {"label": "Total", "amount": "19.90", "currency": "USD"},
        )
        self.assertIsNone(normalize.normalize_amount("no digits"))
        self.assertIsNone(normalize.normalize_amount({"amount": "bad", "currency": "USD"}))
        self.assertIsNone(normalize.normalize_amount({"amount": "10.00", "currency": "BAD1"}))

    def test_canonical_sender_resolution_rapidfuzz_stdlib_and_tie_abstention(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "senders.json"
            self.assertIsNone(normalize.resolve_canonical_sender("NW Natural", p)["sender_name"])
            p.write_text("[]")
            self.assertIsNone(normalize.resolve_canonical_sender("NW Natural", p)["sender_name"])

            p.write_text(
                json.dumps({
                    "ignored_bad": "not-a-dict",
                    "NW Natural": {"id": "nw-natural", "aliases": ["NW Natural Gas"]},
                    "Acme Bank": {"id": "acme-bank", "aliases": ["Acme Bank NA"]},
                })
            )
            # Exact match
            res = normalize.resolve_canonical_sender("NW Natural Gas", p)
            self.assertEqual(res["sender_id"], "nw-natural")
            self.assertEqual(res["sender_name"], "NW Natural")
            self.assertEqual(res["match_score"], 1.0)

            # Fuzzy match with stdlib fallback
            with mock.patch.dict(sys.modules, {"rapidfuzz": None}):
                res_std = normalize.resolve_canonical_sender("NW Natural Ga", p, threshold=0.85)
                self.assertEqual(res_std["sender_id"], "nw-natural")

            # Below threshold
            self.assertIsNone(normalize.resolve_canonical_sender("Completely Different Corp", p)["sender_name"])

            # Tie abstention
            p.write_text(
                json.dumps({
                    "Alpha Corp": {"id": "a", "aliases": ["Shared Alias"]},
                    "Beta Corp": {"id": "b", "aliases": ["Shared Alias"]},
                })
            )
            self.assertIsNone(normalize.resolve_canonical_sender("Shared Alias", p)["sender_name"])

    def test_normalize_extraction_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "senders.json").write_text(json.dumps({"NW Natural": {"id": "nw-nat", "aliases": ["NW Natural Gas"]}}))
            payload = {
                "observed": {"sender_raw": "NW Natural Gas"},
                "normalized": {
                    "parties": {
                        "sender": {"organization": "NW Natural Gas", "address": "250 SW Taylor St, Portland, OR 97204"},
                        "recipient": {
                            "name": "Alex",
                            "address": {"jscontact": {"@type": "Address", "countryCode": "US", "full": "101 Main St PMB 9, Miami, FL 33101"}},
                        },
                    },
                    "postal": {
                        "service_class": "First-Class Mail",
                        "extra_services": ["Certified", "certified_mail"],
                        "endorsements": ["Return Service Requested"],
                        "postmark_date": "November 4, 2026",
                    },
                },
                "document": {
                    "printed_date": "November 2, 2026",
                    "due_dates": ["December 1, 2026", "03/04/2026"],
                    "amounts": ["$89.10"],
                },
            }
            out = normalize.normalize_extraction(payload, data_dir=root, reference_date="2026-11-05")
            self.assertEqual(out["normalized"]["postal"]["service_class"], "first_class_mail")
            self.assertEqual(out["normalized"]["postal"]["extra_services"], ["certified_mail"])
            self.assertEqual(out["normalized"]["postal"]["postmark_date"], "2026-11-04")
            self.assertEqual(out["normalized"]["parties"]["sender"]["address"]["usps_pub28"]["state"], "OR")
            self.assertEqual(out["normalized"]["parties"]["recipient"]["address"]["usps_pub28"]["pmb"], "9")
            self.assertEqual(out["document"]["printed_date"], "2026-11-02")
            self.assertEqual(out["document"]["due_dates"], ["2026-12-01"])
            self.assertEqual(out["document"]["amounts"], [{"amount": "89.10", "currency": "USD"}])
            self.assertEqual(out["resolved"]["sender_id"], "nw-nat")
            self.assertIn("resolved.sender_name", out["field_provenance"])

            # Non-US raw address string falls back cleanly
            intl = normalize.normalize_extraction({"normalized": {"parties": {"sender": {"address": "San Jose, Costa Rica"}}, "postal": {}}})
            self.assertEqual(intl["normalized"]["parties"]["sender"]["address"]["jscontact"]["full"], "San Jose, Costa Rica")
            # None party handled cleanly
            none_party = normalize.normalize_extraction({"normalized": {"parties": {"sender": None}, "postal": {}}})
            self.assertIsNone(none_party["normalized"]["parties"]["sender"])


if __name__ == "__main__":
    unittest.main()
