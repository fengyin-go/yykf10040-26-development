"""缺证办理接口契约：统一用自由字典承载中文业务字段。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvidenceActionPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class EvidenceResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    receipt: dict[str, Any] | None = None
    items: list[dict[str, Any]] | None = None
