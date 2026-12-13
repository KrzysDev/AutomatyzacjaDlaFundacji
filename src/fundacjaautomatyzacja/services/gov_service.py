# Używane do śledzenia aktualności i zmian prawnych ze źródeł rządowych i UE (A01-A11)

import datetime
from email.utils import parsedate_to_datetime
import html
import re
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import requests


class GovService:
    def __init__(self, term=10, timeout=30):
        self.TERM = term  # liczba określająca obecną kadencję Sejmu
        self.TIMEOUT = timeout

        # A01: ELI API Sejmu (Dziennik Ustaw i Monitor Polski)
        self.BASE_DUIMP_URL = "https://api.sejm.gov.pl/eli"
        # A02: API Sejmu (druki i procesy legislacyjne)
        self.BASE_SEJM_URL = "https://api.sejm.gov.pl/sejm"
        # A07: EUR-Lex RSS (domyślny kanał dla aktów Parlamentu i Rady)
        self.EURLEX_RSS_URL = "https://eur-lex.europa.eu/EN/display-feed.rss?rssId=1"
        # A11: Portal Danych Publicznych (dane.gov.pl)
        self.BASE_DANE_GOV_URL = "https://api.dane.gov.pl/1.4"

        # A05, A06, A08, A09, A10: portale WWW bez publicznego API
        self.RCL_URL = "https://legislacja.rcl.gov.pl/projekty"
        self.SENAT_URL = "https://www.senat.gov.pl/prace/druki/"
        self.RPO_URL = "https://bip.brpo.gov.pl"
        self.RPP_URL = "https://www.gov.pl/web/rpp/aktualnosci"
        self.BON_URL = "https://niepelnosprawni.gov.pl"

        self.HEADERS = {
            "User-Agent": "FundacjaAutomatyzacja/0.1",
        }

    def _get_json(self, url, params=None):
        response = requests.get(
            url,
            params=params,
            headers={**self.HEADERS, "Accept": "application/json"},
            timeout=self.TIMEOUT,
        )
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

    def _get_portal_links(self, url, limit=20):
        page_html = self._get_text(url)
        raw_links = re.findall(
            r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            page_html,
            flags=re.IGNORECASE | re.DOTALL,
        )

        items = []
        seen = set()
        for href, raw_title in raw_links:
            if href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw_title)).split())
            full_url = urljoin(url, href.strip())
            if len(title) < 5 or full_url in seen:
                continue
            seen.add(full_url)
            items.append({"title": title, "url": full_url})
            if len(items) >= limit:
                break
        return items

    # --- A01: ELI API Sejmu (Dziennik Ustaw i Monitor Polski) ---

    def get_eli_latest_acts(self, days=7, limit=10, offset=0, publisher=None):
        """Pobiera najnowsze akty ogłoszone w ciągu ostatnich `days` dni (posortowane od najnowszych)."""
        params = {
            "pubDateFrom": self._cutoff_date(days),
            "sortBy": "announcementDate",
            "sortDir": "desc",
            "limit": limit,
            "offset": offset,
        }
        if publisher:
            params["publisher"] = publisher

        data = self._get_json(f"{self.BASE_DUIMP_URL}/acts/search", params=params)
        return {
            "total": data.get("totalCount"),
            "items": data.get("items", []),
        }

    def get_eli_changes(self, days=7, limit=10, offset=0):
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

    def get_sejm_prints(self, days=7, limit=20):
        cutoff = self._cutoff_date(days)
        prints = self._get_json(f"{self.BASE_SEJM_URL}/term{self.TERM}/prints")
        recent = [p for p in prints if p.get("deliveryDate", "")[:10] >= cutoff]
        recent.sort(key=lambda p: p.get("deliveryDate", ""), reverse=True)
        return recent[:limit]

    def get_sejm_processes(self, days=7, passed_only=False, limit=20):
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
        return recent[:limit]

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

    # --- A05, A06, A08, A09, A10: Portale WWW bez API ---

    def get_rcl_projects(self, limit=20):
        """A05: Rządowe Centrum Legislacji."""
        return self._get_portal_links(self.RCL_URL, limit=limit)

    def get_senat_prints(self, limit=20):
        """A06: Senat RP (druki senackie)."""
        return self._get_portal_links(self.SENAT_URL, limit=limit)

    def get_rpo_news(self, limit=20):
        """A08: Rzecznik Praw Obywatelskich (BIP RPO)."""
        return self._get_portal_links(self.RPO_URL, limit=limit)

    def get_rpp_news(self, limit=20):
        """A09: Rzecznik Praw Pacjenta."""
        return self._get_portal_links(self.RPP_URL, limit=limit)

    def get_bon_news(self, limit=20):
        """A10: Pełnomocnik Rządu ds. Osób Niepełnosprawnych."""
        return self._get_portal_links(self.BON_URL, limit=limit)

    # --- A07: EUR-Lex (RSS) ---

    def get_eurlex_rss(self, days=7, rss_url=None, limit=20):
        cutoff = self._cutoff_date(days)
        xml_text = self._get_text(rss_url or self.EURLEX_RSS_URL)
        root = ET.fromstring(xml_text)

        items = []
        for item in root.findall(".//item"):
            pub_date_raw = (item.findtext("pubDate") or "").strip()
            if pub_date_raw:
                try:
                    pub_date = parsedate_to_datetime(pub_date_raw).strftime("%Y-%m-%d")
                    if pub_date < cutoff:
                        continue
                except (TypeError, ValueError):
                    pass

            items.append(
                {
                    "title": (item.findtext("title") or "").strip(),
                    "url": (item.findtext("link") or "").strip(),
                    "published": pub_date_raw,
                }
            )
            if len(items) >= limit:
                break
        return items

    # --- A11: Portal Danych Publicznych (dane.gov.pl) ---

    def get_dane_gov_datasets(self, query=None, days=None, limit=20):
        params = {"per_page": limit, "sort": "-modified"}
        if query:
            params["q"] = query
        data = self._get_json(f"{self.BASE_DANE_GOV_URL}/datasets", params=params)
        items = data.get("data", [])

        if days is not None:
            cutoff = self._cutoff_date(days)
            items = [
                item
                for item in items
                if item.get("attributes", {}).get("modified", "")[:10] >= cutoff
            ]
        return items


if __name__ == "__main__":
    gov_service = GovService()
    print(gov_service.get_eli_latest_acts(days=2, limit=5))
