"""入站核定路由：社会捐赠实物的入站分配联、到站回执、退回与拆箱同意。

与通用资源路由分开，承载带业务负载的专用动作；业务判断全部在
app/services/inbound.py 内完成，路由层只负责协议转换。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.schemas import (
    ActionResult,
    ApproveAllocationPayload,
    InboundCheckPayload,
    ReceiptPayload,
    UnsealPayload,
)
from app.services.inbound import InboundError, inbound_service

router = APIRouter(prefix="/api/inbound", tags=["入站核定"])


def _failure(error: InboundError) -> ActionResult:
    return ActionResult(ok=False, message=error.detail)


@router.get("/checks")
def list_checks() -> dict[str, Any]:
    return {"items": inbound_service.list_checks(),
            "total": len(inbound_service.list_checks())}


@router.post("/checks", response_model=ActionResult)
def create_check(payload: InboundCheckPayload) -> ActionResult:
    try:
        check = inbound_service.create_check(payload.model_dump())
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message="入站核定单已创建", entry=check)


@router.get("/checks/{check_id}")
def get_check(check_id: int) -> dict[str, Any]:
    try:
        return inbound_service.get_check(check_id)
    except InboundError:
        return {"ok": False, "message": f"入站核定单 {check_id} 不存在或已归档"}


@router.post("/checks/{check_id}/allocation", response_model=ActionResult)
def approve_allocation(check_id: int, payload: ApproveAllocationPayload) -> ActionResult:
    lines = [line.model_dump() for line in payload.lines]
    try:
        result = inbound_service.approve_allocation(check_id, lines)
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.post("/checks/{check_id}/receipts", response_model=ActionResult)
def submit_receipt(check_id: int, payload: ReceiptPayload) -> ActionResult:
    try:
        result = inbound_service.submit_receipt(
            check_id,
            payload.slip_id,
            payload.receipt_no,
            payload.received,
            payload.rejected,
            payload.reason or "",
        )
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.post("/returns/{note_id}/confirm", response_model=ActionResult)
def confirm_return(note_id: int) -> ActionResult:
    try:
        result = inbound_service.confirm_return(note_id)
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.post("/checks/{check_id}/unseal", response_model=ActionResult)
def save_unseal(check_id: int, payload: UnsealPayload) -> ActionResult:
    try:
        result = inbound_service.save_unseal_agreement(check_id, payload.handler)
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.post("/checks/{check_id}/unseal/withdraw", response_model=ActionResult)
def withdraw_unseal(check_id: int) -> ActionResult:
    try:
        result = inbound_service.withdraw_unseal(check_id)
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.post("/checks/{check_id}/settle", response_model=ActionResult)
def settle(check_id: int) -> ActionResult:
    try:
        result = inbound_service.settle(check_id)
    except InboundError as error:
        return _failure(error)
    return ActionResult(ok=True, message=result["message"], entry=result["check"])


@router.get("/stations")
def station_capacities() -> dict[str, Any]:
    return {"items": inbound_service.list_station_capacities()}
