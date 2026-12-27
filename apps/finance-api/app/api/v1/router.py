from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    dashboard,
    debts,
    documents,
    entries,
    health,
    reports,
    users,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(users.router)
api_router.include_router(documents.router)
api_router.include_router(entries.router)
api_router.include_router(debts.debts_router)
api_router.include_router(debts.spreadsheets_router)
api_router.include_router(dashboard.router)
api_router.include_router(reports.router)
