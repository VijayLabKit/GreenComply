from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ORIGINS, LOOPBACK_ORIGIN_REGEX, SUPABASE_CONFIGURED
from app.routers import (
    admin, auth, company, dashboard, data_sources, documents, emissions, engine,
    reports, suppliers,
)

app = FastAPI(
    title="GreenComply API",
    description="Sustainability compliance-as-a-service backend for MSMEs (BRSR + CBAM).",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=LOOPBACK_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(company.router)
app.include_router(data_sources.router)
app.include_router(emissions.router)
app.include_router(reports.router)
app.include_router(suppliers.router)
app.include_router(dashboard.router)
app.include_router(documents.router)
app.include_router(engine.router)
app.include_router(admin.router)


@app.get("/")
def root():
    return {
        "service": "GreenComply API",
        "status": "ok",
        "database": "supabase" if SUPABASE_CONFIGURED else "demo (in-memory seed data)",
    }


@app.get("/health")
def health():
    return {"status": "ok"}
