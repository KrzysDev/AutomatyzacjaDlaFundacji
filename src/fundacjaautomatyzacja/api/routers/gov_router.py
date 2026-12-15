
from pathlib import Path

from fastapi import APIRouter
from fundacjaautomatyzacja.services.gov_service import GovService

KEYWORDS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "keywords.txt"

router = APIRouter()


def _load_keywords() -> set[str]:
    with open(KEYWORDS_PATH, "r", encoding="utf-8") as f:
        return {
            line.strip().casefold()
            for line in f
            if line.strip() and not line.lstrip().startswith("#")
        }


@router.get("/gov/eli/latest-acts")
def get_eli_latest_acts(days: int = 7):
    service = GovService()
    keywords = _load_keywords()
    items = service.get_eli_latest_acts(days=days)

    to_return = []
    for item in items["items"]:
        item_keywords = item.get("keywords", [])
        if isinstance(item_keywords, str):
            item_keywords = [item_keywords]
        if any(
            kw.strip().casefold() in keywords
            for kw in item_keywords
            if isinstance(kw, str)
        ):
            item["links"] = service.get_act_web_links(
                item["publisher"], item["year"], item["pos"]
            )
            to_return.append(item)

    return to_return


@router.get("/gov/zdrowie/changes")
def get_zdrowie_changes(page: int = 1, size: int = 10):
    service = GovService()
    return service.check_zdrowie_changes(page=page, size=size)