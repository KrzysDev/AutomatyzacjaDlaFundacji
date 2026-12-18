# Używane do śledzenia aktualności, zmian prawnych, badań i grantów (sekcje A-F z data_to_scrap.txt)

from concurrent.futures import ThreadPoolExecutor
import datetime
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

CATEGORY_LABELS = {
    "prawo": "Prawo i legislacja",
    "system": "System ochrony zdrowia",
    "leki": "Leki i refundacja",
    "badania": "Badania naukowe i leczenie",
    "granty": "Granty, dotacje i konkursy NGO",
    "media": "Newsy branżowe i media",
    "organizacje": "Organizacje i środowisko",
}

# Deklaratywne konfiguracje źródeł obsługiwanych przez współdzielone ekstraktory:
# 1) Strony w szablonie gov.pl (_fetch_gov_pl_section)
GOV_PL_SOURCES = {
    # A09, A10
    "rpp": {
        "url": "https://www.gov.pl/web/rpp/aktualnosci",
        "category": "prawo",
        "paginated": True,
    },
    "rodzina": {
        "url": "https://www.gov.pl/web/rodzina",
        "category": "prawo",
        "paginated": False,
    },
    # B01, B02, B06
    "zdrowie": {
        "url": "https://www.gov.pl/web/zdrowie/aktualnosci3",
        "category": "system",
        "paginated": True,
    },
    "zdrowie_komunikaty": {
        "url": "https://www.gov.pl/web/zdrowie/komunikaty1",
        "category": "system",
        "paginated": True,
    },
    "zdrowie_leki": {
        "url": "https://www.gov.pl/web/zdrowie/leki",
        "category": "leki",
        "paginated": False,
    },
    "zdrowie_wytyczne": {
        "url": "https://www.gov.pl/web/zdrowie/wytyczne",
        "category": "system",
        "paginated": False,
    },
    "zdrowie_rada_zp": {
        "url": "https://www.gov.pl/web/zdrowie/rada-do-spraw-zdrowia-psychicznego",
        "category": "system",
        "paginated": False,
    },
    "gif": {
        "url": "https://www.gov.pl/web/gif/aktualnosci",
        "category": "leki",
        "paginated": True,
    },
    # D03, D04
    "rodzina_konkursy": {
        "url": "https://www.gov.pl/web/rodzina/konkursy",
        "category": "granty",
        "paginated": False,
    },
    "pozytek": {
        "url": "https://www.gov.pl/web/pozytek/aktualnosci",
        "category": "granty",
        "paginated": True,
    },
}

# 2) Kanały RSS / Atom / RDF (get_rss_feed)
RSS_SOURCES = {
    # A07
    "eurlex": {
        "url": "https://eur-lex.europa.eu/EN/display-feed.rss?rssId=1",
        "category": "prawo",
    },
    # C06, C08, C11
    "ema": {
        "url": "https://www.ema.europa.eu/en/news.xml",
        "category": "leki",
    },
    "who": {
        "url": "https://www.who.int/rss-feeds/news-english.xml",
        "category": "badania",
    },
    "lancet_psychiatry": {
        "url": "https://www.thelancet.com/rssfeed/lanpsy_current.xml",
        "category": "badania",
        "score_title_only": True,
    },
    "npj_schizophrenia": {
        "url": "https://www.nature.com/npjschz.rss",
        "category": "badania",
        "score_title_only": True,
    },
    "frontiers_psychiatry": {
        "url": "https://www.frontiersin.org/journals/psychiatry/rss",
        "category": "badania",
        "score_title_only": True,
    },
    # E01, E04, E06, E07, E08 (zweryfikowane adresy kanałów RSS/Atom)
    "rynek_zdrowia": {
        "url": "https://www.rynekzdrowia.pl/Kanal/all.xml",
        "category": "media",
    },
    "puls_medycyny": {
        "url": "https://pulsmedycyny.pl/rss",
        "category": "media",
    },
    "nauka_w_polsce": {
        "url": "https://naukawpolsce.pl/rss.xml",
        "category": "media",
    },
    "infor_zp": {
        "url": "https://www.infor.pl/tematy/zdrowie-psychiczne.feed",
        "category": "media",
    },
    "gazeta_prawna": {
        "url": "https://www.gazetaprawna.pl/.feed",
        "category": "media",
    },
}

# 3) Portale HTML bez publicznego API/RSS (_fetch_portal_source -> _extract_portal_entries)
PORTAL_SOURCES = {
    # A05, A06, A08, A10
    "rcl": {
        "url": "https://legislacja.rcl.gov.pl/projekty",
        "category": "prawo",
        "container_selectors": ("tr", "article", "li"),
        "href_contains": "/projekt/",
    },
    "senat": {
        "url": "https://www.senat.gov.pl/prace/druki/",
        "category": "prawo",
        "container_selectors": ("tr", "article", ".druk", "li"),
        "href_contains": "druk",
    },
    "rpo": {
        "url": "https://brpo.gov.pl",
        "category": "prawo",
        "container_selectors": ("article", ".views-row", ".news-item"),
    },
    "bon": {
        "url": "https://niepelnosprawni.gov.pl",
        "category": "prawo",
        "container_selectors": ("article", ".views-row", ".news-item", "tr"),
        "same_domain": True,
    },
    # B03, B04, B05, B07, B08, B09
    "nfz": {
        "url": "https://www.nfz.gov.pl/aktualnosci/aktualnosci-centrali/",
        "category": "system",
        "href_contains": "/aktualnosci/",
    },
    "urpl": {
        "url": "https://www.urpl.gov.pl/pl/aktualnosci",
        "category": "leki",
    },
    "aotmit": {
        "url": "https://www.aotmit.gov.pl/aktualnosci/",
        "category": "leki",
    },
    "cez": {
        "url": "https://cez.gov.pl/pl/page/o-nas/aktualnosci",
        "category": "system",
        "href_contains": "/aktualnosci/",
    },
    "pzh": {
        "url": "https://www.pzh.gov.pl/aktualnosci/",
        "category": "system",
    },
    "zus": {
        "url": "https://www.zus.pl/o-zus/aktualnosci",
        "category": "system",
    },
    # C09, C10, C11 (PL), C12, C13, C14/E09, C15
    "nimh": {
        "url": "https://www.nimh.nih.gov/news/science-updates",
        "category": "badania",
    },
    "cochrane": {
        "url": "https://www.cochrane.org/about-us/news/all",
        "category": "badania",
        "href_contains": "/news/",
    },
    "psychiatria_polska": {
        "url": "https://www.psychiatriapolska.pl",
        "category": "badania",
        "container_selectors": ("article", ".views-row", ".news-item", "h2", "h3"),
        "href_contains": ",0,2.html",
    },
    "ipin": {
        "url": "https://ipin.edu.pl/aktualnosci/",
        "category": "badania",
    },
    "ptp": {
        "url": "https://psychiatria.org.pl/aktualnosci",
        "category": "badania",
        "container_selectors": ("article", ".news-item", ".views-row", "h2", "h3"),
        "href_contains": "/aktualnosci/",
    },
    "mp_psychiatria": {
        "url": "https://www.mp.pl/psychiatria/aktualnosci",
        "category": "badania",
        "container_selectors": ("article", "h2", "h3"),
        "href_contains": "/psychiatria/aktualnosci/",
    },
    "cordis": {
        "url": "https://cordis.europa.eu/news",
        "category": "badania",
    },
    # D01, D02, D05, D06, D09, D11, D12
    "niw": {
        "url": "https://niw.gov.pl/nasze-programy/",
        "category": "granty",
    },
    "pfron": {
        "url": "https://www.pfron.org.pl/aktualnosci/",
        "category": "granty",
    },
    "pfron_ngo": {
        "url": "https://www.pfron.org.pl/o-funduszu/projekty/wspolpraca-z-organizacjami-pozarzadowymi/",
        "category": "granty",
        "container_selectors": ("article", ".news-item", "h2", "h3"),
    },
    "ngo_pl": {
        "url": "https://publicystyka.ngo.pl",
        "category": "granty",
    },
    "fundusze_ngo": {
        "url": "https://fundusze.ngo.pl",
        "category": "granty",
    },
    "fundusze_eu": {
        "url": "https://funduszeeuropejskie.gov.pl/nabory-wnioskow",
        "category": "granty",
    },
    "eog": {
        "url": "https://www.eog.gov.pl/strony/aktualnosci/",
        "category": "granty",
    },
    "batory": {
        "url": "https://www.batory.org.pl/aktualnosci/",
        "category": "granty",
    },
    "fundacja_orange": {
        "url": "https://fundacja.orange.pl/aktualnosci",
        "category": "granty",
    },
    "pafw": {
        "url": "https://pafw.pl/",
        "category": "granty",
        "href_contains": "/wydarzenie/",
    },
    # E02, E03, E05 (portale bez sprawnego RSS)
    "termedia": {
        "url": "https://www.termedia.pl/Aktualnosci",
        "category": "media",
    },
    "medexpress": {
        "url": "https://www.medexpress.pl/",
        "category": "media",
        "container_selectors": ("article", "h2", "h3"),
    },
    "gazeta_lekarska": {
        "url": "https://gazetalekarska.pl/",
        "category": "media",
        "container_selectors": ("article", ".post", "h2", "h3"),
    },
    # F03, F04
    "mhe": {
        "url": "https://www.mhe-sme.org/news/",
        "category": "organizacje",
    },
    "eufami": {
        "url": "https://www.eufami.org/en/all-news-0",
        "category": "organizacje",
    },
}

# 4) Dedykowane źródła REST API
API_DIGEST_SOURCES = (
    "eli",
    "sejm_prints",
    "sejm_processes",
    "pubmed",
    "clinical_trials",
    "europe_pmc",
    "openalex",
    "medrxiv",
    "openfda",
    "eu_funding",
)

DEFAULT_DIGEST_SOURCES = (
    *API_DIGEST_SOURCES,
    *GOV_PL_SOURCES.keys(),
    *RSS_SOURCES.keys(),
    *PORTAL_SOURCES.keys(),
)


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _first_str(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return ""


class GovService:
    def __init__(self, term=10, timeout=30):
        self.TERM = term  # liczba określająca obecną kadencję Sejmu
        self.TIMEOUT = timeout

        # A01: ELI API Sejmu (Dziennik Ustaw i Monitor Polski)
        self.BASE_DUIMP_URL = "https://api.sejm.gov.pl/eli"
        # A02: API Sejmu (druki i procesy legislacyjne)
        self.BASE_SEJM_URL = "https://api.sejm.gov.pl/sejm"
        # A07: EUR-Lex RSS (domyślny kanał dla aktów Parlamentu i Rady)
        self.EURLEX_RSS_URL = RSS_SOURCES["eurlex"]["url"]
        # A11: Portal Danych Publicznych (dane.gov.pl)
        self.BASE_DANE_GOV_URL = "https://api.dane.gov.pl/1.4"

        # A05, A06, A08, A09, A10: portale WWW bez publicznego API
        self.RCL_URL = PORTAL_SOURCES["rcl"]["url"]
        self.SENAT_URL = PORTAL_SOURCES["senat"]["url"]
        self.RPO_URL = "https://bip.brpo.gov.pl"
        self.RPO_NEWS_URL = PORTAL_SOURCES["rpo"]["url"]
        self.RPP_URL = GOV_PL_SOURCES["rpp"]["url"]
        self.BON_URL = PORTAL_SOURCES["bon"]["url"]
        self.RODZINA_URL = GOV_PL_SOURCES["rodzina"]["url"]

        # C01-C05, C07, D08, F02: publiczne REST API (badania, leki, granty UE, KRS)
        self.PUBMED_EUTILS_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        self.CLINICAL_TRIALS_URL = "https://clinicaltrials.gov/api/v2/studies"
        self.EUROPE_PMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
        self.OPENALEX_URL = "https://api.openalex.org/works"
        self.BIORXIV_URL = "https://api.biorxiv.org/details"
        self.OPENFDA_ENFORCEMENT_URL = "https://api.fda.gov/drug/enforcement.json"
        self.EU_FUNDING_API_URL = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
        self.KRS_API_URL = "https://api-krs.ms.gov.pl/api/krs/OdpisAktualny"

        self.CONTACT_EMAIL = os.environ.get(
            "MONITOR_CONTACT_EMAIL", "krzysztof.sokolowski.biz@gmail.com"
        )
        self.HEADERS = {
            "User-Agent": f"FundacjaAutomatyzacja/0.1 (mailto:{self.CONTACT_EMAIL})",
        }

        # Monitorowanie strony MZ
        self.ZDROWIE_URL = GOV_PL_SOURCES["zdrowie"]["url"]
        # Katalog danych można przenieść poza pakiet (np. wolumen w Dockerze) przez FUNDACJA_DATA_DIR.
        data_dir = Path(
            os.environ.get(
                "FUNDACJA_DATA_DIR",
                str(Path(__file__).resolve().parent.parent / "data"),
            )
        )
        self.STATE_PATH = data_dir / "zdrowie_state.json"
        self.CUSTOM_SOURCES_PATH = data_dir / "custom_sources.json"

    def _get_json(self, url, params=None):
        response = requests.get(
            url,
            params=params,
            headers={**self.HEADERS, "Accept": "application/json"},
            timeout=self.TIMEOUT,
        )
        response.raise_for_status()
        return response.json()

    def _post_json(self, url, params=None, payload=None, files=None):
        kwargs = {
            "params": params,
            "headers": {**self.HEADERS, "Accept": "application/json"},
            "timeout": self.TIMEOUT,
        }
        if files is not None:
            kwargs["files"] = files
        else:
            kwargs["json"] = payload if payload is not None else {}
        response = requests.post(url, **kwargs)
        response.raise_for_status()
        return response.json()

    def _get_text(self, url, params=None):
        response = requests.get(
            url,
            params=params,
            headers=self.HEADERS,
            timeout=self.TIMEOUT,
        )
        response.raise_for_status()
        return response.text

    def _cutoff_date(self, days):
        return (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%Y-%m-%d")

    @staticmethod
    def _today_date() -> str:
        return datetime.datetime.now().strftime("%Y-%m-%d")

    @staticmethod
    def _extract_date_from_text(text: str) -> str:
        iso_match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", text)
        if iso_match:
            return iso_match.group(1)
        slash_match = re.search(r"(?<!\d)(\d{4})/(\d{2})/(\d{2})(?!\d)", text)
        if slash_match:
            year, month, day = slash_match.groups()
            return f"{year}-{month}-{day}"
        pl_match = re.search(r"(?<!\d)(\d{2})\.(\d{2})\.(\d{4})(?!\d)", text)
        if pl_match:
            day, month, year = pl_match.groups()
            return f"{year}-{month}-{day}"
        return ""

    def _parse_feed_date(self, raw: str) -> str:
        raw = (raw or "").strip()
        if not raw:
            return ""
        try:
            return parsedate_to_datetime(raw).strftime("%Y-%m-%d")
        except (TypeError, ValueError, IndexError):
            pass
        return self._extract_date_from_text(raw)

    @staticmethod
    def _strip_chrome(html_text: str) -> BeautifulSoup:
        soup = BeautifulSoup(html_text, "html.parser")
        for tag in soup.select(
            "header, nav, footer, aside, script, style, .sidebar, .menu, .breadcrumb, .breadcrumbs, [role='navigation']"
        ):
            tag.decompose()
        return soup

    def _extract_gov_pl_items(self, html_text: str, base_url: str) -> list[dict]:
        """Wyciąga listę artykułów z HTML stron w szablonie gov.pl."""
        soup = BeautifulSoup(html_text, "html.parser")
        items = []
        for art in soup.select("article.article-area__article"):
            a = art.select_one("a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            url = urljoin(base_url, a.get("href", ""))
            date_el = art.select_one("time, .date")
            date = date_el.get_text(strip=True) if date_el else ""
            items.append({"title": title, "url": url, "date": date})
        return items

    def _extract_portal_entries(
        self,
        html_text: str,
        base_url: str,
        source: str,
        container_selectors: tuple[str, ...] = ("article", ".views-row", ".news-item", "tr", "h2", "h3"),
        href_contains: str | None = None,
        limit: int | None = None,
        category: str = "",
        days: int | None = None,
        same_domain: bool = False,
    ) -> list[dict]:
        soup = self._strip_chrome(html_text)
        root = soup.select_one("main, #content, .content") or soup
        cutoff = self._cutoff_date(days) if days is not None else None
        base_host = urlparse(base_url).netloc.lower() if same_domain else ""
        items: list[dict] = []
        seen: set[str] = set()

        def add_entry(title: str, href: str, context_text: str = "", date_text: str = "") -> bool:
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                return False
            if href_contains and href_contains not in href:
                return False
            clean_title = " ".join(title.split())
            if len(clean_title) < 10 or clean_title.startswith(("»", "›", ">", "•")):
                return False
            full_url = urljoin(base_url, href.strip())
            if base_host and urlparse(full_url).netloc.lower() != base_host:
                return False
            if full_url in seen:
                return False
            seen.add(full_url)
            date_val = date_text or self._extract_date_from_text(context_text or clean_title)
            if cutoff and date_val and date_val < cutoff:
                return False
            summary = " ".join(context_text.split())
            if summary == clean_title:
                summary = ""
            entry = {
                "source": source,
                "title": clean_title,
                "url": full_url,
                "date": date_val,
                "summary": summary,
            }
            if category:
                entry["category"] = category
            items.append(entry)
            return limit is not None and len(items) >= limit

        for selector in container_selectors:
            # Jeśli silniejsze selektory (article/tr/news-item) już znalazły wpisy,
            # nie zeskrobuj ogólnych list <li> (które często są menu lub stopką).
            if selector == "li" and items:
                continue
            for container in root.select(selector):
                links = container.select("a[href]")
                if not links:
                    continue
                target_link = next(
                    (
                        a
                        for a in links
                        if not href_contains or href_contains in a.get("href", "")
                    ),
                    None,
                )
                if not target_link:
                    continue
                link_text = target_link.get_text(" ", strip=True)
                container_text = container.get_text(" ", strip=True)
                title = link_text
                if len(link_text) < 12 or link_text.casefold() in {"więcej", "szczegóły", "czytaj więcej", "pobierz"}:
                    heading = container.select_one("h1, h2, h3, h4, .title")
                    title = heading.get_text(" ", strip=True) if heading else container_text
                date_el = container.select_one("time, .date")
                date_text = ""
                if date_el:
                    date_text = self._extract_date_from_text(
                        date_el.get("datetime", "") or date_el.get_text(strip=True)
                    )
                if add_entry(title, target_link.get("href", ""), container_text, date_text):
                    return items

        if not items:
            for a in root.select("a[href]"):
                if add_entry(a.get_text(" ", strip=True), a.get("href", "")):
                    return items

        return items

    # --- Współdzielone generyczne silniki pobierania (gov.pl, portale HTML, RSS/Atom) ---

    def get_gov_pl_section(
        self,
        source: str,
        url: str,
        page: int = 1,
        size: int = 20,
        limit: int | None = None,
        paginated: bool = True,
        category: str = "",
        days: int | None = None,
    ) -> list[dict]:
        """Uogólniony ekstraktor dla sekcji w szablonie gov.pl z fallbackiem na parser portalu."""
        target_url = f"{url}?page={page}&size={size}" if paginated else url
        html_text = self._get_text(target_url)
        cutoff = self._cutoff_date(days) if days is not None else None
        gov_items = self._extract_gov_pl_items(html_text, url)
        if gov_items:
            items = []
            for it in gov_items:
                date_val = self._extract_date_from_text(it.get("date", "")) or it.get("date", "")
                if cutoff and date_val and len(date_val) == 10 and date_val < cutoff:
                    continue
                items.append(
                    {
                        **it,
                        "source": source,
                        **({"category": category} if category else {}),
                        "date": date_val,
                    }
                )
            return items[:limit] if limit is not None else items
        return self._extract_portal_entries(
            html_text,
            url,
            source=source,
            limit=limit,
            category=category,
            days=days,
        )

    def get_portal_entries(
        self,
        source: str,
        url: str,
        container_selectors: tuple[str, ...] = ("article", ".views-row", ".news-item", "tr", "h2", "h3"),
        href_contains: str | None = None,
        limit: int | None = None,
        category: str = "",
        days: int | None = None,
        same_domain: bool = False,
    ) -> list[dict]:
        """Uogólniony ekstraktor dla portali HTML bez API/RSS."""
        html_text = self._get_text(url)
        return self._extract_portal_entries(
            html_text,
            url,
            source=source,
            container_selectors=container_selectors,
            href_contains=href_contains,
            limit=limit,
            category=category,
            days=days,
            same_domain=same_domain,
        )

    def get_rss_feed(
        self,
        url: str,
        source: str,
        days: int | None = 7,
        limit: int | None = None,
        category: str = "",
        score_title_only: bool = False,
    ) -> list[dict]:
        """Generyczny czytnik kanałów RSS 2.0, RSS 1.0 (RDF) oraz Atom."""
        cutoff = self._cutoff_date(days) if days is not None else None
        xml_text = self._get_text(url)
        root = ET.fromstring(xml_text)

        entries = [el for el in root.iter() if _local_tag(el.tag) in ("item", "entry")]
        items: list[dict] = []

        for entry in entries:
            title = ""
            link = ""
            pub_date_raw = ""
            desc_raw = ""

            for child in entry:
                tag = _local_tag(child.tag)
                text = (child.text or "").strip()
                if tag == "title" and not title:
                    title = text
                elif tag == "link":
                    href = (child.attrib.get("href") or "").strip()
                    rel = (child.attrib.get("rel") or "alternate").strip()
                    if href and (not link or rel == "alternate"):
                        link = href
                    elif text and not link:
                        link = text
                elif tag in ("pubDate", "published", "updated", "date") and not pub_date_raw:
                    pub_date_raw = text
                elif tag in ("description", "summary", "content") and not desc_raw:
                    desc_raw = text

            pub_date = self._parse_feed_date(pub_date_raw)
            if cutoff and pub_date and pub_date < cutoff:
                continue

            summary = (
                BeautifulSoup(desc_raw, "html.parser").get_text(" ", strip=True)
                if desc_raw
                else ""
            )
            record = {
                "source": source,
                "title": title,
                "url": link,
                "date": pub_date,
                "published": pub_date_raw,
                "summary": summary,
            }
            if category:
                record["category"] = category
            if score_title_only:
                record["score_title_only"] = True
            items.append(record)
            if limit is not None and len(items) >= limit:
                break

        return items

    # --- A01: ELI API Sejmu (Dziennik Ustaw i Monitor Polski) ---

    def get_eli_latest_acts(self, days=7, publisher=None):
        """Pobiera wszystkie akty ogłoszone w ciągu ostatnich `days` dni (posortowane od najnowszych)."""
        all_items = []
        offset = 0
        total = None
        page_size = 100

        while True:
            params = {
                "pubDateFrom": self._cutoff_date(days),
                "sortBy": "announcementDate",
                "sortDir": "desc",
                "limit": page_size,
                "offset": offset,
            }
            if publisher:
                params["publisher"] = publisher

            data = self._get_json(f"{self.BASE_DUIMP_URL}/acts/search", params=params)
            batch = data.get("items", [])
            if total is None:
                total = data.get("totalCount")

            if not batch:
                break

            all_items.extend(batch)
            offset += len(batch)

            if total is not None and len(all_items) >= total:
                break

        return {
            "total": total if total is not None else len(all_items),
            "items": all_items,
        }

    def get_eli_changes(self, days=7, limit=100, offset=0):
        """Pobiera modyfikacje rekordów w bazie ELI (uwaga: obejmuje też starsze akty po zmianie metadanych)."""
        since = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        data = self._get_json(
            f"{self.BASE_DUIMP_URL}/changes/acts",
            params={"since": since, "limit": limit, "offset": offset},
        )
        items = sorted(
            data.get("items", []),
            key=lambda item: item.get("changeDate", ""),
            reverse=True,
        )
        return {
            "total": data.get("totalCount"),
            "items": items,
        }

    def search_eli_acts(self, publisher="DU", year=None, title=None, keyword=None, limit=20):
        params = {
            k: v
            for k, v in {
                "publisher": publisher,
                "year": year,
                "title": title,
                "keyword": keyword,
                "limit": limit,
            }.items()
            if v is not None
        }
        data = self._get_json(f"{self.BASE_DUIMP_URL}/acts/search", params=params)
        return {
            "total": data.get("totalCount"),
            "items": data.get("items", []),
        }

    # --- A02: API Sejmu (druki sejmowe i procesy legislacyjne) ---

    def get_sejm_prints(self, days=7, limit=None):
        cutoff = self._cutoff_date(days)
        prints = self._get_json(f"{self.BASE_SEJM_URL}/term{self.TERM}/prints")
        recent = [p for p in prints if p.get("deliveryDate", "")[:10] >= cutoff]
        recent.sort(key=lambda p: p.get("deliveryDate", ""), reverse=True)
        if limit is not None:
            recent = recent[:limit]

        enriched = []
        for p in recent:
            num = p.get("number")
            url = (
                f"https://www.sejm.gov.pl/sejm{self.TERM}.nsf/druk.xsp?nr={num}"
                if num is not None
                else ""
            )
            enriched.append(
                {
                    **p,
                    "source": "sejm_prints",
                    "category": "prawo",
                    "url": url,
                    "date": (p.get("deliveryDate") or "")[:10],
                    "summary": p.get("documentType") or "",
                }
            )
        return enriched

    def get_sejm_processes(self, days=7, passed_only=False, limit=None):
        cutoff = self._cutoff_date(days)
        suffix = "/processes/passed" if passed_only else "/processes"
        processes = self._get_json(f"{self.BASE_SEJM_URL}/term{self.TERM}{suffix}")
        recent = [
            p
            for p in processes
            if (p.get("changeDate") or p.get("processStartDate") or "")[:10] >= cutoff
        ]
        recent.sort(
            key=lambda p: p.get("changeDate") or p.get("processStartDate") or "",
            reverse=True,
        )
        if limit is not None:
            recent = recent[:limit]

        enriched = []
        for p in recent:
            prints = p.get("prints") or []
            ref_num = p.get("number") or (prints[0] if prints else None)
            url = (
                f"https://www.sejm.gov.pl/sejm{self.TERM}.nsf/PrzebiegProc.xsp?nr={ref_num}"
                if ref_num is not None
                else ""
            )
            item = {
                **p,
                "source": "sejm_processes",
                "category": "prawo",
                "url": url,
                "date": (p.get("changeDate") or p.get("processStartDate") or "")[:10],
                "summary": p.get("description") or p.get("documentType") or "",
            }
            eli_id = p.get("ELI")
            if isinstance(eli_id, str) and eli_id.count("/") == 2:
                pub, yr, pos = eli_id.split("/")
                if yr.isdigit() and pos.isdigit():
                    item["links"] = self.get_act_web_links(pub, int(yr), int(pos))
            enriched.append(item)
        return enriched

    # --- A03 i A04: ELI, ISAP i Dziennik Ustaw (linki WWW do podglądu) ---

    def get_act_web_links(self, publisher, year, position):
        pub = publisher.upper()
        links = {
            "eli": f"https://eli.gov.pl/eli/{pub}/{year}/{position}/ogl",
            "isap": f"https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=W{pub}{year}{position:07d}",
        }
        if pub == "DU":
            links["dziennik_ustaw"] = f"https://dziennikustaw.gov.pl/DU/{year}/{position}"
        return links

    # --- A05, A06, A08, A09, A10, B01: Zachowane wrappery delegujące do wspólnych silników ---

    def get_rcl_projects(self, limit=None):
        """A05: Rządowe Centrum Legislacji."""
        cfg = PORTAL_SOURCES["rcl"]
        return self.get_portal_entries(
            "rcl",
            self.RCL_URL,
            container_selectors=cfg["container_selectors"],
            href_contains=cfg.get("href_contains"),
            limit=limit,
            category=cfg["category"],
        )

    def get_senat_prints(self, limit=None):
        """A06: Senat RP (druki senackie)."""
        cfg = PORTAL_SOURCES["senat"]
        return self.get_portal_entries(
            "senat",
            self.SENAT_URL,
            container_selectors=cfg["container_selectors"],
            href_contains=cfg.get("href_contains"),
            limit=limit,
            category=cfg["category"],
        )

    def get_rpo_news(self, limit=None):
        """A08: Rzecznik Praw Obywatelskich."""
        cfg = PORTAL_SOURCES["rpo"]
        return self.get_portal_entries(
            "rpo",
            self.RPO_NEWS_URL,
            container_selectors=cfg["container_selectors"],
            limit=limit,
            category=cfg["category"],
        )

    def get_rpp_news(self, page=1, size=20):
        """A09: Rzecznik Praw Pacjenta (szablon gov.pl)."""
        return self.get_gov_pl_section(
            "rpp",
            self.RPP_URL,
            page=page,
            size=size,
            paginated=True,
            category=GOV_PL_SOURCES["rpp"]["category"],
        )

    def get_bon_news(self, limit=None):
        """A10: Pełnomocnik Rządu ds. Osób Niepełnosprawnych."""
        cfg = PORTAL_SOURCES["bon"]
        return self.get_portal_entries(
            "bon",
            self.BON_URL,
            container_selectors=cfg["container_selectors"],
            limit=limit,
            category=cfg["category"],
        )

    def get_rodzina_news(self, limit=None):
        """A10: Ministerstwo Rodziny, Pracy i Polityki Społecznej (gov.pl/web/rodzina)."""
        return self.get_gov_pl_section(
            "rodzina",
            self.RODZINA_URL,
            limit=limit,
            paginated=False,
            category=GOV_PL_SOURCES["rodzina"]["category"],
        )

    def get_zdrowie_news(self, page=1, size=20):
        """Aktualności Ministerstwa Zdrowia (szablon gov.pl)."""
        return self.get_gov_pl_section(
            "zdrowie",
            self.ZDROWIE_URL,
            page=page,
            size=size,
            paginated=True,
            category=GOV_PL_SOURCES["zdrowie"]["category"],
        )

    # --- A07: EUR-Lex (RSS) ---

    def get_eurlex_rss(self, days=7, rss_url=None, limit=None):
        return self.get_rss_feed(
            url=rss_url or self.EURLEX_RSS_URL,
            source="eurlex",
            days=days,
            limit=limit,
            category="prawo",
        )

    # --- A11: Portal Danych Publicznych (dane.gov.pl) ---

    def get_dane_gov_datasets(self, query=None, days=None, limit=50):
        params = {"per_page": limit, "sort": "-modified"}
        if query:
            params["q"] = query
        data = self._get_json(f"{self.BASE_DANE_GOV_URL}/datasets", params=params)
        raw_items = data.get("data", [])

        if days is not None:
            cutoff = self._cutoff_date(days)
            raw_items = [
                item
                for item in raw_items
                if item.get("attributes", {}).get("modified", "")[:10] >= cutoff
            ]

        normalized = []
        for item in raw_items:
            attrs = item.get("attributes", {})
            ds_id = item.get("id", "")
            slug = attrs.get("slug")
            url = (
                f"https://dane.gov.pl/pl/dataset/{ds_id},{slug}"
                if ds_id and slug
                else f"https://dane.gov.pl/pl/dataset/{ds_id}" if ds_id else ""
            )
            normalized.append(
                {
                    "source": "dane_gov",
                    "category": "prawo",
                    "id": ds_id,
                    "title": attrs.get("title", ""),
                    "url": url,
                    "date": (attrs.get("modified") or "")[:10],
                    "summary": attrs.get("notes") or "",
                }
            )
        return normalized

    # --- C01-C05, C07, D08, F02: Dedykowane źródła REST API ---

    def get_pubmed_articles(
        self,
        term="schizophrenia[Title/Abstract] OR psychosis[Title/Abstract]",
        days=7,
        limit=30,
    ) -> list[dict]:
        """C01: PubMed (NCBI E-utilities: esearch + esummary)."""
        common = {"tool": "FundacjaAutomatyzacja", "email": self.CONTACT_EMAIL}
        cutoff = self._cutoff_date(days) if days is not None else None
        search = self._get_json(
            f"{self.PUBMED_EUTILS_URL}/esearch.fcgi",
            params={
                **common,
                "db": "pubmed",
                "term": term,
                "reldate": days,
                "datetype": "pdat",
                "retmax": limit,
                "retmode": "json",
            },
        )
        ids = (search.get("esearchresult") or {}).get("idlist") or []
        if not ids:
            return []

        summary_resp = self._get_json(
            f"{self.PUBMED_EUTILS_URL}/esummary.fcgi",
            params={**common, "db": "pubmed", "id": ",".join(ids), "retmode": "json"},
        )
        result = summary_resp.get("result") or {}
        items = []
        for pmid in ids:
            rec = result.get(pmid) or {}
            journal = rec.get("fulljournalname") or rec.get("source") or ""
            pubdate = rec.get("sortpubdate") or rec.get("pubdate") or ""
            date_iso = self._extract_date_from_text(pubdate)
            if cutoff and date_iso and date_iso < cutoff:
                continue
            items.append(
                {
                    "source": "pubmed",
                    "category": "badania",
                    "id": pmid,
                    "title": (rec.get("title") or "").strip(),
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "date": date_iso,
                    "summary": journal,
                    "score_title_only": True,
                }
            )
        return items

    def get_clinical_trials(
        self,
        condition="schizophrenia",
        status="RECRUITING",
        days=7,
        limit=20,
    ) -> list[dict]:
        """C02: ClinicalTrials.gov REST API v2."""
        params = {
            "query.cond": condition,
            "sort": "LastUpdatePostDate:desc",
            "pageSize": limit,
            "format": "json",
        }
        if status:
            params["filter.overallStatus"] = status

        data = self._get_json(self.CLINICAL_TRIALS_URL, params=params)
        cutoff = self._cutoff_date(days) if days is not None else None
        out = []
        for study in data.get("studies", []):
            proto = study.get("protocolSection") or {}
            ident = proto.get("identificationModule") or {}
            status_mod = proto.get("statusModule") or {}
            desc_mod = proto.get("descriptionModule") or {}
            cond_mod = proto.get("conditionsModule") or {}
            design_mod = proto.get("designModule") or {}

            nct = ident.get("nctId", "")
            updated = (status_mod.get("lastUpdatePostDateStruct") or {}).get("date", "")
            if cutoff and updated and updated[:10] < cutoff:
                continue

            phases = ", ".join(design_mod.get("phases") or [])
            conditions = ", ".join(cond_mod.get("conditions") or [])
            summary_parts = [
                status_mod.get("overallStatus") or "",
                phases,
                conditions,
                desc_mod.get("briefSummary") or "",
            ]
            out.append(
                {
                    "source": "clinical_trials",
                    "category": "badania",
                    "id": nct,
                    "title": ident.get("briefTitle") or ident.get("officialTitle") or "",
                    "url": f"https://clinicaltrials.gov/study/{nct}" if nct else "",
                    "date": updated[:10],
                    "summary": " · ".join(p for p in summary_parts if p),
                }
            )
        return out

    def get_europe_pmc_articles(
        self,
        query="schizophrenia OR psychosis",
        days=7,
        limit=25,
    ) -> list[dict]:
        """C03: Europe PMC REST API (publikacje + preprinty)."""
        cutoff = self._cutoff_date(days)
        today = self._today_date()
        data = self._get_json(
            self.EUROPE_PMC_URL,
            params={
                "query": f"({query}) AND FIRST_PDATE:[{cutoff} TO {today}]",
                "format": "json",
                "pageSize": limit,
                "resultType": "lite",
            },
        )
        results = (data.get("resultList") or {}).get("result") or []
        out = []
        for rec in results:
            src = rec.get("source") or ""
            rec_id = rec.get("id") or ""
            doi = rec.get("doi") or ""
            url = (
                f"https://europepmc.org/article/{src}/{rec_id}"
                if src and rec_id
                else f"https://doi.org/{doi}" if doi else ""
            )
            prefix = "[PREPRINT - niezrecenzowane] " if src == "PPR" else ""
            journal = rec.get("journalTitle") or rec.get("bookOrReportDetails", {}).get("publisher", "")
            out.append(
                {
                    "source": "europe_pmc",
                    "category": "badania",
                    "id": rec_id,
                    "title": (rec.get("title") or "").strip(),
                    "url": url,
                    "date": (rec.get("firstPublicationDate") or "")[:10],
                    "summary": f"{prefix}{journal}".strip(),
                    "score_title_only": True,
                }
            )
        return out

    def get_openalex_works(
        self,
        query="schizophrenia",
        days=7,
        limit=25,
    ) -> list[dict]:
        """C04: OpenAlex REST API."""
        cutoff = self._cutoff_date(days)
        data = self._get_json(
            self.OPENALEX_URL,
            params={
                "search": query,
                "filter": f"from_publication_date:{cutoff}",
                "sort": "publication_date:desc",
                "per-page": limit,
                "mailto": self.CONTACT_EMAIL,
            },
        )
        out = []
        for work in data.get("results") or []:
            primary = work.get("primary_location") or {}
            source_info = primary.get("source") or {}
            url = work.get("doi") or primary.get("landing_page_url") or work.get("id") or ""
            out.append(
                {
                    "source": "openalex",
                    "category": "badania",
                    "id": work.get("id") or "",
                    "title": (work.get("display_name") or work.get("title") or "").strip(),
                    "url": url,
                    "date": (work.get("publication_date") or "")[:10],
                    "summary": source_info.get("display_name") or "",
                    "score_title_only": True,
                }
            )
        return out

    def get_medrxiv_preprints(
        self,
        server="medrxiv",
        days=7,
        limit=100,
    ) -> list[dict]:
        """C05: medRxiv / bioRxiv API (preprinty — oznaczane jako niezrecenzowane)."""
        cutoff = self._cutoff_date(days)
        today = self._today_date()
        data = self._get_json(f"{self.BIORXIV_URL}/{server}/{cutoff}/{today}/0")
        collection = data.get("collection") or []
        if limit is not None:
            collection = collection[:limit]

        out = []
        for item in collection:
            doi = item.get("doi") or ""
            abstract = (item.get("abstract") or "").strip()
            snippet = abstract[:300]
            summary = f"[PREPRINT - niezrecenzowane] {snippet}".strip()
            out.append(
                {
                    "source": server,
                    "category": "badania",
                    "id": doi,
                    "title": (item.get("title") or "").strip(),
                    "url": f"https://www.{server}.org/content/{doi}" if doi else "",
                    "date": (item.get("date") or "")[:10],
                    "summary": summary,
                    "score_title_only": True,
                }
            )
        return out

    def get_openfda_drug_events(self, days=7, limit=25) -> list[dict]:
        """C07: openFDA Drug Enforcement API (wycofania i komunikaty bezpieczeństwa leków)."""
        cutoff_compact = self._cutoff_date(days).replace("-", "")
        today_compact = self._today_date().replace("-", "")
        data = self._get_json(
            self.OPENFDA_ENFORCEMENT_URL,
            params={
                "search": f"report_date:[{cutoff_compact} TO {today_compact}]",
                "limit": limit,
            },
        )
        out = []
        for rec in data.get("results") or []:
            recall_num = rec.get("recall_number") or ""
            event_id = rec.get("event_id") or ""
            raw_date = rec.get("report_date") or ""
            date_iso = (
                f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                if len(raw_date) == 8 and raw_date.isdigit()
                else ""
            )
            url = (
                f"https://www.accessdata.fda.gov/scripts/ires/?Event={event_id}"
                if event_id
                else f"{self.OPENFDA_ENFORCEMENT_URL}?search=recall_number:{recall_num}"
                if recall_num
                else ""
            )
            summary = " · ".join(
                part
                for part in (
                    rec.get("classification") or "",
                    rec.get("reason_for_recall") or "",
                    rec.get("recalling_firm") or "",
                )
                if part
            )
            out.append(
                {
                    "source": "openfda",
                    "category": "leki",
                    "id": recall_num or event_id,
                    "title": (rec.get("product_description") or f"FDA Recall {recall_num}").strip(),
                    "url": url,
                    "date": date_iso,
                    "summary": summary,
                }
            )
        return out

    def get_eu_funding_calls(self, query="mental health", limit=20) -> list[dict]:
        """D08: EU Funding & Tenders Portal (otwarte i zapowiedziane konkursy SEDIA, bez FAQ/archiwum)."""
        sedia_query = {
            "bool": {
                "must": [
                    {"terms": {"type": ["1", "2"]}},
                    {"terms": {"status": ["31094501", "31094502"]}},
                ]
            }
        }
        data = self._post_json(
            self.EU_FUNDING_API_URL,
            params={
                "apiKey": "SEDIA",
                "text": query,
                "pageSize": limit,
                "pageNumber": 1,
            },
            files={"query": ("blob", json.dumps(sedia_query), "application/json")},
        )
        today = self._today_date()
        seen_ids: set[str] = set()
        out = []
        for rec in data.get("results") or []:
            md = rec.get("metadata") or {}
            status = _first_str(md.get("status")).casefold()
            if status in {"ended", "closed", "31094503"}:
                continue
            identifier = _first_str(md.get("identifier")) or (rec.get("reference") or "").strip()
            if not identifier or identifier in seen_ids:
                continue
            deadline_iso = self._extract_date_from_text(_first_str(md.get("deadlineDate")))
            if deadline_iso and deadline_iso < today:
                continue
            seen_ids.add(identifier)
            title = _first_str(md.get("title")) or (rec.get("summary") or "").strip() or identifier
            url = (rec.get("url") or "").strip()
            if not url:
                url = (
                    "https://ec.europa.eu/info/funding-tenders/opportunities/portal/"
                    f"screen/opportunities/topic-details/{identifier}"
                )
            start_iso = self._extract_date_from_text(_first_str(md.get("startDate")))
            date_iso = start_iso or deadline_iso
            summary = (rec.get("content") or "").strip() or _first_str(md.get("callTitle"))
            out.append(
                {
                    "source": "eu_funding",
                    "category": "granty",
                    "id": identifier,
                    "title": title,
                    "url": url,
                    "date": date_iso,
                    "summary": summary,
                }
            )
        return out

    def get_krs_entity(self, krs_number: str, registry: str = "S") -> dict:
        """F02: Otwarte API KRS Ministerstwa Sprawiedliwości (odpis aktualny organizacji)."""
        krs_padded = str(krs_number).strip().zfill(10)
        return self._get_json(
            f"{self.KRS_API_URL}/{krs_padded}",
            params={"rejestr": registry, "format": "json"},
        )

    def _load_custom_sources(self) -> list[dict]:
        """Ładuje opcjonalne lokalne źródła (np. D07 regionalne FE, D10 BIP, F05) z custom_sources.json."""
        if not self.CUSTOM_SOURCES_PATH.exists():
            return []
        try:
            raw = json.loads(self.CUSTOM_SOURCES_PATH.read_text(encoding="utf-8"))
            return [entry for entry in raw if isinstance(entry, dict) and entry.get("name") and entry.get("url")]
        except (json.JSONDecodeError, OSError):
            return []

    # --- Agregator wszystkich źródeł ---

    def _build_fetchers(self, days: int) -> tuple[dict, dict[str, str]]:
        """Buduje mapę {nazwa_źródła: callable} oraz mapę {nazwa_źródła: kategoria}."""

        def fetch_eli():
            raw = self.get_eli_latest_acts(days=days)["items"]
            out = []
            for act in raw:
                links = self.get_act_web_links(act["publisher"], act["year"], act["pos"])
                out.append(
                    {
                        **act,
                        "source": "eli",
                        "category": "prawo",
                        "url": links.get("eli") or links.get("dziennik_ustaw") or links.get("isap", ""),
                        "date": (act.get("announcementDate") or act.get("promulgation") or "")[:10],
                        "links": links,
                    }
                )
            return out

        fetchers = {
            "eli": fetch_eli,
            "sejm_prints": lambda: self.get_sejm_prints(days=days),
            "sejm_processes": lambda: self.get_sejm_processes(days=days),
            "dane_gov": lambda: self.get_dane_gov_datasets(days=days),
            "pubmed": lambda: self.get_pubmed_articles(days=days),
            "clinical_trials": lambda: self.get_clinical_trials(days=days),
            "europe_pmc": lambda: self.get_europe_pmc_articles(days=days),
            "openalex": lambda: self.get_openalex_works(days=days),
            "medrxiv": lambda: self.get_medrxiv_preprints(days=days),
            "openfda": lambda: self.get_openfda_drug_events(days=days),
            "eu_funding": lambda: self.get_eu_funding_calls(),
        }
        categories = {
            "eli": "prawo",
            "sejm_prints": "prawo",
            "sejm_processes": "prawo",
            "dane_gov": "prawo",
            "pubmed": "badania",
            "clinical_trials": "badania",
            "europe_pmc": "badania",
            "openalex": "badania",
            "medrxiv": "badania",
            "openfda": "leki",
            "eu_funding": "granty",
        }

        for name, cfg in GOV_PL_SOURCES.items():
            fetchers[name] = lambda n=name, c=cfg: self.get_gov_pl_section(
                source=n,
                url=c["url"],
                paginated=c.get("paginated", True),
                category=c.get("category", ""),
                days=days,
            )
            categories[name] = cfg.get("category", "")

        for name, cfg in RSS_SOURCES.items():
            fetchers[name] = lambda n=name, c=cfg: self.get_rss_feed(
                url=c["url"],
                source=n,
                days=days,
                category=c.get("category", ""),
                score_title_only=c.get("score_title_only", False),
            )
            categories[name] = cfg.get("category", "")

        for name, cfg in PORTAL_SOURCES.items():
            fetchers[name] = lambda n=name, c=cfg: self.get_portal_entries(
                source=n,
                url=c["url"],
                container_selectors=c.get(
                    "container_selectors",
                    ("article", ".views-row", ".news-item", "tr", "h2", "h3"),
                ),
                href_contains=c.get("href_contains"),
                category=c.get("category", ""),
                days=days,
                same_domain=c.get("same_domain", False),
            )
            categories[name] = cfg.get("category", "")

        for entry in self._load_custom_sources():
            name = entry["name"]
            url = entry["url"]
            kind = (entry.get("type") or "portal").lower()
            cat = entry.get("category", "granty")
            if kind == "rss":
                fetchers[name] = lambda n=name, u=url, c=cat: self.get_rss_feed(
                    url=u, source=n, days=days, category=c
                )
            elif kind == "gov_pl":
                paginated = bool(entry.get("paginated", False))
                fetchers[name] = lambda n=name, u=url, p=paginated, c=cat: self.get_gov_pl_section(
                    source=n, url=u, paginated=p, category=c, days=days
                )
            else:
                selectors = tuple(
                    entry.get("container_selectors")
                    or ("article", ".views-row", ".news-item", "tr", "h2", "h3")
                )
                href_contains = entry.get("href_contains")
                fetchers[name] = lambda n=name, u=url, s=selectors, h=href_contains, c=cat: self.get_portal_entries(
                    source=n, url=u, container_selectors=s, href_contains=h, category=c, days=days
                )
            categories[name] = cat

        return fetchers, categories

    def collect_news(self, days=7, sources=None, max_workers=8):
        """Pobiera znormalizowane wpisy ze wszystkich wybranych źródeł równolegle z izolacją błędów."""
        fetchers, categories = self._build_fetchers(days=days)

        if sources:
            expanded: list[str] = []
            for entry in sources:
                if entry in CATEGORY_LABELS and entry not in fetchers:
                    expanded.extend(
                        name for name, cat in categories.items() if cat == entry and name != "dane_gov"
                    )
                else:
                    expanded.append(entry)
            selected = tuple(dict.fromkeys(expanded))
        else:
            custom_names = tuple(entry["name"] for entry in self._load_custom_sources())
            selected = tuple(dict.fromkeys((*DEFAULT_DIGEST_SOURCES, *custom_names)))

        items: list[dict] = []
        errors: dict[str, str] = {}

        valid_targets: list[tuple[str, object]] = []
        for name in selected:
            fetcher = fetchers.get(name)
            if not fetcher:
                errors[name] = f"Nieznane źródło: {name}"
                continue
            valid_targets.append((name, fetcher))

        if not valid_targets:
            return {"items": items, "errors": errors}

        workers = max(1, min(max_workers, len(valid_targets)))
        if workers == 1:
            for name, fetcher in valid_targets:
                try:
                    items.extend(fetcher())
                except Exception as exc:
                    errors[name] = str(exc)
            return {"items": items, "errors": errors}

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [(name, executor.submit(fetcher)) for name, fetcher in valid_targets]
            for name, future in futures:
                try:
                    items.extend(future.result())
                except Exception as exc:
                    errors[name] = str(exc)

        return {"items": items, "errors": errors}

    # --- Monitorowanie zmian na stronie MZ ---

    def _extract_zdrowie_items(self, html_text: str) -> list[dict]:
        return self._extract_gov_pl_items(html_text, self.ZDROWIE_URL)

    def _zdrowie_content_hash(self, items: list[dict]) -> str:
        """Hash tylko z listy artykułów (bez nawigacji) – stabilny, bez false-positive z menu."""
        payload = json.dumps(items, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _load_zdrowie_state(self) -> dict | None:
        if not self.STATE_PATH.exists():
            return None
        try:
            return json.loads(self.STATE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def _save_zdrowie_state(self, state: dict) -> None:
        self.STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _diff_items(
        self, old_items: list[dict], new_items: list[dict]
    ) -> dict:
        """Zwraca diff: added, removed, modified (różnice w title/date przy tym samym URL)."""
        old_by_url = {it["url"]: it for it in old_items}
        new_by_url = {it["url"]: it for it in new_items}
        added = [it for url, it in new_by_url.items() if url not in old_by_url]
        removed = [it for url, it in old_by_url.items() if url not in new_by_url]
        modified = []
        for url, new_it in new_by_url.items():
            if url in old_by_url:
                old_it = old_by_url[url]
                if old_it.get("title") != new_it.get("title") or old_it.get("date") != new_it.get("date"):
                    modified.append({"old": old_it, "new": new_it})
        return {"added": added, "removed": removed, "modified": modified}

    def get_zdrowie_state(self) -> dict | None:
        """Zwraca zapisany stan (hash, items, timestamp)."""
        return self._load_zdrowie_state()

    def check_zdrowie_changes(self, page: int = 1, size: int = 10) -> dict:
        """Sprawdza, czy na stronie pojawiły się nowe/update'owane artykuły.

        Zwraca słownik:
        - changed: bool
        - diff: {'added': [...], 'removed': [...], 'modified': [...]} (tylko przy changed=True)
        - items: lista aktualnych artykułów
        - previous_hash: hash ze stanu poprzedniego (lub None)
        """
        url = f"{self.ZDROWIE_URL}?page={page}&size={size}"
        html_text = self._get_text(url)
        items = self._extract_zdrowie_items(html_text)
        content_hash = self._zdrowie_content_hash(items)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()

        state = self._load_zdrowie_state()

        if state is None:
            # pierwszy raz – zapisujemy stan, bez wykrywania zmian
            self._save_zdrowie_state(
                {
                    "url": url,
                    "hash": content_hash,
                    "checked_at": now,
                    "items": items,
                }
            )
            return {
                "changed": False,
                "reason": "initial_state_saved",
                "items": items,
                "previous_hash": None,
            }

        if state.get("hash") == content_hash:
            # bez zmian – aktualizujemy timestamp i items
            state["checked_at"] = now
            state["items"] = items
            self._save_zdrowie_state(state)
            return {
                "changed": False,
                "reason": "no_changes",
                "items": items,
                "previous_hash": state.get("hash"),
            }

        # hash się zmienił – obliczamy diff
        diff = self._diff_items(state.get("items", []), items)
        new_state = {
            "url": url,
            "hash": content_hash,
            "checked_at": now,
            "items": items,
        }
        self._save_zdrowie_state(new_state)
        return {
            "changed": True,
            "diff": diff,
            "items": items,
            "previous_hash": state.get("hash"),
        }


if __name__ == "__main__":
    gov_service = GovService()
    print(gov_service.get_eli_latest_acts(days=2))
