"""社会捐赠批量召回端到端测试。

覆盖需求叙述的完整链路：
- 多选未办分拨批量召回、出具召回交割单；
- 已签收分拨保留原去向不可召回，未签收分拨逐条核实；
- 召回与签收相遇时撤销可重新分配数量，事件流水可回查；
- 中断/恢复后原交割单逐车结果可继续核对；
- 库房补过手续的十箱只入一次可重新分配数量；
- 物资调配签收时硬核对可用份额，社会捐赠只能用确实收回的实物再分配。
"""
from __future__ import annotations

import unittest

from app.services import donation_recall as recall
from app.services.material_alloc import MaterialAllocService
from app.store import Store, store

ALLOC = "donation_allocation"
ORDER = "donation_recall_order"
EVENT_TABLE = "donation_recall_event"


def alloc(allocation_id: int) -> dict:
    return store.find(ALLOC, allocation_id)


class TestSeedScenario(unittest.TestCase):
    """种子数据：水厂饮用水批次三车在途 + 一车已签收，旧交割单中断。"""

    def test_seed_allocations_and_interrupted_order(self):
        # 用全新仓库实例校验种子，不依赖其他测试对全局 store 的改写
        fresh = Store()
        rows = fresh.rows(ALLOC)
        self.assertEqual(len(rows), 4)
        by_vehicle = {row["车辆"]: row for row in rows}
        self.assertEqual(by_vehicle["甲车"]["分拨数量"], 20)
        self.assertEqual(by_vehicle["乙车"]["分拨数量"], 15)
        self.assertEqual(by_vehicle["丙车"]["分拨数量"], 10)
        # 丁车已有效签收，不在可召回范围
        self.assertTrue(by_vehicle["丁车"]["有效签收"])
        self.assertFalse(by_vehicle["丁车"]["可召回"])
        # 丙车在中断旧单里已补过一次收回手续
        self.assertEqual(by_vehicle["丙车"]["active_recall_id"], 1)
        self.assertEqual(by_vehicle["丙车"]["已收回数量"], 10)
        order = fresh.find(ORDER, 1)
        self.assertEqual(order["状态"], "已中断")
        self.assertEqual(order["分拨结果"][0]["车辆"], "丙车")
        # 内部表不计入业务模块清单（仍为20个模块）
        self.assertEqual(len(fresh.module_names()), 20)


class TestRecallEndToEnd(unittest.TestCase):
    """按值班员办理顺序走完整条召回链路。"""

    def test_full_recall_workflow(self):
        # 1. 恢复中断的旧交割单：丙车一条已办结，整单自动办结，十箱进入收回池
        order, msg = recall.resume_order(1)
        self.assertIsNotNone(order, msg)
        self.assertEqual(order["状态"], "已办结")
        self.assertEqual(recall.recovered_quantity(), 10)
        # 重复恢复应被拒绝
        again, _ = recall.resume_order(1)
        self.assertIsNone(again)

        # 2. 已签收的丁车不能纳入召回
        bad, msg = recall.create_recall_order({"allocation_ids": [4]})
        self.assertIsNone(bad)
        self.assertIn("已签收", msg)

        # 3. 勾选甲、乙两份未办分拨批量召回，出具新交割单
        order2, msg = recall.create_recall_order({"allocation_ids": [1, 2]})
        self.assertIsNotNone(order2, msg)
        self.assertEqual(len(order2["分拨结果"]), 2)
        self.assertTrue(all(line["办理结果"] == "待核实" for line in order2["分拨结果"]))
        self.assertEqual(alloc(1)["active_recall_id"], order2["id"])
        self.assertEqual(alloc(2)["active_recall_id"], order2["id"])

        # 4. 重复建单占用同一分拨应被拒绝，提示重开原交割单
        dup, msg = recall.create_recall_order({"allocation_ids": [1]})
        self.assertIsNone(dup)
        self.assertIn("重开原交割单", msg)

        # 5. 中断后核实应被拒绝；逐车结果在恢复后原样可核对
        suspended, _ = recall.suspend_order(order2["id"], reason="交班暂停")
        self.assertEqual(suspended["状态"], "已中断")
        none_result, msg = recall.verify_line(order2["id"], {
            "allocation_id": 1, "can_recall": True, "verified_qty": 20, "verifier": "学校",
        })
        self.assertIsNone(none_result)
        self.assertIn("中断", msg)
        resumed, _ = recall.resume_order(order2["id"])
        self.assertEqual(resumed["状态"], "办理中")
        self.assertEqual(resumed["分拨结果"][0]["办理结果"], "待核实")

        # 6. 学校核实甲车二十箱可召回（回执迟到但学校同意退回）
        _, msg = recall.verify_line(order2["id"], {
            "allocation_id": 1, "can_recall": True, "verified_qty": 20, "verifier": "学校",
        })
        self.assertIn("甲车", msg)
        # 数量越界必须拒绝（按分拨原单封顶）
        bad_qty, msg = recall.verify_line(order2["id"], {
            "allocation_id": 2, "can_recall": True, "verified_qty": 99, "verifier": "收货点",
        })
        self.assertIsNone(bad_qty)
        self.assertIn("封顶", msg)

        # 7. 收货点核实乙车十五箱可召回，整单办结，收回池=10+20+15=45
        _, msg = recall.verify_line(order2["id"], {
            "allocation_id": 2, "can_recall": True, "verified_qty": 15, "verifier": "收货点",
        })
        self.assertEqual(store.find(ORDER, order2["id"])["状态"], "已办结")
        self.assertEqual(recall.recovered_quantity(), 45)

        # 8. 甲车签收回执补达：召回与签收相遇，撤销可重新分配数量
        _, msg = recall.register_signoff({
            "allocation_id": 1, "receipt_no": "SZ-SCHOOL-20260902-07",
        })
        self.assertIn("撤销", msg)
        self.assertTrue(alloc(1)["有效签收"])
        self.assertFalse(alloc(1)["可召回"])
        self.assertEqual(alloc(1)["已收回数量"], 0)
        # 同一分项不能既有有效签收又被确认可重新分配
        self.assertEqual(recall.recovered_quantity(), 25)  # 只剩丙10 + 乙15
        # 相遇结果可回查：甲车流水同时留有召回核实与签收撤销
        events = recall.events_of(allocation_id=1)
        kinds = [event["类型"] for event in events]
        self.assertIn("逐车核实", kinds)
        self.assertIn("签收登记", kinds)
        self.assertTrue(any("撤销" in event["说明"] for event in events))
        # 重复签收登记应拒绝
        again, msg = recall.register_signoff(
            {"allocation_id": 1, "receipt_no": "SZ-DUP"})
        self.assertIsNone(again)
        self.assertIn("重复登记", msg)

        # 9. 丙车十箱只入一次账：已办结交割单占用，无法再次纳入召回
        locked, msg = recall.create_recall_order({"allocation_ids": [3]})
        self.assertIsNone(locked)
        self.assertIn("重开原交割单", msg)
        self.assertEqual(alloc(3)["已收回数量"], 10)
        self.assertEqual(recall.recovered_quantity(), 25)

        # 10. 库房确实收回的部分重新分给安置点（乙15 + 丙10 = 25）
        share = recall.available_share()
        self.assertEqual(share["确实收回数量"], 25)
        self.assertEqual(share["可用份额"], 25)
        entry_a, msg = recall.create_reallocation({
            "allocation_ids": [3], "quantity": 10,
            "目标地点": "凉山州美姑县中学安置点", "接收单位": "美姑县安置点",
        })
        self.assertIsNotNone(entry_a, msg)
        entry_b, _ = recall.create_reallocation({
            "allocation_ids": [2], "quantity": 15,
            "目标地点": "厦门市集美区会展中心安置点", "接收单位": "集美区安置点",
        })
        self.assertIsNotNone(entry_b)
        # 超出可用份额的再分配必须拒绝
        over, msg = recall.create_reallocation({
            "allocation_ids": [2], "quantity": 30, "目标地点": "某安置点",
        })
        self.assertIsNone(over)
        self.assertIn("可用份额", msg)

        # 11. 物资调配确认签收时硬核对可用份额（乙车在物资调配交回单）
        service = MaterialAllocService()
        ok_entry, _ = service.run_action(entry_a["id"], "审批调配")
        self.assertEqual(ok_entry["status"], "运输中")
        signed_a, msg = service.run_action(entry_a["id"], "确认签收")
        self.assertIsNotNone(signed_a, msg)
        self.assertEqual(signed_a["status"], "已签收")
        self.assertIn("签收核对通过", signed_a["份额核对"])
        service.run_action(entry_b["id"], "审批调配")
        signed_b, msg = service.run_action(entry_b["id"], "确认签收")
        self.assertIsNotNone(signed_b, msg)
        # 累计再分配25恰等于确实收回25，份额用尽
        self.assertEqual(recall.available_share()["可用份额"], 0)

        # 12. 若签收相遇导致收回池缩水，已建再分配单签收必须被硬核对拦下
        # （构造一张超份额召回来源调配单验证守卫）
        guard_row = {
            "id": 999001, "status": "运输中", "pending": True, "abnormal": False,
            "来源类型": "社会捐赠召回", "donation_id": 5,
            "物资名称": "饮用水", "调配数量": 99, "来源站点": "社会捐赠召回实物池",
            "目标地点": "超额测试点", "调配时间": "2026-09-03", "接收单位": "测试",
            "调配状态": "运输中",
        }
        store.rows("material_alloc").append(guard_row)
        try:
            blocked, msg = service.run_action(999001, "确认签收")
            self.assertIsNone(blocked)
            self.assertIn("签收核对未通过", msg)
            self.assertIn("确实收回", msg)
        finally:
            store.rows("material_alloc").remove(guard_row)

        # 13. 交割单重开：列表页可找到两张单，详情含逐车结果与事件流水
        orders = recall.list_orders()
        order_ids = {item["id"] for item in orders}
        self.assertIn(1, order_ids)
        self.assertIn(order2["id"], order_ids)
        detail = recall.get_order(order2["id"])
        vehicles = {line["车辆"] for line in detail["分拨结果"]}
        self.assertEqual(vehicles, {"甲车", "乙车"})
        jia_line = next(line for line in detail["分拨结果"] if line["车辆"] == "甲车")
        self.assertFalse(jia_line["是否可召回"])
        self.assertEqual(jia_line["收回数量"], 0)
        self.assertIn("SZ-SCHOOL-20260902-07", jia_line["签收凭据"])
        order_events = recall.events_of(order_id=order2["id"])
        self.assertTrue(any(event["类型"] == "交割单办结" for event in order_events))


class TestRecallGuards(unittest.TestCase):
    """输入与状态守卫。"""

    def test_empty_selection_rejected(self):
        order, msg = recall.create_recall_order({"allocation_ids": []})
        self.assertIsNone(order)
        self.assertIn("至少勾选", msg)

    def test_cross_batch_rejected(self):
        # 用两条全新、未被占用的异批次分拨验证同批校验
        base = {
            "分拨编号": "FB-T", "车辆": "外车", "物资名称": "饮用水",
            "分拨数量": 5, "单位": "箱", "交接地点": "外地", "接收单位": "外地",
            "签收状态": "未签收", "回执状态": "无回执", "可召回": True,
            "active_recall_id": None, "已收回数量": 0, "已再分配数量": 0,
            "有效签收": False, "备注说明": None,
        }
        first = dict(base, id=999002, donation_id=998, 分拨编号="FB-T1", 车辆="外车甲")
        second = dict(base, id=999003, donation_id=999, 分拨编号="FB-T2", 车辆="外车乙")
        table = store.rows(ALLOC)
        table.extend([first, second])
        try:
            order, msg = recall.create_recall_order({"allocation_ids": [999002, 999003]})
            self.assertIsNone(order)
            self.assertIn("同一捐赠批次", msg)
            # 同批次的组合应允许建单
            ok, msg = recall.create_recall_order({"allocation_ids": [999002]})
            self.assertIsNotNone(ok, msg)
        finally:
            table[:] = [row for row in table if row["id"] not in (999002, 999003)]

    def test_verify_unknown_allocation(self):
        result, msg = recall.verify_line(1, {
            "allocation_id": 888888, "can_recall": True,
            "verified_qty": 1, "verifier": "库房",
        })
        self.assertIsNone(result)
        self.assertIn("不在本交割单", msg)

    def test_verify_when_signoff_arrives_first(self):
        """办理期间有效签收先到：核实环节直接改判不可召回，并留签收相遇流水。"""
        alloc_table = store.rows(ALLOC)
        order_table = store.rows(ORDER)
        event_table = store.rows(EVENT_TABLE)
        synthetic = {
            "id": 999100, "donation_id": 5,
            "分拨编号": "FB-T9", "车辆": "测试车", "物资名称": "饮用水",
            "分拨数量": 6, "单位": "箱", "交接地点": "测试点", "接收单位": "测试单位",
            "签收状态": "未签收", "回执状态": "无回执", "可召回": True,
            "active_recall_id": None, "已收回数量": 0, "已再分配数量": 0,
            "有效签收": False, "备注说明": None,
        }
        alloc_table.append(synthetic)
        created_order_id = None
        try:
            order, msg = recall.create_recall_order({"allocation_ids": [999100]})
            self.assertIsNotNone(order, msg)
            created_order_id = order["id"]
            baseline = recall.recovered_quantity(donation_id=5)
            # 核实尚未提交，学校签收回执先到
            _, msg = recall.register_signoff(
                {"allocation_id": 999100, "receipt_no": "SZ-T9"})
            self.assertIn("签收已登记", msg)
            # 再提交核实：必须以签收凭据为准，强制不可召回
            order, msg = recall.verify_line(created_order_id, {
                "allocation_id": 999100, "can_recall": True,
                "verified_qty": 6, "verifier": "学校",
            })
            self.assertIsNotNone(order, msg)
            line = next(l for l in order["分拨结果"] if l["分拨id"] == 999100)
            self.assertEqual(line["办理结果"], "签收在先不可召回")
            self.assertFalse(line["是否可召回"])
            self.assertEqual(line["收回数量"], 0)
            # 该分拨不得计入可重新分配份额（与建单后基线一致，贡献为0）
            self.assertEqual(recall.recovered_quantity(donation_id=5), baseline)
            events = recall.events_of(allocation_id=999100)
            self.assertTrue(any(e["类型"] == "签收相遇" for e in events))
        finally:
            alloc_table[:] = [r for r in alloc_table if r["id"] != 999100]
            if created_order_id is not None:
                order_table[:] = [r for r in order_table if r["id"] != created_order_id]
            event_table[:] = [
                e for e in event_table
                if e.get("交割单id") != created_order_id and e.get("分拨id") != 999100
            ]


if __name__ == "__main__":
    unittest.main()
