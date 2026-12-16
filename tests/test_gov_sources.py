import datetime
import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

main = importlib.import_module("fundacjaautomatyzacja.main")
from fundacjaautomatyzacja.main import KEYWORDS_PATH, collect_digest
from fundacjaautomatyzacja.services.gov_service import GovService
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter
from fundacjaautomatyzacja.services.state_store import SeenStateStore


def _filtered(items, min_score=4):
    return RelevanceFilter(KEYWORDS_PATH).filter_items(items, min_score=min_score)


class GovSourcesTests(unittest.TestCase):
    def setUp(self):
        self.service = GovService()
        self.today = datetime.datetime.now().strftime("%Y-%m-%d")

    def test_sejm_prints_and_processes_no_limit_and_eli_links(self):
        prints_payload = [
            {
                "number": "101",
                "title": "Rządowy projekt ustawy o ochronie zdrowia psychicznego",
                "deliveryDate": f"{self.today}T10:00:00",
                "documentType": "projekt ustawy",
            },
            {
                "number": "102",
                "title": "Projekt ustawy o podatku rolnym",
                "deliveryDate": f"{self.today}T09:00:00",
                "documentType": "projekt ustawy",
            },
        ]
        processes_payload = [
            {
                "number": "101",
                "title": "Ustawa o zmianie ustawy o ochronie zdrowia psychicznego",
                "changeDate": f"{self.today}T12:00:00",
                "ELI": "DU/2026/555",
            }
        ]

        with patch.object(GovService, "_get_json", return_value=prints_payload):
            prints = _filtered(self.service.get_sejm_prints(days=7))
        self.assertEqual(len(prints), 1)
        self.assertEqual(prints[0]["number"], "101")
        self.assertIn("druk.xsp?nr=101", prints[0]["url"])

        with patch.object(GovService, "_get_json", return_value=processes_payload):
            processes = _filtered(self.service.get_sejm_processes(days=7))
        self.assertEqual(len(processes), 1)
        self.assertIn("dziennik_ustaw", processes[0]["links"])

    def test_rcl_projects_extracts_rows_and_skips_nav(self):
        rcl_html = """
        <html><body>
          <header><nav><a href="/menu">Strona główna i nawigacja</a></nav></header>
          <main>
            <table>
              <tr>
                <td><a href="/projekt/12345">Projekt rozporządzenia w sprawie pilotażu w centrach zdrowia psychicznego</a></td>
                <td>Minister Zdrowia</td>
                <td>14.12.2026</td>
              </tr>
              <tr>
                <td><a href="/projekt/99999">Projekt ustawy o opłacie skarbowej</a></td>
                <td>Minister Finansów</td>
                <td>14.12.2026</td>
              </tr>
            </table>
          </main>
        </body></html>
        """
        with patch.object(GovService, "_get_text", return_value=rcl_html):
            res = _filtered(self.service.get_rcl_projects())

        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["url"], "https://legislacja.rcl.gov.pl/projekt/12345")
        self.assertEqual(res[0]["date"], "2026-12-14")

    def test_gov_pl_rpp_and_zdrowie_shared_extractor(self):
        gov_html = """
        <html><body>
          <article class="article-area__article">
            <a href="/web/rpp/prawa-pacjenta-psychiatrycznego">Prawa pacjenta w szpitalu psychiatrycznym</a>
            <time>14.12.2026</time>
          </article>
          <article class="article-area__article">
            <a href="/web/rpp/komunikat-ogolny">Nowe godziny pracy infolinii</a>
            <time>13.12.2026</time>
          </article>
        </body></html>
        """
        with patch.object(GovService, "_get_text", return_value=gov_html):
            rpp_all = _filtered(self.service.get_rpp_news(), min_score=0)
            zdrowie_filtered = _filtered(self.service.get_zdrowie_news(), min_score=4)

        self.assertEqual(len(rpp_all), 2)
        self.assertEqual(rpp_all[0]["source"], "rpp")
        self.assertEqual(len(zdrowie_filtered), 1)
        self.assertIn("psychiatr", zdrowie_filtered[0]["matched_keywords"])

    def test_rpo_bon_senat_eurlex_and_dane_gov(self):
        rpo_html = """
        <html><body>
          <nav><a href="/bip">BIP i menu</a></nav>
          <main>
            <article>
              <a href="/pl/content/ochrona-zdrowia-psychicznego">Wystąpienie RPO w sprawie ochrony zdrowia psychicznego</a>
              <time datetime="2026-12-14">14.12.2026</time>
            </article>
          </main>
        </body></html>
        """
        bon_html = """
        <html><body>
          <main>
            <div class="news-item">
              <a href="/aktualnosc/asystencja">Nowy program asystencji osobistej dla osób z niepełnosprawnościami</a>
              <span class="date">12.12.2026</span>
            </div>
          </main>
        </body></html>
        """
        senat_html = """
        <html><body>
          <main>
            <tr>
              <td><a href="/prace/druki/druk-123">Druk nr 123 - Ustawa o świadczeniu wspierającym dla osób niepełnosprawnych</a></td>
              <td>11.12.2026</td>
            </tr>
          </main>
        </body></html>
        """
        pub_rfc = datetime.datetime.now(datetime.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
        eurlex_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Regulation on mental health and schizophrenia care</title>
            <link>https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:1</link>
            <pubDate>{pub_rfc}</pubDate>
            <description>&lt;p&gt;Support for psychiatric patients.&lt;/p&gt;</description>
          </item>
          <item>
            <title>Regulation on maritime fisheries quotas</title>
            <link>https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:2</link>
            <pubDate>{pub_rfc}</pubDate>
          </item>
        </channel></rss>
        """
        dane_gov_json = {
            "data": [
                {
                    "id": "42",
                    "attributes": {
                        "title": "Rejestr szpitali psychiatrycznych i poradni zdrowia psychicznego",
                        "slug": "rejestr-szpitali-psychiatrycznych",
                        "modified": f"{self.today}T08:00:00Z",
                        "notes": "Dane o placówkach opieki psychiatrycznej",
                    },
                }
            ]
        }

        with patch.object(GovService, "_get_text", return_value=rpo_html):
            self.assertEqual(len(_filtered(self.service.get_rpo_news())), 1)

        with patch.object(GovService, "_get_text", return_value=bon_html):
            self.assertEqual(len(_filtered(self.service.get_bon_news())), 1)

        with patch.object(GovService, "_get_text", return_value=senat_html):
            self.assertEqual(len(_filtered(self.service.get_senat_prints())), 1)

        with patch.object(GovService, "_get_text", return_value=eurlex_xml):
            eu = _filtered(self.service.get_eurlex_rss(days=7))
            self.assertEqual(len(eu), 1)
            self.assertIn("schizophrenia", eu[0]["matched_keywords"])

        with patch.object(GovService, "_get_json", return_value=dane_gov_json):
            ds = _filtered(self.service.get_dane_gov_datasets(query="psychiatria"))
            self.assertEqual(len(ds), 1)
            self.assertIn("42,rejestr-szpitali-psychiatrycznych", ds[0]["url"])

    def test_digest_deduplicates_isolates_errors_and_tracks_only_new(self):
        fake_collected = {
            "items": [
                {
                    "source": "rcl",
                    "title": "Projekt ustawy o ochronie zdrowia psychicznego",
                    "url": "https://legislacja.rcl.gov.pl/projekt/1",
                    "date": self.today,
                },
                {
                    "source": "sejm_prints",
                    "title": "Projekt ustawy o ochronie zdrowia psychicznego",
                    "url": "https://www.sejm.gov.pl/sejm10.nsf/druk.xsp?nr=1",
                    "date": self.today,
                },
            ],
            "errors": {"senat": "timeout"},
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_state = Path(tmpdir) / "seen_state.json"
            with (
                patch.object(GovService, "collect_news", return_value=fake_collected),
                patch.object(main, "SEEN_STATE_PATH", temp_state),
            ):
                first = collect_digest(days=7, only_new=True)
                second = collect_digest(days=7, only_new=True)

        self.assertEqual(first["count"], 1)
        self.assertEqual(first["errors"], {"senat": "timeout"})
        self.assertEqual(second["count"], 0)

    def test_seen_state_store_filters_unseen(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = SeenStateStore(Path(tmpdir) / "state.json")
            items = [{"source": "rpp", "url": "https://example.com/1", "title": "A"}]
            self.assertEqual(len(store.filter_unseen(items)), 1)
            self.assertEqual(len(store.filter_unseen(items)), 0)


if __name__ == "__main__":
    unittest.main()
