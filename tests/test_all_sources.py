import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fundacjaautomatyzacja.main import KEYWORDS_PATH, build_digest_html, build_digest_text
from fundacjaautomatyzacja.services.gov_service import (
    DEFAULT_DIGEST_SOURCES,
    GOV_PL_SOURCES,
    PORTAL_SOURCES,
    RSS_SOURCES,
    GovService,
)
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter


def _filtered(items, min_score=4):
    return RelevanceFilter(KEYWORDS_PATH).filter_items(items, min_score=min_score)


class AllDataSourcesTests(unittest.TestCase):
    def setUp(self):
        self.service = GovService()
        self.today = datetime.datetime.now().strftime("%Y-%m-%d")
        self.today_compact = self.today.replace("-", "")
        self.old_date = (datetime.datetime.now() - datetime.timedelta(days=30)).strftime("%Y-%m-%d")

    def test_default_sources_cover_all_declared_registries(self):
        for registry in (GOV_PL_SOURCES, RSS_SOURCES, PORTAL_SOURCES):
            for name in registry:
                self.assertIn(name, DEFAULT_DIGEST_SOURCES)
        for api_name in (
            "pubmed",
            "clinical_trials",
            "europe_pmc",
            "openalex",
            "medrxiv",
            "openfda",
            "eu_funding",
        ):
            self.assertIn(api_name, DEFAULT_DIGEST_SOURCES)

    def test_generic_gov_pl_section_and_fallback(self):
        gov_html = """
        <html><body>
          <article class="article-area__article">
            <a href="/web/gif/komunikat-klozapina">Komunikat GIF w sprawie produktu leczniczego z klozapiną</a>
            <time>15.12.2026</time>
          </article>
        </body></html>
        """
        fallback_html = """
        <html><body>
          <main>
            <div class="news-item">
              <a href="/web/rodzina/konkurs-ngo-2027">Otwarty konkurs ofert dla organizacji pozarządowych na dotacje 2027</a>
              <span class="date">15.12.2026</span>
            </div>
          </main>
        </body></html>
        """
        with patch.object(GovService, "_get_text", return_value=gov_html):
            res = self.service.collect_news(days=7, sources=["gif"])
        self.assertEqual(res["errors"], {})
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["category"], "leki")
        self.assertEqual(len(_filtered(res["items"])), 1)

        with patch.object(GovService, "_get_text", return_value=fallback_html):
            res_konkursy = self.service.collect_news(days=7, sources=["rodzina_konkursy"])
        self.assertEqual(res_konkursy["errors"], {})
        self.assertEqual(len(res_konkursy["items"]), 1)
        self.assertEqual(res_konkursy["items"][0]["category"], "granty")
        self.assertEqual(len(_filtered(res_konkursy["items"])), 1)

    def test_generic_rss_feed_supports_rss2_atom_and_rdf_with_date_cutoff(self):
        pub_rfc = datetime.datetime.now(datetime.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
        old_rfc = (
            datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
        ).strftime("%a, %d %b %Y %H:%M:%S +0000")

        rss2_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>EMA recommends new long-acting injectable antipsychotic for schizophrenia</title>
            <link>https://www.ema.europa.eu/en/news/1</link>
            <pubDate>{pub_rfc}</pubDate>
            <description>&lt;p&gt;CHMP positive opinion.&lt;/p&gt;</description>
          </item>
          <item>
            <title>Old EMA item about schizophrenia</title>
            <link>https://www.ema.europa.eu/en/news/old</link>
            <pubDate>{old_rfc}</pubDate>
          </item>
        </channel></rss>
        """
        atom_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>First-episode psychosis clinical outcomes</title>
            <link rel="alternate" href="https://example.org/atom/1"/>
            <updated>{self.today}T09:00:00Z</updated>
            <summary>Study on negative symptoms in schizophrenia.</summary>
          </entry>
        </feed>
        """
        rdf_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                 xmlns="http://purl.org/rss/1.0/"
                 xmlns:dc="http://purl.org/dc/elements/1.1/">
          <item>
            <title>Clozapine efficacy in treatment-resistant schizophrenia</title>
            <link>https://www.thelancet.com/journals/lanpsy/article/1</link>
            <dc:date>{self.today}</dc:date>
            <description>Systematic review.</description>
          </item>
        </rdf:RDF>
        """

        with patch.object(GovService, "_get_text", return_value=rss2_xml):
            ema_items = self.service.get_rss_feed(
                RSS_SOURCES["ema"]["url"], source="ema", days=7, category="leki"
            )
        self.assertEqual(len(ema_items), 1)
        self.assertEqual(ema_items[0]["category"], "leki")
        self.assertEqual(len(_filtered(ema_items)), 1)

        with patch.object(GovService, "_get_text", return_value=atom_xml):
            atom_items = self.service.get_rss_feed(
                "https://example.org/atom.xml", source="atom_test", days=7, category="badania"
            )
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["url"], "https://example.org/atom/1")
        self.assertEqual(atom_items[0]["date"], self.today)

        with patch.object(GovService, "_get_text", return_value=rdf_xml):
            rdf_items = self.service.get_rss_feed(
                RSS_SOURCES["lancet_psychiatry"]["url"],
                source="lancet_psychiatry",
                days=7,
                category="badania",
            )
        self.assertEqual(len(rdf_items), 1)
        self.assertEqual(rdf_items[0]["date"], self.today)
        self.assertEqual(len(_filtered(rdf_items)), 1)

    def test_generic_portal_sources_aotmit_pfron_niw(self):
        portal_html = """
        <html><body>
          <main>
            <article>
              <a href="/konkurs-pfron-2027">Nabór wniosków PFRON dla organizacji pozarządowych 2027</a>
              <time datetime="2026-12-15">15.12.2026</time>
            </article>
          </main>
        </body></html>
        """
        with patch.object(GovService, "_get_text", return_value=portal_html):
            res = self.service.collect_news(days=7, sources=["pfron", "niw", "aotmit"])

        self.assertEqual(res["errors"], {})
        self.assertEqual(len(res["items"]), 3)
        categories = {item["source"]: item["category"] for item in res["items"]}
        self.assertEqual(categories, {"pfron": "granty", "niw": "granty", "aotmit": "leki"})
        self.assertEqual(len(_filtered(res["items"])), 3)

    def test_pubmed_api(self):
        esearch_resp = {"esearchresult": {"idlist": ["39000001"]}}
        esummary_resp = {
            "result": {
                "39000001": {
                    "title": "Cariprazine for negative symptoms in schizophrenia",
                    "fulljournalname": "Schizophrenia Bulletin",
                    "sortpubdate": f"{self.today.replace('-', '/')} 00:00",
                }
            }
        }
        with patch.object(GovService, "_get_json", side_effect=[esearch_resp, esummary_resp]):
            items = self.service.get_pubmed_articles(days=7)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "pubmed")
        self.assertEqual(items[0]["category"], "badania")
        self.assertEqual(items[0]["date"], self.today)
        self.assertEqual(items[0]["url"], "https://pubmed.ncbi.nlm.nih.gov/39000001/")
        self.assertEqual(len(_filtered(items)), 1)

    def test_clinical_trials_api_v2(self):
        payload = {
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT06000001",
                            "briefTitle": "Phase 3 Study of Novel Antipsychotic in Schizophrenia",
                        },
                        "statusModule": {
                            "overallStatus": "RECRUITING",
                            "lastUpdatePostDateStruct": {"date": self.today},
                        },
                        "designModule": {"phases": ["PHASE3"]},
                        "conditionsModule": {"conditions": ["Schizophrenia"]},
                        "descriptionModule": {"briefSummary": "Randomized trial."},
                    }
                },
                {
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT01000000",
                            "briefTitle": "Old study",
                        },
                        "statusModule": {
                            "overallStatus": "RECRUITING",
                            "lastUpdatePostDateStruct": {"date": self.old_date},
                        },
                    }
                },
            ]
        }
        with patch.object(GovService, "_get_json", return_value=payload):
            items = self.service.get_clinical_trials(days=7)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "NCT06000001")
        self.assertEqual(items[0]["url"], "https://clinicaltrials.gov/study/NCT06000001")
        self.assertEqual(len(_filtered(items)), 1)

    def test_europe_pmc_openalex_medrxiv_openfda_eu_funding_and_krs(self):
        epmc_payload = {
            "resultList": {
                "result": [
                    {
                        "source": "PPR",
                        "id": "PPR999",
                        "title": "Preprint on first-episode psychosis biomarkers",
                        "firstPublicationDate": self.today,
                    }
                ]
            }
        }
        openalex_payload = {
            "results": [
                {
                    "id": "https://openalex.org/W1",
                    "display_name": "Community mental health reform outcomes",
                    "doi": "https://doi.org/10.1000/test",
                    "publication_date": self.today,
                    "primary_location": {"source": {"display_name": "World Psychiatry"}},
                }
            ]
        }
        medrxiv_payload = {
            "collection": [
                {
                    "doi": "10.1101/2026.12.15.001",
                    "title": "Treatment-resistant schizophrenia genetic markers",
                    "category": "Psychiatry and Clinical Psychology",
                    "abstract": "Clozapine response cohort.",
                    "date": self.today,
                },
                {
                    "doi": "10.1101/2026.12.15.002",
                    "title": "Unrelated cardiology echocardiogram study",
                    "category": "Cardiology",
                    "abstract": "Heart valves.",
                    "date": self.today,
                },
            ]
        }
        openfda_payload = {
            "results": [
                {
                    "recall_number": "D-0100-2026",
                    "event_id": "99999",
                    "report_date": self.today_compact,
                    "product_description": "Olanzapine Tablets 10 mg",
                    "classification": "Class II",
                    "reason_for_recall": "Subpotent antipsychotic lot",
                    "recalling_firm": "Pharma Inc.",
                }
            ]
        }
        eu_funding_payload = {
            "results": [
                {
                    "reference": "EU4H-2027-PJ-01",
                    "metadata": {
                        "identifier": ["EU4H-2027-PJ-01"],
                        "title": ["EU4Health Call for Proposals on Mental Health"],
                        "startDate": [f"{self.today}T00:00:00Z"],
                    },
                    "content": "Funding for NGOs supporting mental health reform.",
                }
            ]
        }

        with patch.object(GovService, "_get_json", return_value=epmc_payload):
            epmc = self.service.get_europe_pmc_articles(days=7)
        self.assertEqual(len(epmc), 1)
        self.assertIn("[PREPRINT - niezrecenzowane]", epmc[0]["summary"])

        with patch.object(GovService, "_get_json", return_value=openalex_payload):
            oa = self.service.get_openalex_works(days=7)
        self.assertEqual(len(oa), 1)
        self.assertEqual(oa[0]["url"], "https://doi.org/10.1000/test")

        with patch.object(GovService, "_get_json", return_value=medrxiv_payload):
            mr = self.service.get_medrxiv_preprints(days=7)
        self.assertEqual(len(mr), 2)
        self.assertIn("[PREPRINT - niezrecenzowane]", mr[0]["summary"])
        self.assertEqual(len(_filtered(mr)), 1)

        with patch.object(GovService, "_get_json", return_value=openfda_payload):
            fda = self.service.get_openfda_drug_events(days=7)
        self.assertEqual(len(fda), 1)
        self.assertEqual(fda[0]["date"], self.today)
        self.assertEqual(len(_filtered(fda)), 1)

        with patch.object(GovService, "_post_json", return_value=eu_funding_payload):
            eu = self.service.get_eu_funding_calls()
        self.assertEqual(len(eu), 1)
        self.assertEqual(eu[0]["category"], "granty")
        self.assertEqual(eu[0]["date"], self.today)
        self.assertIn("EU4H-2027-PJ-01", eu[0]["url"])
        self.assertEqual(len(_filtered(eu)), 1)

        with patch.object(GovService, "_get_json", return_value={"odpis": {"naglowekA": {}}}) as mock_krs:
            self.service.get_krs_entity("12345", registry="S")
        mock_krs.assert_called_once_with(
            f"{self.service.KRS_API_URL}/0000012345",
            params={"rejestr": "S", "format": "json"},
        )

    def test_collect_news_category_expansion_error_isolation_and_custom_sources(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom_path = Path(tmpdir) / "custom_sources.json"
            custom_path.write_text(
                json.dumps(
                    [
                        {
                            "name": "bip_mazowsze",
                            "url": "https://bip.mazovia.pl/konkursy",
                            "type": "portal",
                            "category": "granty",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            self.service.CUSTOM_SOURCES_PATH = custom_path

            html_ok = """
            <html><body><main>
              <article><a href="/konkurs-1">Konkurs ofert NGO na zdrowie psychiczne</a></article>
            </main></body></html>
            """

            def fake_get_text(url, params=None):
                if "mazovia" in url:
                    return html_ok
                raise RuntimeError("network error")

            with patch.object(GovService, "_get_text", side_effect=fake_get_text):
                res = self.service.collect_news(days=7, sources=["bip_mazowsze", "niw"])

        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["source"], "bip_mazowsze")
        self.assertIn("niw", res["errors"])

        org_html = """
        <html><body><main>
          <article><a href="/news/mental-health-strategy">European mental health reform update</a></article>
        </main></body></html>
        """
        with patch.object(GovService, "_get_text", return_value=org_html):
            cat_res = self.service.collect_news(days=7, sources=["organizacje"])
        self.assertEqual(cat_res["errors"], {})
        self.assertEqual({item["source"] for item in cat_res["items"]}, {"mhe", "eufami"})

    def test_digest_groups_items_by_category(self):
        items = [
            {
                "source": "eli",
                "category": "prawo",
                "title": "Ustawa o ochronie zdrowia psychicznego",
                "url": "https://eli.gov.pl/eli/DU/2026/1/ogl",
                "date": self.today,
            },
            {
                "source": "pubmed",
                "category": "badania",
                "title": "Schizophrenia clinical review",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1/",
                "date": self.today,
            },
            {
                "source": "niw",
                "category": "granty",
                "title": "NoweFIO 2027 nabór wniosków",
                "url": "https://niw.gov.pl/nowefio",
                "date": self.today,
            },
        ]
        text = build_digest_text(items)
        html_doc = build_digest_html(items)

        for label in (
            "Prawo i legislacja",
            "Badania naukowe i leczenie",
            "Granty, dotacje i konkursy NGO",
        ):
            self.assertIn(label, text)
            self.assertIn(label, html_doc)

    def test_precision_filters_out_generic_grant_noise_pfron_tech_and_journal_boilerplate(self):
        noisy_items = [
            {
                "source": "fundusze_ngo",
                "title": "Konkurs ofert: Opolska turystyka — nabór dotacji i dofinansowania",
                "url": "https://fundusze.ngo.pl/1",
                "summary": "Dotacje, granty, nabór wniosków",
            },
            {
                "source": "fundusze_ngo",
                "title": "Nabór wniosków do programu rzeźby i administracji stadionem",
                "url": "https://fundusze.ngo.pl/2",
                "summary": "Konkurs ofert dotacje",
            },
            {
                "source": "pfron",
                "title": "Infolinie PFRON numer wewnętrzny 3 i 4",
                "url": "https://www.pfron.org.pl/infolinia",
                "summary": "",
            },
            {
                "source": "frontiers_psychiatry",
                "title": "Associations of toothache and jaw pain with sleep quality",
                "url": "https://www.frontiersin.org/1",
                "summary": "Published in Frontiers in Psychiatry psychology section",
                "score_title_only": True,
            },
            {
                "source": "fundusze_ngo",
                "title": "Konkurs PFRON: Kultura wrażliwa — trwa nabór dla NGO",
                "url": "https://fundusze.ngo.pl/3",
                "summary": "Dofinansowanie dla organizacji pozarządowych",
            },
        ]
        passed = _filtered(noisy_items, min_score=4)
        self.assertEqual([it["url"] for it in passed], ["https://fundusze.ngo.pl/3"])

    def test_portal_strips_sidebar_menu_old_dates_and_external_links(self):
        html_doc = f"""
        <html><body>
          <aside class="sidebar">
            <ul><li><a href="/sekcja">» Sekcja Psychiatrii Biologicznej</a></li></ul>
          </aside>
          <main>
            <article>
              <a href="/aktualnosc-nowa">Program wsparcia zdrowia psychicznego {self.today}</a>
            </article>
            <article>
              <a href="/aktualnosc-stara">Stary komunikat o psychiatrii Data publikacji: {self.old_date}</a>
            </article>
            <article>
              <a href="https://zewnetrzna.gov.pl/partner">Zewnętrzny link partnera zdrowia psychicznego</a>
            </article>
          </main>
        </body></html>
        """
        with patch.object(GovService, "_get_text", return_value=html_doc):
            items = self.service.get_portal_entries(
                "bon",
                "https://niepelnosprawni.gov.pl",
                days=7,
                same_domain=True,
            )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://niepelnosprawni.gov.pl/aktualnosc-nowa")
        self.assertEqual(items[0]["date"], self.today)

    def test_eu_funding_skips_closed_expired_and_duplicate_calls(self):
        future_date = (datetime.datetime.now() + datetime.timedelta(days=60)).strftime("%Y-%m-%d")
        payload = {
            "results": [
                {
                    "reference": "EU4H-OPEN-1",
                    "metadata": {
                        "identifier": ["EU4H-OPEN-1"],
                        "status": ["31094502"],
                        "title": ["EU4Health Mental Health Call"],
                        "startDate": [f"{self.today}T00:00:00Z"],
                        "deadlineDate": [f"{future_date}T00:00:00Z"],
                    },
                },
                {
                    "reference": "EU4H-OPEN-1",
                    "metadata": {
                        "identifier": ["EU4H-OPEN-1"],
                        "status": ["31094502"],
                        "title": ["EU4Health Mental Health Call (duplicate)"],
                        "deadlineDate": [f"{future_date}T00:00:00Z"],
                    },
                },
                {
                    "reference": "H2020-OLD",
                    "metadata": {
                        "identifier": ["H2020-OLD"],
                        "status": ["Ended"],
                        "title": ["Old H2020 Mental Health Call"],
                        "deadlineDate": ["2024-01-01T00:00:00Z"],
                    },
                },
                {
                    "reference": "EU4H-EXPIRED",
                    "metadata": {
                        "identifier": ["EU4H-EXPIRED"],
                        "status": ["31094502"],
                        "title": ["Expired Mental Health Call"],
                        "deadlineDate": [f"{self.old_date}T00:00:00Z"],
                    },
                },
            ]
        }
        with patch.object(GovService, "_post_json", return_value=payload):
            calls = self.service.get_eu_funding_calls()

        self.assertEqual([c["id"] for c in calls], ["EU4H-OPEN-1"])


if __name__ == "__main__":
    unittest.main()
