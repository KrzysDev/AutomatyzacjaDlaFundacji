
from pathlib import Path

from fastapi import APIRouter
from fundacjaautomatyzacja.services.gov_service import GovService

KEYWORDS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "keywords.txt"

router = APIRouter()


@router.get("/gov/eli/latest-acts")
def get_eli_latest_acts(days: int = 7, limit: int = 10, offset: int = 0):    
    service = GovService()

    to_return = []

    with open(KEYWORDS_PATH, "r") as f:
        keywords = [line.strip() for line in f.readlines()]

        print(keywords)

        items = service.get_eli_latest_acts(days=days, limit=limit, offset=offset)

        for item in items["items"]:
            item_keywords = item.get("keywords", [])
            if isinstance(item_keywords, str):
                item_keywords = [item_keywords]
            if any(kw in keywords for kw in item_keywords):
                item["links"] = service.get_act_web_links(
                    item["publisher"], item["year"], item["pos"]
                )
                to_return.append(item)

    return to_return