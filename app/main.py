from fastapi import FastAPI
from app.config import settings

app=FastAPI(
    title="Twiggy Genie"
)
@app.get("/health")
def health():
    return {"status": "ok"}