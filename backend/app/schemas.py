"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class InboundCheckPayload(BaseModel):
    donation_id: int | None = None
    捐赠方: str
    品类: str
    单位: str = "箱"
    捐赠总数: int
    备注说明: str | None = None


class AllocationLine(BaseModel):
    station_id: int
    quantity: int


class ApproveAllocationPayload(BaseModel):
    lines: list[AllocationLine]


class ReceiptPayload(BaseModel):
    receipt_no: str
    slip_id: int
    received: int = 0
    rejected: int = 0
    reason: str | None = None


class UnsealPayload(BaseModel):
    handler: str
