import asyncio
import html
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI

from fundacjaautomatyzacja.services.email_service import EmailService
from fundacjaautomatyzacja.services.gov_service import CATEGORY_LABELS, GovService
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter
from fundacjaautomatyzacja.services.state_store import SeenStateStore

# Katalog danych można przenieść poza pakiet (np. wolumen w Dockerze) przez FUNDACJA_DATA_DIR.
DATA_DIR = Path(
    os.environ.get(
        "FUNDACJA_DATA_DIR",
        str(Path(__file__).resolve().parent / "data"),
    )
)
KEYWORDS_PATH = DATA_DIR / "keywords.json"
SEEN_STATE_PATH = DATA_DIR / "seen_state.json"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# Co ile godzin wysyłać digest (domyślnie co 24 h). Zmiana: EMAIL_INTERVAL_HOURS=12 w .env.
EMAIL_INTERVAL_SECONDS = _env_float("EMAIL_INTERVAL_HOURS", 24) * 3600
# Okno czasowe zbieranych informacji (dni) i minimalny wynik trafności słów kluczowych.
DIGEST_DAYS = _env_int("DIGEST_DAYS", 7)
DIGEST_MIN_SCORE = _env_int("DIGEST_MIN_SCORE", 4)
# Opcjonalny filtr źródeł lub kategorii (np. "prawo,granty,badania" albo "pubmed,niw,pfron").
_DIGEST_SOURCES_RAW = os.environ.get("DIGEST_SOURCES", "").strip()
DIGEST_SOURCES: tuple[str, ...] | None = (
    tuple(s.strip() for s in _DIGEST_SOURCES_RAW.split(",") if s.strip())
    if _DIGEST_SOURCES_RAW
    else None
)
EMAIL_RECIPIENT = os.environ.get(
    "EMAIL_RECIPIENT", "krzysztof.sokolowski.biz@gmail.com"
)


def _deduplicate_items(items: list[dict]) -> list[dict]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique: list[dict] = []

    for item in items:
        url = (item.get("url") or "").strip()
        title = " ".join((item.get("title") or "").casefold().split())
        if url and url in seen_urls:
            continue
        if title and title in seen_titles:
            continue
        if url:
            seen_urls.add(url)
        if title:
            seen_titles.add(title)
        unique.append(item)

    return unique


def _collect_items(
    days: int,
    min_score: int,
    sources: tuple[str, ...] | list[str] | None = None,
) -> tuple[list[dict], dict]:
    """Zbiera informacje ze wszystkich źródeł, filtruje po słowach kluczowych i deduplikuje."""
    selected = sources if sources is not None else DIGEST_SOURCES
    service = GovService()
    collected = (
        service.collect_news(days=days, sources=selected)
        if selected
        else service.collect_news(days=days)
    )
    filtered = RelevanceFilter(KEYWORDS_PATH).filter_items(
        collected["items"], min_score=min_score
    )
    return _deduplicate_items(filtered), collected["errors"]


def collect_digest(
    days: int = DIGEST_DAYS,
    min_score: int = DIGEST_MIN_SCORE,
    only_new: bool = True,
    sources: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Aktualny digest: przefiltrowane nowości (opcjonalnie tylko nieodnotowane wcześniej)."""
    items, errors = _collect_items(days, min_score, sources=sources)
    if only_new:
        items = SeenStateStore(SEEN_STATE_PATH).filter_unseen(items, mark_seen=True)
    return {"count": len(items), "items": items, "errors": errors}


def _group_by_category(items: list[dict]) -> list[tuple[str, list[dict]]]:
    grouped: dict[str, list[dict]] = {}
    for item in items:
        cat = item.get("category") or "inne"
        grouped.setdefault(cat, []).append(item)

    ordered_keys = [k for k in CATEGORY_LABELS if k in grouped]
    for k in grouped:
        if k not in ordered_keys:
            ordered_keys.append(k)

    return [(CATEGORY_LABELS.get(k, "Inne"), grouped[k]) for k in ordered_keys]


def build_digest_text(items: list[dict], errors: dict | None = None) -> str:
    lines = [f"Znaleziono {len(items)} nowych pozycji:"]
    for label, section_items in _group_by_category(items):
        lines.append(f"\n== {label} ==")
        for item in section_items:
            date = item.get("date") or item.get("announcementDate") or ""
            lines.append(
                f"- {item.get('title', '')} ({item.get('source', '')} {date})\n"
                f"  {item.get('url', '')}"
            )
    if errors:
        lines.append("\nNie udało się pobrać:\n" + "\n".join(f"- {k}: {v}" for k, v in errors.items()))
    return "\n".join(lines)


def build_digest_html(items: list[dict], errors: dict | None = None) -> str:
    """HTML maila: lista nowych pozycji pogrupowana według kategorii z linkami."""
    sections_html = []
    for label, section_items in _group_by_category(items):
        entries = []
        for item in section_items:
            date = item.get("date") or item.get("announcementDate") or ""
            meta = " · ".join(
                part
                for part in (
                    item.get("source", ""),
                    date,
                    f"trafność: {item['relevance_score']}" if "relevance_score" in item else "",
                )
                if part
            )
            title = html.escape(item.get("title") or "(bez tytułu)")
            url = html.escape(item.get("url") or "#", quote=True)
            meta_html = f" <small>({html.escape(meta)})</small>" if meta else ""
            entries.append(f'<li><a href="{url}">{title}</a>{meta_html}</li>')
        sections_html.append(
            f"<h3>{html.escape(label)}</h3>\n  <ul>\n    {chr(10).join(entries)}\n  </ul>"
        )

    errors_html = ""
    if errors:
        error_items = "".join(
            f"<li>{html.escape(str(k))}: {html.escape(str(v))}</li>" for k, v in errors.items()
        )
        errors_html = f"<p>Nie udało się pobrać:</p><ul>{error_items}</ul>"

    return f"""<!DOCTYPE html>
<html lang="pl">
<body>
  <h2>Nowe informacje: zdrowie psychiczne, prawo, badania i granty</h2>
  <p>Znaleziono {len(items)} nowych pozycji:</p>
  {chr(10).join(sections_html)}
  {errors_html}
</body>
</html>"""


def send_digest_email() -> bool:
    """Wysyła HTML maila z nowymi pozycjami.

    Zwraca False, gdy nie ma nic nowego (wtedy mail nie jest wysyłany).
    Pozycje oznacza jako widziane dopiero po udanej wysyłce.
    """
    items, errors = _collect_items(DIGEST_DAYS, DIGEST_MIN_SCORE)
    store = SeenStateStore(SEEN_STATE_PATH)
    new_items = store.filter_unseen(items, mark_seen=False)
    if not new_items:
        print("[mail] brak nowych pozycji — nie wysyłam maila")
        return False

    EmailService().send_email(
        recipient=EMAIL_RECIPIENT,
        subject=f"Nowe informacje dla fundacji: {len(new_items)}",
        body=build_digest_text(new_items, errors),
        html_body=build_digest_html(new_items, errors),
    )
    store.filter_unseen(new_items, mark_seen=True)
    print(f"[mail] wysłano digest: {len(new_items)} pozycji do {EMAIL_RECIPIENT}")
    return True


async def _scheduler() -> None:
    """Pierwszy mail zaraz po starcie, potem co EMAIL_INTERVAL_SECONDS."""
    while True:
        try:
            # Blokujące requests/SMTP poza pętlą zdarzeń.
            await asyncio.to_thread(send_digest_email)
        except Exception as exc:
            print(f"[mail] wysyłka digestu nie powiodła się: {exc}")
        await asyncio.sleep(EMAIL_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_scheduler())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(lifespan=lifespan)


@app.get("/")
def root():
    return {"status": "ok"}
