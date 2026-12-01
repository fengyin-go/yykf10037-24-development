"""物资调配领域服务：通用骨架 + 社会捐赠召回实物的份额核对。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services import donation_recall


class MaterialAllocService(BaseModuleService):
    MODULE = "material_alloc"
    ENTITY = "调配单"
    OPERATION_TERM = "审批调配"
    LIST_FIELDS = ["物资名称", "调配数量", "来源站点", "目标地点", "调配时间", "接收单位", "调配状态", "备注说明"]
    REQUIRED_FIELDS = ["物资名称", "调配数量", "来源站点"]
    STATUS_ORDER = ["草稿", "待审批", "运输中", "已签收"]
    ACTION_RULES = {"审批调配": "运输中", "追加调拨": "待审批", "确认签收": "已签收"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        # 社会捐赠只能用确实收回的实物另行分配：签收环节硬核对可用份额。
        if action == "确认签收" and entry.get("来源类型") == "社会捐赠召回":
            share = donation_recall.available_share(entry.get("donation_id"))
            quantity = int(entry.get("调配数量", 0))
            if quantity > share["可用份额"]:
                return None, (
                    f"签收核对未通过：本单 {quantity}{entry.get('物资名称', '')} 超过可用份额 "
                    f"{share['可用份额']}（确实收回 {share['确实收回数量']}，"
                    f"已再分配 {share['已再分配数量']}），社会捐赠只能用确实收回的实物分配"
                )
            entry["份额核对"] = (
                f"签收核对通过：本单{quantity} ≤ 可用份额{share['可用份额']}"
            )
        return super().run_action(entry_id, action)
