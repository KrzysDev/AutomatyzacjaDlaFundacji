
from fastapi import APIRouter
from fundacjaautomatyzacja.services.gov_service import GovService



router = APIRouter()


@router.get("/gov/eli/latest-acts")
def get_eli_latest_acts(days: int = 7, limit: int = 10, offset: int = 0):    
    service = GovService()
    return service.get_eli_latest_acts(days=days, limit=limit, offset=offset)