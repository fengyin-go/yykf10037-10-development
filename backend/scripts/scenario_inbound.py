"""端到端场景演练：题述 40 箱饮水入站全流程（直接驱动服务层并核对两侧台账）。

运行：.venv/bin/python scripts/scenario_inbound.py
脚本独立于单元测试，结束后不影响种子数据（仅打印结果）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.inbound import inbound_service
from app.store import store


def main() -> None:
    # 1. 准备两个各只能接 20 箱的站点 + 一个停用站
    base = max(int(r["id"]) for r in store.rows("supply_station"))
    station_a = base + 1
    station_b = base + 2
    station_off = base + 3
    store.rows("supply_station").extend([
        {"id": station_a, "status": "已启用", "pending": False, "abnormal": False,
         "站点名称": "场景A站（仅剩20箱场地）", "站点位置": "场景路1号",
         "物资品类": "饮用水、食品", "现存数量": 0, "接收上限": 20,
         "管理人员": "库管甲", "启用日期": "2026-12-01", "站点状态": "已启用",
         "备注说明": ""},
        {"id": station_b, "status": "已启用", "pending": False, "abnormal": False,
         "站点名称": "场景B站（新上报可接20箱）", "站点位置": "场景路2号",
         "物资品类": "饮用水", "现存数量": 0, "接收上限": 20,
         "管理人员": "库管乙", "启用日期": "2026-12-01", "站点状态": "已启用",
         "备注说明": ""},
        {"id": station_off, "status": "待审批", "pending": True, "abnormal": True,
         "站点名称": "场景停用站", "站点位置": "场景路3号",
         "物资品类": "饮用水", "现存数量": 0, "接收上限": 100,
         "管理人员": "库管丙", "启用日期": "2026-12-01", "站点状态": "待审批",
         "备注说明": ""},
    ])

    # 2. 新增入站核定：捐赠方送 40 箱饮水
    check = inbound_service.create_check({
        "捐赠方": "爱心饮水企业", "品类": "饮用水", "单位": "箱", "捐赠总数": 40})
    cid = check["id"]
    print("① 入站核定单创建：", check["status"], "待分配", check["待分配数量"])

    # 3. 接货与改派冲突：先尝试整批 40 箱进 A 站（超上限），再分两站各 20
    try:
        inbound_service.approve_allocation(cid, [{"station_id": station_a, "quantity": 40}])
    except Exception as exc:  # noqa: BLE001
        print("② 整批进A站被驳回：", exc)
    result = inbound_service.approve_allocation(cid, [
        {"station_id": station_a, "quantity": 20},
        {"station_id": station_b, "quantity": 20},
    ])
    slips = result["slips"]
    print("③ 出具分配联：", [(s["站点名称"], s["分配数量"]) for s in slips])
    assert inbound_service.get_check(cid)["待分配数量"] == 0

    # 停用站不具备接收能力
    cap_off = inbound_service.station_capacity(station_off)
    print("④ 停用站接收能力：", cap_off["启用"], cap_off["站点名称"])
    assert cap_off["启用"] is False

    # 4. A 站签收 20 箱；同一回执连交两次只入账一回
    slip_a = next(s for s in slips if s["station_id"] == station_a)
    inbound_service.submit_receipt(cid, slip_a["id"], "RC-S-001", received=20)
    again = inbound_service.submit_receipt(cid, slip_a["id"], "RC-S-001", received=20)
    stock_a = store.find("supply_station", station_a)["现存数量"]
    print("⑤ A站重复回执：", again["message"], "| A站现存", stock_a)
    assert stock_a == 20

    # 5. B 站到站 20 箱中 5 箱包装破损：10 箱签收、5 箱拒收走退回，剩 5 箱仍在途
    slip_b = next(s for s in slips if s["station_id"] == station_b)
    rb = inbound_service.submit_receipt(
        cid, slip_b["id"], "RC-S-002", received=10, rejected=5, reason="包装破损")
    note = rb["return_note"]
    print("⑥ B站回执：", rb["message"], "| 退回凭据", note["凭据编号"], note["status"])
    inbound_service.confirm_return(note["id"])
    stock_b = store.find("supply_station", station_b)["现存数量"]
    assert stock_b == 10
    print("⑦ 捐赠方确认退回后凭据状态：已确认退回，拒收 5 箱未计入任何站点")

    # 6. 拆箱同意保存签认，随后撤回：已签收保留，B 站剩余 5 箱退回待分配并封锁原站
    inbound_service.save_unseal_agreement(cid, "捐赠经办林晓")
    wd = inbound_service.withdraw_unseal(cid)
    detail = inbound_service.get_check(cid)
    print("⑧ 撤回拆箱同意：", wd["message"])
    print("   封锁站点：", detail["封锁站点"], "| 待分配", detail["待分配数量"],
          "| 实收", detail["实收总量"], "| 拒收", detail["拒收总量"])
    # 该批拆分涉及的 A、B 两个原接收站全部封锁（A 已签收完也不得再接本批剩余）
    assert set(detail["封锁站点"]) == {station_a, station_b}
    assert detail["待分配数量"] == 5
    assert detail["实收总量"] == 30

    # 原站点不能再接剩余 5 箱（A、B 均在封锁/无能力之列）
    try:
        inbound_service.approve_allocation(cid, [
            {"station_id": station_a, "quantity": 5}])
    except Exception as exc:  # noqa: BLE001
        print("⑨ 原A站再分配被拦截：", exc)
    try:
        inbound_service.approve_allocation(cid, [
            {"station_id": station_b, "quantity": 5}])
    except Exception as exc:  # noqa: BLE001
        print("   原B站再分配被拦截：", exc)

    # 7. 新站点 C 承接剩余 5 箱并签收（改派重发）
    station_c = max(int(r["id"]) for r in store.rows("supply_station")) + 1
    store.rows("supply_station").append(
        {"id": station_c, "status": "已启用", "pending": False, "abnormal": False,
         "站点名称": "场景C站（改派接收）", "站点位置": "场景路4号",
         "物资品类": "饮用水", "现存数量": 0, "接收上限": 30,
         "管理人员": "库管丁", "启用日期": "2026-12-01", "站点状态": "已启用",
         "备注说明": ""})
    new_slip = inbound_service.approve_allocation(
        cid, [{"station_id": station_c, "quantity": 5}])["slips"][0]
    inbound_service.submit_receipt(cid, new_slip["id"], "RC-S-003", received=5)

    # 8. 两侧台账核对
    detail = inbound_service.get_check(cid)
    print("⑩ 物资储备侧：A站", store.find("supply_station", station_a)["现存数量"],
          "箱 / B站", store.find("supply_station", station_b)["现存数量"],
          "箱 / C站", store.find("supply_station", station_c)["现存数量"],
          "箱 / 拒收 5 箱不进站")
    print("   社会捐赠侧：待分配", detail["待分配数量"],
          "实收", detail["实收总量"], "拒收", detail["拒收总量"],
          "总数", detail["捐赠总数"])
    assert detail["实收总量"] == 35
    assert detail["待分配数量"] == 0

    # 9. 全部闭环后结清
    settled = inbound_service.settle(cid)
    print("⑪ 结清：", settled["message"], settled["check"]["status"])


if __name__ == "__main__":
    main()
