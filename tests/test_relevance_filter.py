import unittest
from unittest.mock import patch

from fundacjaautomatyzacja.main import KEYWORDS_PATH
from fundacjaautomatyzacja.services.gov_service import GovService
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter


class RelevanceFilterTests(unittest.TestCase):
    def setUp(self):
        self.relevance_filter = RelevanceFilter(KEYWORDS_PATH)

    def test_high_priority_title_matches_polish_inflections_without_eli_tags(self):
        res = self.relevance_filter.score_item(
            title="Rozporządzenie Ministra Zdrowia w sprawie programu pilotażowego w centrach zdrowia psychicznego",
            keywords=[],
        )
        self.assertGreaterEqual(res["score"], 5)
        self.assertIn("zdrowia psychicznego", res["matched"])

    def test_schizophrenia_and_antipsychotics_score_highest(self):
        res = self.relevance_filter.score_item(
            title="Program lekowy: leczenie schizofrenii lekami przeciwpsychotycznymi",
            keywords=["ochrona zdrowia psychicznego"],
        )
        self.assertGreaterEqual(res["score"], 15)

    def test_reimbursement_list_passes_via_multiple_medium_matches(self):
        res = self.relevance_filter.score_item(
            title="Obwieszczenie Ministra Zdrowia w sprawie wykazu refundowanych leków, środków spożywczych specjalnego przeznaczenia żywieniowego oraz wyrobów medycznych",
            keywords=["leki i artykuły sanitarne"],
        )
        self.assertGreaterEqual(res["score"], 4)

    def test_single_medium_match_is_filtered_out(self):
        res = self.relevance_filter.score_item(
            title="Rozporządzenie Ministra Zdrowia w sprawie wzoru pieczątki",
            keywords=[],
        )
        self.assertLess(res["score"], 4)

    def test_exclude_rules_reject_false_positives(self):
        res = self.relevance_filter.score_item(
            title="Rozporządzenie Ministra Zdrowia w sprawie badań lekarskich kierowców i osób ubiegających się o uprawnienia do kierowania pojazdami",
            keywords=["Min. Zdrowia"],
        )
        self.assertLess(res["score"], 0)
        self.assertIn("kierowc", res["excluded"])

    def test_no_accidental_substring_false_positives(self):
        res = self.relevance_filter.score_item(
            title="Wyrok Naczelnego Sądu Administracyjnego w sprawie ochrony zdrowia psychicznego i sprzętu elektrycznego",
            keywords=[],
        )
        self.assertEqual(res["excluded"], [])
        self.assertGreaterEqual(res["score"], 5)

    def test_unrelated_acts_score_zero_or_negative(self):
        for title, kws in [
            ("Ustawa o zmianie ustawy o Karcie Nauczyciela", ["szkolnictwo"]),
            ("Rozporządzenie w sprawie dotacji dla rolnictwa", ["dotacje"]),
            ("Ustawa o informatyzacji działalności podmiotów realizujących zadania publiczne", ["cyfryzacja"]),
        ]:
            res = self.relevance_filter.score_item(title=title, keywords=kws)
            self.assertLess(res["score"], 4, f"Expected rejection for {title}: {res}")

    def test_eli_paginates_and_sorts_by_relevance(self):
        page1 = {
            "totalCount": 3,
            "items": [
                {
                    "publisher": "DU",
                    "year": 2026,
                    "pos": 10,
                    "announcementDate": "2026-12-14",
                    "title": "Obwieszczenie Ministra Zdrowia w sprawie refundowanych leków",
                    "keywords": [],
                },
                {
                    "publisher": "DU",
                    "year": 2026,
                    "pos": 11,
                    "announcementDate": "2026-12-13",
                    "title": "Rozporządzenie w sprawie dotacji na drogi",
                    "keywords": ["dotacje"],
                },
            ],
        }
        page2 = {
            "totalCount": 3,
            "items": [
                {
                    "publisher": "DU",
                    "year": 2026,
                    "pos": 12,
                    "announcementDate": "2026-12-12",
                    "title": "Rozporządzenie w sprawie opieki psychiatrycznej i leczenia schizofrenii",
                    "keywords": ["ochrona zdrowia psychicznego"],
                },
            ],
        }

        with patch.object(GovService, "_get_json", side_effect=[page1, page2]) as mock_get:
            acts = GovService().get_eli_latest_acts(days=7)["items"]
        results = RelevanceFilter(KEYWORDS_PATH).filter_items(acts, min_score=4)

        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual([r["pos"] for r in results], [12, 10])
        self.assertGreater(results[0]["relevance_score"], results[1]["relevance_score"])
        self.assertIn("matched_keywords", results[0])


if __name__ == "__main__":
    unittest.main()
