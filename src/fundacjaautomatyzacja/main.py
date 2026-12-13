from fastapi import FastAPI

from fundacjaautomatyzacja.api.routers.gov_router import router as gov_router

app = FastAPI()
app.include_router(gov_router)

@app.get("/")
def root():
    return {"message": "Hello World"}