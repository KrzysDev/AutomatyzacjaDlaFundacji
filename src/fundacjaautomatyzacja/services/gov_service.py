# Używane do śledzenia aktualności i zmian prawnych ze źródeł rządowych i UE (A01-A11)

import datetime
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

DEFAULT_DIGEST_SOURCES = (
    "eli",
    "sejm_prints",
    "sejm_processes",
    "rcl",
    "rpp",
    "rpo",
    "bon",
    "zdrowie",
    "rodzina",
    "eurlex",
    "senat",
)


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
        self.RPO_NEWS_URL = "https://brpo.gov.pl"
        self.RPP_URL = "https://www.gov.pl/web/rpp/aktualnosci"
        self.BON_URL = "https://niepelnosprawni.gov.pl"
        self.RODZINA_URL = "https://www.gov.pl/web/rodzina"

        self.HEADERS = {
            "User-Agent": "FundacjaAutomatyzacja/0.1",
        }

        # Monitorowanie strony MZ
        self.ZDROWIE_URL = "https://www.gov.pl/web/zdrowie/aktualnosci3"
        # Katalog danych można przenieść poza pakiet (np. wolumen w Dockerze) przez FUNDACJA_DATA_DIR.
        data_dir = Path(
            os.environ.get(
                "FUNDACJA_DATA_DIR",
                str(Path(__file__).resolve().parent.parent / "data"),
            )
        )
        self.STATE_PATH = data_dir / "zdrowie_state.json"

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

    @staticmethod
    def _extract_date_from_text(text: str) -> str:
        iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        if iso_match:
            return iso_match.group(1)
        pl_match = re.search(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", text)
        if pl_match:
            day, month, year = pl_match.groups()
            return f"{year}-{month}-{day}"
        return ""

    @staticmethod
    def _strip_chrome(html_text: str) -> BeautifulSoup:
        soup = BeautifulSoup(html_text, "html.parser")
        for tag in soup.select("header, nav, footer, script, style"):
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
        container_selectors: tuple[str, ...] = ("article", ".views-row", ".news-item", "tr", "li"),
        href_contains: str | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        soup = self._strip_chrome(html_text)
        root = soup.select_one("main, #content, .content") or soup
        items: list[dict] = []
        seen: set[str] = set()

        def add_entry(title: str, href: str, context_text: str = "", date_text: str = "") -> bool:
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                return False
            if href_contains and href_contains not in href:
                return False
            clean_title = " ".join(title.split())
            if len(clean_title) < 8:
                return False
            full_url = urljoin(base_url, href.strip())
            if full_url in seen:
                return False
            seen.add(full_url)
            date_val = date_text or self._extract_date_from_text(context_text)
            summary = " ".join(context_text.split())
            if summary == clean_title:
                summary = ""
            items.append(
                {
                    "source": source,
                    "title": clean_title,
                    "url": full_url,
                    "date": date_val,
                    "summary": summary,
                }
            )
            return limit is not None and len(items) >= limit

        for selector in container_selectors:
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

    # --- A05, A06, A08, A09, A10: Portale WWW bez API ---

    def get_rcl_projects(self, limit=None):
        """A05: Rządowe Centrum Legislacji."""
        html_text = self._get_text(self.RCL_URL)
        return self._extract_portal_entries(
            html_text,
            self.RCL_URL,
            source="rcl",
            container_selectors=("tr", "article", "li"),
            href_contains="/projekt/",
            limit=limit,
        )

    def get_senat_prints(self, limit=None):
        """A06: Senat RP (druki senackie)."""
        html_text = self._get_text(self.SENAT_URL)
        return self._extract_portal_entries(
            html_text,
            self.SENAT_URL,
            source="senat",
            container_selectors=("tr", "article", ".druk", "li"),
            href_contains="druk",
            limit=limit,
        )

    def get_rpo_news(self, limit=None):
        """A08: Rzecznik Praw Obywatelskich."""
        html_text = self._get_text(self.RPO_NEWS_URL)
        return self._extract_portal_entries(
            html_text,
            self.RPO_NEWS_URL,
            source="rpo",
            container_selectors=("article", ".views-row", ".news-item", "li"),
            limit=limit,
        )

    def get_rpp_news(self, page=1, size=20):
        """A09: Rzecznik Praw Pacjenta (szablon gov.pl)."""
        url = f"{self.RPP_URL}?page={page}&size={size}"
        items = self._extract_gov_pl_items(self._get_text(url), self.RPP_URL)
        return [
            {
                **it,
                "source": "rpp",
                "date": self._extract_date_from_text(it.get("date", "")) or it.get("date", ""),
            }
            for it in items
        ]

    def get_bon_news(self, limit=None):
        """A10: Pełnomocnik Rządu ds. Osób Niepełnosprawnych."""
        html_text = self._get_text(self.BON_URL)
        return self._extract_portal_entries(
            html_text,
            self.BON_URL,
            source="bon",
            container_selectors=("article", ".views-row", ".news-item", "tr", "li"),
            limit=limit,
        )

    def get_rodzina_news(self, limit=None):
        """A10: Ministerstwo Rodziny, Pracy i Polityki Społecznej (gov.pl/web/rodzina)."""
        html_text = self._get_text(self.RODZINA_URL)
        gov_items = self._extract_gov_pl_items(html_text, self.RODZINA_URL)
        if gov_items:
            items = [
                {
                    **it,
                    "source": "rodzina",
                    "date": self._extract_date_from_text(it.get("date", "")) or it.get("date", ""),
                }
                for it in gov_items
            ]
            return items[:limit] if limit is not None else items
        return self._extract_portal_entries(
            html_text,
            self.RODZINA_URL,
            source="rodzina",
            limit=limit,
        )

    def get_zdrowie_news(self, page=1, size=20):
        """Aktualności Ministerstwa Zdrowia (szablon gov.pl)."""
        url = f"{self.ZDROWIE_URL}?page={page}&size={size}"
        items = self._extract_gov_pl_items(self._get_text(url), self.ZDROWIE_URL)
        return [
            {
                **it,
                "source": "zdrowie",
                "date": self._extract_date_from_text(it.get("date", "")) or it.get("date", ""),
            }
            for it in items
        ]

    # --- A07: EUR-Lex (RSS) ---

    def get_eurlex_rss(self, days=7, rss_url=None, limit=None):
        cutoff = self._cutoff_date(days)
        xml_text = self._get_text(rss_url or self.EURLEX_RSS_URL)
        root = ET.fromstring(xml_text)

        items = []
        for item in root.findall(".//item"):
            pub_date_raw = (item.findtext("pubDate") or "").strip()
            pub_date = ""
            if pub_date_raw:
                try:
                    pub_date = parsedate_to_datetime(pub_date_raw).strftime("%Y-%m-%d")
                    if pub_date < cutoff:
                        continue
                except (TypeError, ValueError):
                    pass

            desc_raw = (item.findtext("description") or "").strip()
            summary = (
                BeautifulSoup(desc_raw, "html.parser").get_text(" ", strip=True)
                if desc_raw
                else ""
            )

            items.append(
                {
                    "source": "eurlex",
                    "title": (item.findtext("title") or "").strip(),
                    "url": (item.findtext("link") or "").strip(),
                    "date": pub_date,
                    "published": pub_date_raw,
                    "summary": summary,
                }
            )
            if limit is not None and len(items) >= limit:
                break
        return items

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
                    "id": ds_id,
                    "title": attrs.get("title", ""),
                    "url": url,
                    "date": (attrs.get("modified") or "")[:10],
                    "summary": attrs.get("notes") or "",
                }
            )
        return normalized

    # --- Agregator wszystkich źródeł ---

    def collect_news(self, days=7, sources=None):
        """Pobiera znormalizowane wpisy ze wszystkich wybranych źródeł z izolacją błędów."""
        selected = tuple(sources) if sources else DEFAULT_DIGEST_SOURCES

        def fetch_eli():
            raw = self.get_eli_latest_acts(days=days)["items"]
            out = []
            for act in raw:
                links = self.get_act_web_links(act["publisher"], act["year"], act["pos"])
                out.append(
                    {
                        **act,
                        "source": "eli",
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
            "rcl": self.get_rcl_projects,
            "senat": self.get_senat_prints,
            "rpo": self.get_rpo_news,
            "rpp": self.get_rpp_news,
            "bon": self.get_bon_news,
            "zdrowie": self.get_zdrowie_news,
            "rodzina": self.get_rodzina_news,
            "eurlex": lambda: self.get_eurlex_rss(days=days),
            "dane_gov": lambda: self.get_dane_gov_datasets(days=days),
        }

        items = []
        errors = {}
        for name in selected:
            fetcher = fetchers.get(name)
            if not fetcher:
                errors[name] = f"Nieznane źródło: {name}"
                continue
            try:
                items.extend(fetcher())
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
