
from pathlib import Path

from fastapi import APIRouter
from fundacjaautomatyzacja.services.gov_service import GovService
from fundacjaautomatyzacja.services.relevance_filter import RelevanceFilter

KEYWORDS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "keywords.json"

router = APIRouter()


@router.get("/gov/eli/latest-acts")
def get_eli_latest_acts(days: int = 7, min_score: int = 4):
    service = GovService()
    relevance_filter = RelevanceFilter(KEYWORDS_PATH)
    items = service.get_eli_latest_acts(days=days)

    filtered = relevance_filter.filter_eli_items(items["items"], min_score=min_score)
    for item in filtered:
        item["links"] = service.get_act_web_links(
            item["publisher"], item["year"], item["pos"]
        )

    return filtered


@router.get("/gov/zdrowie/changes")
def get_zdrowie_changes(page: int = 1, size: int = 10):
    service = GovService()
    return service.check_zdrowie_changes(page=page, size=size)