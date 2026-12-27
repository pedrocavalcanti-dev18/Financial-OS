from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: object | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class MessageResponse(BaseModel):
    ok: bool = True
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    timestamp: datetime
    service: str
    version: str
    services: dict[str, Literal["ok", "down"]]
    database_schema: str
    schema_ready: bool
