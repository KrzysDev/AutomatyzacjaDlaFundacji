from contextlib import asynccontextmanager

from fastapi import FastAPI

from fundacjaautomatyzacja.api.routers.gov_router import router as gov_router
from fundacjaautomatyzacja.services.gov_service import GovService


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Setup przy starcie serwera: pobiera stronę MZ, wylicza hash i zapisuje stan."""
    service = GovService()
    try:
        service.check_zdrowie_changes()
    except Exception as exc:
        print(f"[gov] inicjalizacja stanu MZ nie powiodła się: {exc}")
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(gov_router)


@app.get("/")
def root():
    return {"message": "Hello World"}
