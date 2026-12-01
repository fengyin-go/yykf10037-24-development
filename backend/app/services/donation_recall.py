"""社会捐赠分拨批量召回领域服务。

业务规则（见需求叙述）：
- 同一捐赠批次下可多选「未办分拨」（未签收）批量召回，并出具召回交割单；
- 已签收分拨保留原去向和签收凭据，不允许召回；未签收分拨逐条核实能否召回；
- 同一分项不能既有有效签收又被确认可重新分配，召回与签收相遇的结果写入事件流水可回查；
- 批量办理可中断/恢复，恢复后原交割单的逐车办理结果仍可继续核对；
- 库房实物即使补过多次收回手续，可重新分配数量只入账一次（按分拨数量封顶）；
- 物资调配只能使用确实收回（交割单办结后）的实物另行分配，签收时核对可用份额。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

ALLOC_TABLE = "donation_allocation"
ORDER_TABLE = "donation_recall_order"
EVENT_TABLE = "donation_recall_event"

# 交割单状态
ORDER_DRAFT = "办理中"
ORDER_SUSPENDED = "已中断"
ORDER_DONE = "已办结"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _next_id(table: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(table)), default=0) + 1


def _find_allocation(allocation_id: int) -> dict[str, Any] | None:
    return store.find(ALLOC_TABLE, allocation_id)


def _find_order(order_id: int) -> dict[str, Any] | None:
    return store.find(ORDER_TABLE, order_id)


def _line_of(order: dict[str, Any], allocation_id: int) -> dict[str, Any] | None:
    for line in order.get("分拨结果", []):
        if int(line.get("分拨id", 0)) == allocation_id:
            return line
    return None


def _add_event(
    event_type: str,
    *,
    order_id: int | None,
    allocation_id: int | None,
    action: str,
    quantity: int,
    note: str,
) -> None:
    """召回/签收相遇的每一步都落事件流水，保证结果可回查。"""
    store.rows(EVENT_TABLE).append({
        "id": _next_id(EVENT_TABLE),
        "时间": _now(),
        "类型": event_type,
        "交割单id": order_id,
        "分拨id": allocation_id,
        "动作": action,
        "数量": quantity,
        "说明": note,
    })


def _snapshot_line(alloc: dict[str, Any]) -> dict[str, Any]:
    """新建交割单时按分拨原单生成逐车行，初始结论一律「待核实」。"""
    return {
        "分拨id": alloc["id"],
        "分拨编号": alloc.get("分拨编号"),
        "车辆": alloc.get("车辆"),
        "分拨数量": alloc.get("分拨数量"),
        "初始结论": "待核实",
        "办理结果": "待核实",
        "核实方": None,
        "核实数量": None,
        "收回数量": 0,
        "签收凭据": None,
        "是否可召回": None,
        "已办结": False,
        "备注": None,
    }


def _refresh_order_status(order: dict[str, Any]) -> None:
    lines = order.get("分拨结果", [])
    if lines and all(line.get("已办结") for line in lines):
        order["状态"] = ORDER_DONE
    elif order.get("状态") == ORDER_SUSPENDED:
        # 中断态保持，直到显式恢复
        return
    else:
        order["状态"] = ORDER_DRAFT
    order["更新时间"] = _now()


def list_allocations(donation_id: int | None = None) -> list[dict[str, Any]]:
    """列出分拨，可按捐赠批次过滤；附带当前所在交割单状态。"""
    rows = store.rows(ALLOC_TABLE)
    if donation_id is not None:
        rows = [row for row in rows if int(row.get("donation_id", 0)) == donation_id]
    result = []
    for row in rows:
        item = dict(row)
        order_id = row.get("active_recall_id")
        if order_id:
            order = _find_order(int(order_id))
            item["交割单编号"] = order.get("交割单编号") if order else None
            item["交割单状态"] = order.get("状态") if order else None
        else:
            item["交割单编号"] = None
            item["交割单状态"] = None
        result.append(item)
    return result


def list_orders() -> list[dict[str, Any]]:
    """召回交割单列表（社会捐赠列表页据此重开原交割单）。"""
    orders = list(store.rows(ORDER_TABLE))
    orders.sort(key=lambda row: int(row.get("id", 0)), reverse=True)
    return orders


def get_order(order_id: int) -> dict[str, Any] | None:
    return _find_order(order_id)


def events_of(order_id: int | None = None, allocation_id: int | None = None) -> list[dict[str, Any]]:
    """事件流水查询：交割单维度或分拨维度均可回查。"""
    events = store.rows(EVENT_TABLE)
    if order_id is not None:
        events = [event for event in events if event.get("交割单id") == order_id]
    if allocation_id is not None:
        events = [event for event in events if event.get("分拨id") == allocation_id]
    return events


def create_recall_order(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """多选未办分拨批量召回，出具一张召回交割单。

    只接受未签收、未被其他在办交割单占用的分拨；已签收分拨直接拒绝，
    保证同一分项不会被重复纳入召回。
    """
    allocation_ids = payload.get("allocation_ids") or []
    if not isinstance(allocation_ids, list) or not allocation_ids:
        return None, "请至少勾选一条未办分拨"

    seen: set[int] = set()
    chosen: list[dict[str, Any]] = []
    for raw_id in allocation_ids:
        try:
            allocation_id = int(raw_id)
        except (TypeError, ValueError):
            return None, f"分拨标识非法：{raw_id}"
        if allocation_id in seen:
            continue
        seen.add(allocation_id)
        alloc = _find_allocation(allocation_id)
        if alloc is None:
            return None, f"分拨 {allocation_id} 不存在或已归档"
        if alloc.get("有效签收") or alloc.get("签收状态") == "已签收":
            return None, f"{alloc.get('车辆')}分拨已签收，保留原去向与签收凭据，不能召回"
        active_id = alloc.get("active_recall_id")
        if active_id:
            active_order = _find_order(int(active_id))
            state = active_order.get("状态") if active_order else "未知"
            return None, (
                f"{alloc.get('车辆')}分拨已在交割单 {active_order.get('交割单编号') if active_order else active_id}"
                f"（{state}）中，请重开原交割单继续核对，不能重复建单"
            )
        chosen.append(alloc)

    donation_id = chosen[0].get("donation_id")
    if any(alloc.get("donation_id") != donation_id for alloc in chosen):
        return None, "同一交割单只能勾选同一捐赠批次的分拨"

    order_id = _next_id(ORDER_TABLE)
    order_no = f"HG-{datetime.now().strftime('%Y%m%d')}-{order_id:02d}"
    order = {
        "id": order_id,
        "donation_id": donation_id,
        "交割单编号": order_no,
        "批次说明": str(payload.get("batch_note") or "整组选中分拨批量召回"),
        "状态": ORDER_DRAFT,
        "创建时间": _now(),
        "更新时间": _now(),
        "中断原因": None,
        "分拨结果": [_snapshot_line(alloc) for alloc in chosen],
        "备注说明": payload.get("remark"),
    }
    store.rows(ORDER_TABLE).append(order)

    for alloc in chosen:
        alloc["active_recall_id"] = order_id
    _add_event(
        "交割单创建", order_id=order_id, allocation_id=None,
        action="批量召回建单", quantity=len(chosen),
        note=f"勾选{len(chosen)}条未办分拨：" + "、".join(str(a.get("车辆")) for a in chosen),
    )
    return order, f"召回交割单 {order_no} 已出具，含 {len(chosen)} 条分拨待逐车核实"


def verify_line(order_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """库房/收货点逐车核实实际交接，登记本条分拨能否召回及实物数量。

    已有效签收的分拨只能登记为不可召回；可召回数量受分拨数量封顶，
    分拨在历史中断单里补过的收回数量直接沿用，不会重复入账。
    """
    order = _find_order(order_id)
    if order is None:
        return None, f"交割单 {order_id} 不存在"
    if order.get("状态") == ORDER_SUSPENDED:
        return None, "交割单已中断，请先恢复办理再核实"

    allocation_id = payload.get("allocation_id")
    alloc = _find_allocation(int(allocation_id)) if allocation_id is not None else None
    line = _line_of(order, int(allocation_id)) if alloc is not None else None
    if line is None:
        return None, "该分拨不在本交割单内"

    # 召回与签收相遇：核实期间补来有效签收，以凭据为准，强制按不可召回处理。
    if alloc.get("有效签收"):
        line["办理结果"] = "签收在先不可召回"
        line["是否可召回"] = False
        line["核实数量"] = 0
        line["收回数量"] = 0
        line["签收凭据"] = payload.get("receipt_no") or alloc.get("回执状态")
        line["核实方"] = payload.get("verifier") or line.get("核实方")
        line["已办结"] = True
        line["备注"] = "核实期间补来有效签收，保留原去向，本单不计可重新分配数量"
        alloc["可召回"] = False
        _add_event(
            "签收相遇", order_id=order_id, allocation_id=alloc["id"],
            action="核实遇签收，改判不可召回", quantity=0,
            note=line["备注"],
        )
        _refresh_order_status(order)
        return order, f"{alloc.get('车辆')}已有有效签收，本单保留原去向不计召回"

    try:
        verified_qty = int(payload.get("verified_qty"))
    except (TypeError, ValueError):
        return None, "核实数量必须是整数"
    allocated_qty = int(alloc.get("分拨数量", 0))
    if verified_qty < 0 or verified_qty > allocated_qty:
        return None, f"核实数量须在 0~{allocated_qty} 之间（按分拨原单封顶）"

    can_recall = bool(payload.get("can_recall"))
    verifier = str(payload.get("verifier") or "").strip()
    if not verifier:
        return None, "请填写核实方（库房或收货点）"

    line["核实方"] = verifier
    line["核实数量"] = verified_qty
    line["签收凭据"] = payload.get("receipt_no")
    line["备注"] = payload.get("note")
    line["已办结"] = True

    if not can_recall or verified_qty == 0:
        line["办理结果"] = "不可召回"
        line["是否可召回"] = False
        line["收回数量"] = 0
        _add_event(
            "逐车核实", order_id=order_id, allocation_id=alloc["id"],
            action=f"{verifier}核实不可召回", quantity=0,
            note=payload.get("note") or "实物已交接或无法收回",
        )
    else:
        line["办理结果"] = "已确认可召回"
        line["是否可召回"] = True
        # 沿用该分拨既往已收回数量（含中断单补过的手续），只增不减、封顶一次。
        already = int(alloc.get("已收回数量", 0))
        take_back = max(already, verified_qty)
        line["收回数量"] = take_back
        alloc["已收回数量"] = take_back
        alloc["可召回"] = True
        _add_event(
            "逐车核实", order_id=order_id, allocation_id=alloc["id"],
            action=f"{verifier}核实可召回", quantity=verified_qty,
            note=payload.get("note") or f"确认实物可收回 {verified_qty}{alloc.get('单位', '')}",
        )

    _refresh_order_status(order)
    if order.get("状态") == ORDER_DONE:
        _add_event(
            "交割单办结", order_id=order_id, allocation_id=None,
            action="全部逐车核实完成，交割单办结",
            quantity=recovered_quantity(),
            note="办结后确认收回的实物才进入可重新分配份额",
        )
    return order, f"{alloc.get('车辆')}分拨核实完成：{line['办理结果']}"


def suspend_order(order_id: int, reason: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """批量办理中断：保留逐车结果，恢复后继续核对。"""
    order = _find_order(order_id)
    if order is None:
        return None, f"交割单 {order_id} 不存在"
    if order.get("状态") == ORDER_DONE:
        return None, "交割单已办结，无需中断"
    order["状态"] = ORDER_SUSPENDED
    order["中断原因"] = reason or "批量办理中断"
    order["更新时间"] = _now()
    _add_event(
        "交割单中断", order_id=order_id, allocation_id=None,
        action="批量办理中断", quantity=0, note=order["中断原因"],
    )
    return order, f"交割单 {order.get('交割单编号')} 已中断，逐车结果已保留"


def resume_order(order_id: int) -> tuple[dict[str, Any] | None, str]:
    """恢复办理：原交割单上的逐车办理结果原样可继续核对。"""
    order = _find_order(order_id)
    if order is None:
        return None, f"交割单 {order_id} 不存在"
    if order.get("状态") != ORDER_SUSPENDED:
        return None, "仅中断状态的交割单可以恢复"
    order["状态"] = ORDER_DONE if all(
        line.get("已办结") for line in order.get("分拨结果", [])
    ) else ORDER_DRAFT
    order["中断原因"] = None
    order["更新时间"] = _now()
    _add_event(
        "交割单恢复", order_id=order_id, allocation_id=None,
        action="恢复办理", quantity=0,
        note="原逐车办理结果保留，可继续核对未办分拨",
    )
    return order, f"交割单 {order.get('交割单编号')} 已恢复办理"


def register_signoff(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """学校等单位补来签收回执时登记有效签收。

    若该分拨曾被某交割单确认可召回，签收相遇后撤销其可重新分配份额，
    保证「同一分项不能既有有效签收又被确认可重新分配」，全过程留痕可回查。
    """
    allocation_id = payload.get("allocation_id")
    alloc = _find_allocation(int(allocation_id)) if allocation_id is not None else None
    if alloc is None:
        return None, f"分拨 {allocation_id} 不存在"
    receipt_no = str(payload.get("receipt_no") or "").strip()
    if not receipt_no:
        return None, "请填写学校留存的签收收据编号"

    if alloc.get("有效签收"):
        return None, "该分拨已登记有效签收，不能重复登记"

    alloc["有效签收"] = True
    alloc["签收状态"] = "已签收"
    alloc["回执状态"] = f"回执已到（{receipt_no}）"
    alloc["可召回"] = False

    note = f"补来签收凭据 {receipt_no}，保留原去向：{alloc.get('接收单位')}"
    order_id = alloc.get("active_recall_id")
    conflicted = False
    if order_id:
        order = _find_order(int(order_id))
        line = _line_of(order, alloc["id"]) if order else None
        if line is not None:
            line["签收凭据"] = receipt_no
            if line.get("是否可召回"):
                conflicted = True
                line["办理结果"] = "签收在先不可召回"
                line["是否可召回"] = False
                line["收回数量"] = 0
                line["已办结"] = True
                line["备注"] = "签收凭据补达，撤销此前可召回结论，不计可重新分配数量"
            # 分拨上的已收回数量同步撤销，确保可用份额不重复计入。
            alloc["已收回数量"] = 0
            if order:
                _refresh_order_status(order)
    _add_event(
        "签收登记", order_id=int(order_id) if order_id else None,
        allocation_id=alloc["id"], action="登记有效签收",
        quantity=0,
        note=note + ("；与召回结论相遇，已撤销可重新分配数量" if conflicted else ""),
    )
    message = f"{alloc.get('车辆')}签收已登记，原去向与凭据保留"
    if conflicted:
        message += "；该分拨此前的可召回结论已撤销，可用份额已扣回"
    return _find_order(int(order_id)) if order_id else None, message


def recovered_quantity(donation_id: int | None = None) -> int:
    """确实收回、可用于另行分配的实物总量。

    口径（与「物资调配接到召回交割单后核对」一致）：
    - 分拨未被有效签收；
    - 所在交割单已办结（办理中/已中断的逐车结果先挂账，不提前进入份额）；
    - 每条分拨按分拨数量封顶，库房补过多次手续也只入一次账。
    """
    total = 0
    for alloc in store.rows(ALLOC_TABLE):
        if donation_id is not None and alloc.get("donation_id") != donation_id:
            continue
        if alloc.get("有效签收"):
            continue
        order_id = alloc.get("active_recall_id")
        if not order_id:
            continue
        order = _find_order(int(order_id))
        if order is None or order.get("状态") != ORDER_DONE:
            continue
        qty = int(alloc.get("已收回数量", 0))
        total += min(qty, int(alloc.get("分拨数量", 0)))
    return total


def available_share(donation_id: int | None = None) -> dict[str, Any]:
    """物资调配确认签收时核对的可用份额。

    已再分配只统计「已签收」的再分配调配单：草稿/运输中的单据尚未实际交付，
    不提前占用份额；签收环节按累计签收量与确实收回量硬核对。
    """
    recovered = recovered_quantity(donation_id)
    reallocated = 0
    for alloc in store.rows("material_alloc"):
        if alloc.get("来源类型") != "社会捐赠召回":
            continue
        if donation_id is not None and alloc.get("donation_id") != donation_id:
            continue
        if alloc.get("status") == "已签收":
            reallocated += int(alloc.get("调配数量", 0))
    return {
        "donation_id": donation_id,
        "确实收回数量": recovered,
        "已再分配数量": reallocated,
        "可用份额": max(0, recovered - reallocated),
    }


def create_reallocation(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """把确实收回的实物另行分配（生成物资调配草稿单）。

    创建时先做一次份额提示（软校验），最终在物资调配确认签收时硬核对。
    """
    allocation_ids = payload.get("allocation_ids") or []
    donation_id = payload.get("donation_id")
    try:
        quantity = int(payload.get("quantity"))
    except (TypeError, ValueError):
        return None, "调配数量必须是整数"
    if quantity <= 0:
        return None, "调配数量必须大于0"
    target = str(payload.get("目标地点") or "").strip()
    if not target:
        return None, "请填写再分配目标地点"

    share = available_share(int(donation_id) if donation_id is not None else None)
    if quantity > share["可用份额"]:
        return None, (
            f"超过可用份额：申请 {quantity}，当前确实收回可用仅 {share['可用份额']}"
            f"（已收回 {share['确实收回数量']}，已再分配 {share['已再分配数量']}）"
        )

    rows = store.rows("material_alloc")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    entry = {
        "id": new_id,
        "status": "待审批",
        "pending": True,
        "abnormal": False,
        "disaster_event_id": 1,
        "来源类型": "社会捐赠召回",
        "donation_id": donation_id,
        "召回分拨ids": list(allocation_ids),
        "物资名称": str(payload.get("物资名称") or "饮用水"),
        "调配数量": quantity,
        "来源站点": "社会捐赠召回实物池",
        "目标地点": target,
        "调配时间": _now(),
        "接收单位": str(payload.get("接收单位") or target),
        "调配状态": "待审批",
        "备注说明": f"使用社会捐赠确实收回的实物另行分配，签收时核对可用份额（当前 {share['可用份额']}）",
    }
    rows.append(entry)
    _add_event(
        "再分配建单", order_id=None, allocation_id=None,
        action="召回实物另行分配", quantity=quantity,
        note=f"生成物资调配单 {new_id}，目标：{target}",
    )
    return entry, f"再分配调配单 {new_id} 已生成（待审批），可用份额剩余 {share['可用份额'] - quantity}"
