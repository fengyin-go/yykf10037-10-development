"""入站核定领域测试：捐赠实物按站点接收上限/品类出联、回执幂等、退回、拆箱撤回。

场景主线（与业务描述一致）：
- 捐赠方送 40 箱饮用水，两个站点各只能接 20 箱，分两张入站分配联；
- 同一到站回执连续提交两次只入账一回，实收不重复计入站点；
- 5 箱包装破损走退回凭据，不混入良品；
- 捐赠方撤回拆箱同意只撤未收部分、封锁原站点，已入站部分仍可结清；
- 在社会捐赠与物资储备两侧核对 待分配/实收/可用 数量。
"""
from __future__ import annotations

import unittest

from app.services.inbound import (
    CHECK_TABLE,
    RECEIPT_TABLE,
    RETURN_TABLE,
    SLIP_TABLE,
    InboundError,
    inbound_service,
)
from app.store import store


def _new_station(name: str, cap: int, *, category: str = "饮用水",
                 status: str = "已启用", stock: int = 0) -> int:
    rows = store.rows("supply_station")
    station_id = max((int(r["id"]) for r in rows), default=0) + 1
    rows.append({
        "id": station_id,
        "status": status,
        "pending": status != "已启用",
        "abnormal": False,
        "站点名称": name,
        "站点位置": "测试场地",
        "物资品类": category,
        "现存数量": stock,
        "接收上限": cap,
        "管理人员": "测试库管",
        "启用日期": "2026-12-01",
        "站点状态": status,
        "备注说明": "入站核定测试专用站点",
    })
    return station_id


class InboundTestCase(unittest.TestCase):
    def setUp(self) -> None:
        # 每个用例使用独立站点和独立核定单，避免用例间相互影响。
        self._station_ids: list[int] = []
        self.station_a = self._make_station("测试A站（接20箱）", 20)
        self.station_b = self._make_station("测试B站（接20箱）", 20)
        self.station_disabled = self._make_station("测试停用站", 50, status="待审批")
        self.station_wrong_category = self._make_station(
            "测试品类不符站", 50, category="棉被、帐篷")
        self.check_id = inbound_service.create_check({
            "捐赠方": "测试捐赠企业",
            "品类": "饮用水",
            "单位": "箱",
            "捐赠总数": 40,
        })["id"]
        self._check_ids = [self.check_id]

    def _make_station(self, name: str, cap: int, *, category: str = "饮用水",
                      status: str = "已启用", stock: int = 0) -> int:
        station_id = _new_station(name, cap, category=category, status=status, stock=stock)
        self._station_ids.append(station_id)
        return station_id

    def tearDown(self) -> None:
        # 清理本用例写入的全部数据，保持内存仓库对其他测试模块不变。
        for table in (RECEIPT_TABLE, RETURN_TABLE, SLIP_TABLE):
            store._tables[table] = [
                row for row in store.rows(table)
                if row.get("check_id") not in self._check_ids
            ]
            # 入站表为惰性创建，无数据时从仓库移除，避免污染模块概览计数。
            if not store._tables[table]:
                store._tables.pop(table, None)
        store._tables[CHECK_TABLE] = [
            row for row in store.rows(CHECK_TABLE)
            if int(row.get("id", 0)) not in self._check_ids
        ]
        if not store._tables[CHECK_TABLE]:
            store._tables.pop(CHECK_TABLE, None)
        stations = store.rows("supply_station")
        store._tables["supply_station"] = [
            row for row in stations if int(row["id"]) not in self._station_ids
        ]

    def _quantities(self):
        return inbound_service.get_check(self.check_id)

    def test_01_create_check_holds_all_pending(self):
        """新增入站核定后，40 箱全部处于待分配，不写入任何站点。"""
        detail = self._quantities()
        self.assertEqual(detail["捐赠总数"], 40)
        self.assertEqual(detail["待分配数量"], 40)
        self.assertEqual(detail["已分配数量"], 0)
        self.assertEqual(detail["实收总量"], 0)
        self.assertEqual(detail["status"], "待审批")
        # 未分配的实物不得被写成任一站已入账
        for station_id in (self.station_a, self.station_b):
            self.assertEqual(store.find("supply_station", station_id)["现存数量"], 0)

    def test_02_approve_split_40_into_two_slips(self):
        """40 箱按两站各 20 箱出两张入站分配联，待分配清零、站点不立刻入账。"""
        result = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["slips"]), 2)
        self.assertEqual(result["rejected_lines"], [])
        detail = self._quantities()
        self.assertEqual(detail["已分配数量"], 40)
        self.assertEqual(detail["待分配数量"], 0)
        self.assertEqual(detail["实收总量"], 0)
        # 出联只是预留，签收前站点现存数量不变
        self.assertEqual(store.find("supply_station", self.station_a)["现存数量"], 0)
        # 剩余接收能力已被预留占满
        cap_a = inbound_service.station_capacity(self.station_a)
        self.assertEqual(cap_a["预留待收"], 20)
        self.assertEqual(cap_a["剩余接收能力"], 0)

    def test_03_station_must_be_enabled_and_match_category(self):
        """停用站、品类不符站不具备接收能力，对应线路被驳回且数量保留待分配。"""
        result = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_disabled, "quantity": 10},
            {"station_id": self.station_wrong_category, "quantity": 10},
            {"station_id": self.station_a, "quantity": 20},
        ])
        self.assertEqual(len(result["slips"]), 1)
        self.assertEqual(len(result["rejected_lines"]), 2)
        reasons = {item["station_id"]: item["原因"] for item in result["rejected_lines"]}
        self.assertIn("未启用", reasons[self.station_disabled])
        self.assertIn("品类", reasons[self.station_wrong_category])
        detail = self._quantities()
        # 只有 20 箱出联，另 20 箱保留未分配
        self.assertEqual(detail["已分配数量"], 20)
        self.assertEqual(detail["待分配数量"], 20)

    def test_04_over_capacity_line_rejected_and_quantity_preserved(self):
        """原接收站审批期间只剩 20 箱场地：超上限线路驳回，保留未分配数量。"""
        with self.assertRaises(InboundError) as context:
            inbound_service.approve_allocation(self.check_id, [
                {"station_id": self.station_a, "quantity": 40},
            ])
        self.assertIn("接收上限", context.exception.detail)
        # 整批无法办妥时全部保留为待分配，未生成任何分配联
        self.assertEqual(self._quantities()["待分配数量"], 40)
        slips = [s for s in store.rows(SLIP_TABLE) if s["check_id"] == self.check_id]
        self.assertEqual(slips, [])

        # A 站先按其仅剩的 20 箱场地出联，能力随即被占满
        first = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
        ])
        self.assertEqual(len(first["slips"]), 1)
        self.assertEqual(self._quantities()["待分配数量"], 20)
        # 再向 A 站追加 20 箱：超出接收上限，全部线路驳回并抛业务异常
        with self.assertRaises(InboundError) as context:
            inbound_service.approve_allocation(self.check_id, [
                {"station_id": self.station_a, "quantity": 20},
            ])
        self.assertIn("接收上限", context.exception.detail)
        self.assertEqual(self._quantities()["待分配数量"], 20)
        # 同次审批含超限线路时由 B 站承接剩余 20 箱（总量不超过待分配）
        mixed = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_b, "quantity": 20},
        ])
        self.assertEqual(len(mixed["slips"]), 1)
        self.assertEqual(mixed["rejected_lines"], [])
        self.assertEqual(self._quantities()["待分配数量"], 0)
        # 全部实物已出联后，再向无能力的 A 站申请会因总量校验先行拦截
        with self.assertRaises(InboundError):
            inbound_service.approve_allocation(self.check_id, [
                {"station_id": self.station_a, "quantity": 1},
            ])

    def test_05_receipt_idempotent_and_stock_once(self):
        """同一批到站回执连续提交两次只入账一回，已实收箱数不重复计入。"""
        slips = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])["slips"]
        slip_a = next(s for s in slips if s["station_id"] == self.station_a)

        first = inbound_service.submit_receipt(
            self.check_id, slip_a["id"], "RC-40-001", received=20)
        self.assertTrue(first["ok"])
        stock_after_first = store.find("supply_station", self.station_a)["现存数量"]
        self.assertEqual(stock_after_first, 20)

        # 第二次提交同编号回执：幂等回放，不再加库存、不新增回执
        second = inbound_service.submit_receipt(
            self.check_id, slip_a["id"], "RC-40-001", received=20)
        self.assertIn("幂等", second["message"])
        self.assertEqual(
            store.find("supply_station", self.station_a)["现存数量"],
            stock_after_first,
        )
        receipts = [r for r in store.rows(RECEIPT_TABLE) if r["check_id"] == self.check_id]
        self.assertEqual(len(receipts), 1)
        detail = self._quantities()
        self.assertEqual(detail["实收总量"], 20)

    def test_06_damaged_boxes_go_return_not_reenter_pool(self):
        """5 箱包装破损走退回凭据并留存拒收凭证，不混入可继续分配良品。"""
        slips = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])["slips"]
        slip_b = next(s for s in slips if s["station_id"] == self.station_b)
        stock_before = store.find("supply_station", self.station_b)["现存数量"]

        result = inbound_service.submit_receipt(
            self.check_id, slip_b["id"], "RC-40-002",
            received=15, rejected=5, reason="包装破损")
        note = result["return_note"]
        self.assertIsNotNone(note)
        self.assertEqual(note["拒收数量"], 5)
        self.assertEqual(note["status"], "待确认")
        # 只有 15 箱良品进站，5 箱拒收不进库存
        self.assertEqual(
            store.find("supply_station", self.station_b)["现存数量"],
            stock_before + 15,
        )
        detail = self._quantities()
        self.assertEqual(detail["实收总量"], 15)
        self.assertEqual(detail["拒收总量"], 5)
        # 拒收品不回流良品池：5 箱退出待分配，待分配不会重新出现这 5 箱
        self.assertEqual(detail["待分配数量"], 0)
        # 恒等关系：40 = 待分配0 + 在途0 + 实收15 + 拒收5 + 已确认前先看凭据
        notes = store.rows(RETURN_TABLE)
        self.assertEqual(sum(int(n["拒收数量"]) for n in notes if n["check_id"] == self.check_id), 5)

        # 捐赠方确认退回
        confirmed = inbound_service.confirm_return(note["id"])
        self.assertTrue(confirmed["ok"])
        self.assertEqual(
            store.find(RETURN_TABLE, note["id"])["status"], "已确认退回")
        with self.assertRaises(InboundError):
            inbound_service.confirm_return(note["id"])

    def test_07_unseal_withdraw_keeps_received_and_blocks_stations(self):
        """撤回拆箱同意：已签收保留，未实收撤回到待分配池，原两站不能再接剩余。"""
        slips = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])["slips"]
        slip_a = next(s for s in slips if s["station_id"] == self.station_a)
        inbound_service.save_unseal_agreement(self.check_id, "捐赠经办人周敏")
        inbound_service.submit_receipt(
            self.check_id, slip_a["id"], "RC-40-003", received=20)
        stock_a = store.find("supply_station", self.station_a)["现存数量"]

        result = inbound_service.withdraw_unseal(self.check_id)
        cancelled = result["cancelled_slips"]
        # B 站 20 箱未收，被撤回；A 站已签收，无剩余可撤
        self.assertEqual(len(cancelled), 1)
        self.assertEqual(cancelled[0]["station_id"], self.station_b)
        # 已签收部分保留
        self.assertEqual(
            store.find("supply_station", self.station_a)["现存数量"], stock_a)
        detail = self._quantities()
        self.assertEqual(detail["实收总量"], 20)
        self.assertEqual(detail["待分配数量"], 20)
        self.assertEqual(detail["已分配数量"], 0)

        # 未实收部分不能再分给原来的两个站：全线路驳回时按业务异常处理
        with self.assertRaises(InboundError) as context:
            inbound_service.approve_allocation(self.check_id, [
                {"station_id": self.station_a, "quantity": 10},
                {"station_id": self.station_b, "quantity": 10},
            ])
        self.assertIn("撤回", context.exception.detail)
        # 待分配数量保持 20，没有被写成任一站入账
        self.assertEqual(self._quantities()["待分配数量"], 20)
        slips_after = [s for s in store.rows(SLIP_TABLE) if s["check_id"] == self.check_id]
        self.assertEqual(len(slips_after), 2)  # 仍是原两张联，没有新增

        # 新站点可以承接剩余货物
        station_c = self._make_station("测试C站（接20箱）", 20)
        re_ok = inbound_service.approve_allocation(self.check_id, [
            {"station_id": station_c, "quantity": 20},
        ])
        self.assertEqual(len(re_ok["slips"]), 1)

    def test_08_withdraw_before_agreement_rejected(self):
        """未保存拆箱同意时不允许撤回。"""
        with self.assertRaises(InboundError):
            inbound_service.withdraw_unseal(self.check_id)
        with self.assertRaises(InboundError):
            inbound_service.save_unseal_agreement(self.check_id, "  ")

    def test_09_settle_requires_full_accounting(self):
        """已入站部分可结算；有待分配或未确认退回时不能结清，全部闭环后可结清。"""
        slips = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])["slips"]
        slip_a = next(s for s in slips if s["station_id"] == self.station_a)
        slip_b = next(s for s in slips if s["station_id"] == self.station_b)
        inbound_service.save_unseal_agreement(self.check_id, "捐赠经办人周敏")
        inbound_service.submit_receipt(
            self.check_id, slip_a["id"], "RC-40-004", received=20)
        # B 站 5 箱破损
        receipt_b = inbound_service.submit_receipt(
            self.check_id, slip_b["id"], "RC-40-005",
            received=15, rejected=5, reason="包装破损")
        # 退回未确认前不能结清
        with self.assertRaises(InboundError):
            inbound_service.settle(self.check_id)
        inbound_service.confirm_return(receipt_b["return_note"]["id"])
        settled = inbound_service.settle(self.check_id)
        self.assertTrue(settled["ok"])
        self.assertEqual(settled["check"]["status"], "已结清")
        # 数量恒等：40 = 实收 35 + 拒收 5，待分配 0
        self.assertEqual(settled["check"]["待分配数量"], 0)
        self.assertEqual(settled["check"]["实收总量"], 35)
        self.assertEqual(settled["check"]["拒收总量"], 5)

    def test_10_reissue_after_reassignment_and_cross_module_totals(self):
        """同一批 40 箱改派重发第一站签收，社会捐赠与物资储备两侧数量对得上。"""
        first = inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
            {"station_id": self.station_b, "quantity": 20},
        ])["slips"]
        slip_a = next(s for s in first if s["station_id"] == self.station_a)
        inbound_service.save_unseal_agreement(self.check_id, "捐赠经办人周敏")
        inbound_service.submit_receipt(
            self.check_id, slip_a["id"], "RC-40-006", received=20)
        inbound_service.withdraw_unseal(self.check_id)

        station_c = self._make_station("测试C站（重发接收）", 20)
        new_slip = inbound_service.approve_allocation(self.check_id, [
            {"station_id": station_c, "quantity": 20},
        ])["slips"][0]
        inbound_service.submit_receipt(
            self.check_id, new_slip["id"], "RC-40-007", received=20)

        detail = self._quantities()
        # 社会捐赠侧：待分配 0、实收 40
        self.assertEqual(detail["待分配数量"], 0)
        self.assertEqual(detail["实收总量"], 40)
        self.assertEqual(detail["拒收总量"], 0)
        # 物资储备侧：A 站与 C 站各 20，B 站始终为 0
        self.assertEqual(store.find("supply_station", self.station_a)["现存数量"], 20)
        self.assertEqual(store.find("supply_station", self.station_b)["现存数量"], 0)
        self.assertEqual(store.find("supply_station", station_c)["现存数量"], 20)
        # 可用接收能力：已签收不占预留
        self.assertEqual(inbound_service.station_capacity(station_c)["预留待收"], 0)
        inbound_service.settle(self.check_id)

    def test_11_quantity_invariant_under_partial_flow(self):
        """任意时点满足：总数 = 待分配 + 已分配预留 + 实收 + 拒收。"""
        inbound_service.approve_allocation(self.check_id, [
            {"station_id": self.station_a, "quantity": 20},
        ])
        slip = [s for s in store.rows(SLIP_TABLE) if s["check_id"] == self.check_id][0]
        inbound_service.submit_receipt(
            self.check_id, slip["id"], "RC-40-008", received=12, rejected=3,
            reason="外箱受潮")
        detail = self._quantities()
        # 有效分配联当前待收（拒收部分已退出该联，不计入在途）
        active_slips = [s for s in store.rows(SLIP_TABLE)
                        if s["check_id"] == self.check_id and s["status"] in ("待签收", "部分签收")]
        in_transit = sum(int(s["待收数量"]) for s in active_slips)
        # 恒等：总数 = 待分配 + 已分配(有效联预留) + 实收 + 拒收
        self.assertEqual(
            detail["捐赠总数"],
            (detail["待分配数量"] + detail["已分配数量"]
             + detail["实收总量"] + detail["拒收总量"]),
        )
        self.assertEqual(detail["待分配数量"], 5)
        self.assertEqual(in_transit, 5)
        self.assertEqual(detail["实收总量"], 12)
        self.assertEqual(detail["拒收总量"], 3)

    def test_12_donation_record_still_shows_pending(self):
        """捐赠记录通过联动字段仍能看出哪些实物等待分配。"""
        # 建一条带 donation_id 的核定单
        donation = store.rows("donation")[0]
        linked_id = inbound_service.create_check({
            "donation_id": donation["id"],
            "捐赠方": donation["捐赠方"],
            "品类": "饮用水",
            "单位": "箱",
            "捐赠总数": 10,
        })["id"]
        self._check_ids.append(linked_id)
        inbound_service.approve_allocation(linked_id, [
            {"station_id": self.station_a, "quantity": 4},
        ])
        from app.services import service_for
        view = service_for("donation").get_entry(int(donation["id"]))
        self.assertIsNotNone(view["入站核定"])
        self.assertEqual(view["入站核定"]["待分配数量"], 6)
        self.assertEqual(view["入站核定"]["已分配数量"], 4)


if __name__ == "__main__":
    unittest.main()
