"""社会捐赠批量召回路由：分拨多选、召回交割单、逐车核实、签收相遇与再分配份额。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import donation_recall as recall

router = APIRouter(prefix="/api/donation-recall", tags=["社会捐赠召回"])


class RecallCreatePayload(BaseModel):
    allocation_ids: list[int] = Field(default_factory=list)
    batch_note: str | None = None
    remark: str | None = None


class VerifyPayload(BaseModel):
    allocation_id: int
    can_recall: bool = False
    verified_qty: int = 0
    verifier: str
    receipt_no: str | None = None
    note: str | None = None


class SuspendPayload(BaseModel):
    reason: str | None = None


class SignoffPayload(BaseModel):
    allocation_id: int
    receipt_no: str
    note: str | None = None


class ReallocationPayload(BaseModel):
    donation_id: int | None = None
    allocation_ids: list[int] = Field(default_factory=list)
    物资名称: str | None = None
    quantity: int
    目标地点: str
    接收单位: str | None = None


def _result(ok: bool, message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": ok, "message": message, **extra}


@router.get("/allocations")
def read_allocations(donation_id: int | None = None) -> dict[str, Any]:
    """分拨列表：未办（未签收）分拨供多选，已签收分拨展示但不可勾选。"""
    items = recall.list_allocations(donation_id)
    return {"items": items, "total": len(items)}


@router.get("/orders")
def read_orders() -> dict[str, Any]:
    """召回交割单列表，供社会捐赠列表页重开原交割单。"""
    items = recall.list_orders()
    return {"items": items, "total": len(items)}


@router.get("/orders/{order_id}")
def read_order(order_id: int) -> dict[str, Any]:
    order = recall.get_order(order_id)
    if order is None:
        return _result(False, f"交割单 {order_id} 不存在")
    return {"ok": True, "order": order, "events": recall.events_of(order_id=order_id)}


@router.post("/orders")
def create_order(payload: RecallCreatePayload) -> dict[str, Any]:
    """多选未办分拨批量召回，出具召回交割单。"""
    order, message = recall.create_recall_order(payload.model_dump())
    return _result(order is not None, message, order=order)


@router.post("/orders/{order_id}/verify")
def verify_order_line(order_id: int, payload: VerifyPayload) -> dict[str, Any]:
    """库房/收货点逐车核实实际交接，逐条分清能否召回。"""
    order, message = recall.verify_line(order_id, payload.model_dump())
    return _result(order is not None, message, order=order)


@router.post("/orders/{order_id}/suspend")
def suspend_order(order_id: int, payload: SuspendPayload) -> dict[str, Any]:
    """批量办理中断，逐车结果保留在原交割单上。"""
    order, message = recall.suspend_order(order_id, payload.reason)
    return _result(order is not None, message, order=order)


@router.post("/orders/{order_id}/resume")
def resume_order(order_id: int) -> dict[str, Any]:
    """中断后恢复，原交割单逐车办理结果可继续核对。"""
    order, message = recall.resume_order(order_id)
    return _result(order is not None, message, order=order)


@router.post("/signoff")
def register_signoff(payload: SignoffPayload) -> dict[str, Any]:
    """补来学校签收凭据时登记有效签收；与召回相遇自动撤销可重新分配数量。"""
    order, message = recall.register_signoff(payload.model_dump())
    return _result(True, message, order=order)


@router.get("/allocations/{allocation_id}/events")
def read_allocation_events(allocation_id: int) -> dict[str, Any]:
    """按分拨回查召回与签收相遇的完整结果。"""
    events = recall.events_of(allocation_id=allocation_id)
    return {"items": events, "total": len(events)}


@router.get("/available-share")
def read_available_share(donation_id: int | None = None) -> dict[str, Any]:
    """物资调配确认签收前核对：确实收回数量中尚有多少可重新分配。"""
    return recall.available_share(donation_id)


@router.post("/reallocations")
def create_reallocation(payload: ReallocationPayload) -> dict[str, Any]:
    """把库房确实收回的实物另行分给安置点等单位。"""
    entry, message = recall.create_reallocation(payload.model_dump())
    return _result(entry is not None, message, entry=entry)
