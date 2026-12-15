from pathlib import Path

from fastapi import APIRouter
from fundacjaautomatyzacja.services.gov_service import GovService
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter
from fundacjaautomatyzacja.services.state_store import SeenStateStore

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
KEYWORDS_PATH = DATA_DIR / "keywords.json"
SEEN_STATE_PATH = DATA_DIR / "seen_state.json"

router = APIRouter()


def _filter_items(items: list[dict], min_score: int) -> list[dict]:
    relevance_filter = RelevanceFilter(KEYWORDS_PATH)
    return relevance_filter.filter_items(items, min_score=min_score)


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


@router.get("/gov/eli/latest-acts")
def get_eli_latest_acts(days: int = 7, min_score: int = 4):
    service = GovService()
    items = service.get_eli_latest_acts(days=days)
    filtered = _filter_items(items["items"], min_score=min_score)
    for item in filtered:
        item["links"] = service.get_act_web_links(
            item["publisher"], item["year"], item["pos"]
        )
    return filtered


@router.get("/gov/sejm/prints")
def get_sejm_prints(days: int = 7, min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_sejm_prints(days=days), min_score=min_score)


@router.get("/gov/sejm/processes")
def get_sejm_processes(days: int = 7, passed_only: bool = False, min_score: int = 4):
    service = GovService()
    return _filter_items(
        service.get_sejm_processes(days=days, passed_only=passed_only),
        min_score=min_score,
    )


@router.get("/gov/rcl/projects")
def get_rcl_projects(min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_rcl_projects(), min_score=min_score)


@router.get("/gov/senat/prints")
def get_senat_prints(min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_senat_prints(), min_score=min_score)


@router.get("/gov/eurlex/rss")
def get_eurlex_rss(days: int = 7, rss_url: str | None = None, min_score: int = 4):
    service = GovService()
    return _filter_items(
        service.get_eurlex_rss(days=days, rss_url=rss_url),
        min_score=min_score,
    )


@router.get("/gov/rpo/news")
def get_rpo_news(min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_rpo_news(), min_score=min_score)


@router.get("/gov/rpp/news")
def get_rpp_news(page: int = 1, size: int = 20, min_score: int = 0):
    service = GovService()
    return _filter_items(
        service.get_rpp_news(page=page, size=size),
        min_score=min_score,
    )


@router.get("/gov/bon/news")
def get_bon_news(min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_bon_news(), min_score=min_score)


@router.get("/gov/rodzina/news")
def get_rodzina_news(min_score: int = 4):
    service = GovService()
    return _filter_items(service.get_rodzina_news(), min_score=min_score)


@router.get("/gov/zdrowie/news")
def get_zdrowie_news(page: int = 1, size: int = 20, min_score: int = 4):
    service = GovService()
    return _filter_items(
        service.get_zdrowie_news(page=page, size=size),
        min_score=min_score,
    )


@router.get("/gov/zdrowie/changes")
def get_zdrowie_changes(page: int = 1, size: int = 10):
    service = GovService()
    return service.check_zdrowie_changes(page=page, size=size)


@router.get("/gov/dane-gov/datasets")
def get_dane_gov_datasets(
    query: str | None = None,
    days: int | None = None,
    min_score: int = 4,
):
    service = GovService()
    return _filter_items(
        service.get_dane_gov_datasets(query=query, days=days),
        min_score=min_score,
    )


@router.get("/gov/digest")
def get_digest(
    days: int = 7,
    min_score: int = 4,
    only_new: bool = False,
    sources: str | None = None,
):
    service = GovService()
    selected_sources = (
        [s.strip() for s in sources.split(",") if s.strip()]
        if sources
        else None
    )
    collected = service.collect_news(days=days, sources=selected_sources)
    filtered = _filter_items(collected["items"], min_score=min_score)
    deduped = _deduplicate_items(filtered)

    if only_new:
        store = SeenStateStore(SEEN_STATE_PATH)
        deduped = store.filter_unseen(deduped, mark_seen=True)

    return {
        "count": len(deduped),
        "items": deduped,
        "errors": collected["errors"],
    }



@router.get("/gov/dane-gov/datasets")
def get_dane_gov_datasets(
    query: str | None = None,
    days: int | None = None,
    min_score: int = 4,
):
    service = GovService()
    return _filter_items(
        service.get_dane_gov_datasets(query=query, days=days),
        min_score=min_score,
    )


@router.get("/gov/digest")
def get_digest(
    days: int = 7,
    min_score: int = 4,
    only_new: bool = False,
    sources: str | None = None,
):
    service = GovService()
    selected_sources = (
        [s.strip() for s in sources.split(",") if s.strip()]
        if sources
        else None
    )
    collected = service.collect_news(days=days, sources=selected_sources)
    filtered = _filter_items(collected["items"], min_score=min_score)
    deduped = _deduplicate_items(filtered)

    if only_new:
        store = SeenStateStore(SEEN_STATE_PATH)
        deduped = store.filter_unseen(deduped, mark_seen=True)

    return {
        "count": len(deduped),
        "items": deduped,
        "errors": collected["errors"],
    }