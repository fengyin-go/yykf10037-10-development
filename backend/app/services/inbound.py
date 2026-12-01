"""入站核定领域服务：社会捐赠实物的接收规则、入站分配联、到站回执与退回办理。

业务规则（对应社会捐赠实物接收场景）：
- 审批分配按站点「接收上限」和「物资品类」出具入站分配联；
  接收站必须已启用且具备捐赠品类的接收能力，整批无法办妥时保留未分配数量。
- 分配联只做接收能力预留；签收后才把实收箱数加到储备站现存数量。
- 到站回执按回执编号幂等：同一回执连续提交两次只入账一回，
  已实收的箱数不会因改派或重复提交重新计入。
- 包装破损等拒收实物走退回凭据办理，不混入可继续分配的良品，
  捐赠方确认退回后该批数量才闭环。
- 拆箱同意由捐赠经办保存实际签认；捐赠方撤回同意时只撤剩余未收的拆分安排，
  已经签收的部分保留，且未实收部分不得再分给原两个接收站。
- 未分配实物始终留在待分配池，不会被写成任一站已入账。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

CHECK_TABLE = "inbound_check"
SLIP_TABLE = "inbound_slip"
RECEIPT_TABLE = "inbound_receipt"
RETURN_TABLE = "return_note"

ACTIVE_SLIP_STATUS = ("待签收", "部分签收")
TERMINAL_SLIP_STATUS = ("已签收", "已撤回")


class InboundError(Exception):
    """入站核定业务校验失败，路由层转成 ok=False 的统一响应。"""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(table: str) -> int:
    rows = store.rows(table)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _checks() -> list[dict[str, Any]]:
    return store.rows(CHECK_TABLE)


def _slips() -> list[dict[str, Any]]:
    return store.rows(SLIP_TABLE)


def _receipts() -> list[dict[str, Any]]:
    return store.rows(RECEIPT_TABLE)


def _returns() -> list[dict[str, Any]]:
    return store.rows(RETURN_TABLE)


def _require_check(check_id: int) -> dict[str, Any]:
    check = store.find(CHECK_TABLE, check_id)
    if check is None:
        raise InboundError(f"入站核定单 {check_id} 不存在或已归档")
    return check


def _require_slip(slip_id: int) -> dict[str, Any]:
    slip = store.find(SLIP_TABLE, slip_id)
    if slip is None:
        raise InboundError(f"入站分配联 {slip_id} 不存在")
    return slip


def _slips_for(check_id: int) -> list[dict[str, Any]]:
    return [row for row in _slips() if row.get("check_id") == check_id]


def _receipts_for(check_id: int) -> list[dict[str, Any]]:
    return [row for row in _receipts() if row.get("check_id") == check_id]


def _returns_for(check_id: int) -> list[dict[str, Any]]:
    return [row for row in _returns() if row.get("check_id") == check_id]


def derived_quantities(check_id: int) -> dict[str, int]:
    """计算核定单的派生数量：待分配、已分配、实收、拒收、已确认退回。

    恒等关系（全量口径）：
    捐赠总数 = 待分配 + 在途待收 + 实收总量 + 拒收总量
    其中在途待收 = 已分配数量 - 实收总量（仅统计有效分配联）。
    - 拒收品退出良品池走退回凭据，既不回待分配也不能再分给站点；
    - 撤回分配联的未收部分因不再计入有效分配，自动回到待分配池。
    """
    slips = _slips_for(check_id)
    active = [s for s in slips if s.get("status") in ACTIVE_SLIP_STATUS]
    receipts = _receipts_for(check_id)
    returns = _returns_for(check_id)

    allocated = sum(int(s.get("分配数量", 0)) for s in active)
    received = sum(int(r.get("实收数量", 0)) for r in receipts)
    rejected = sum(int(r.get("拒收数量", 0)) for r in receipts)
    confirmed_returns = sum(
        int(n.get("拒收数量", 0)) for n in returns if n.get("status") == "已确认退回"
    )
    check = store.find(CHECK_TABLE, check_id)
    total = int(check.get("捐赠总数", 0)) if check else 0
    # 拒收品已退出良品池（走退回凭据闭环），不能再分配；
    # 撤回分配联不属于有效分配，其未收部分自动回到待分配池。
    pending = max(0, total - allocated - received - rejected)
    return {
        "捐赠总数": total,
        "待分配数量": pending,
        "已分配数量": allocated,
        "实收总量": received,
        "拒收总量": rejected,
        "已确认退回总量": confirmed_returns,
    }


def station_capacity(station_id: int, *, exclude_slip: int | None = None) -> dict[str, Any]:
    """计算站点接收能力：剩余可接 = 接收上限 - 现存数量 - 有效分配联预留。"""
    station = store.find("supply_station", station_id)
    if station is None:
        raise InboundError(f"储备站 {station_id} 不存在")
    cap = int(station.get("接收上限", 0) or 0)
    stock = int(station.get("现存数量", 0) or 0)
    reserved = 0
    for slip in _slips():
        if slip.get("station_id") != station_id:
            continue
        if slip.get("status") not in ACTIVE_SLIP_STATUS:
            continue
        if exclude_slip is not None and int(slip.get("id", 0)) == exclude_slip:
            continue
        reserved += int(slip.get("分配数量", 0)) - int(slip.get("已收数量", 0))
    return {
        "station_id": station_id,
        "站点名称": station.get("站点名称"),
        "启用": station.get("status") == "已启用",
        "物资品类": station.get("物资品类", ""),
        "接收上限": cap,
        "现存数量": stock,
        "预留待收": reserved,
        "剩余接收能力": max(0, cap - stock - reserved),
    }


def list_station_capacities(category: str | None = None) -> list[dict[str, Any]]:
    """列出储备站接收能力，供审批分配时选择站点。"""
    result = []
    for station in store.rows("supply_station"):
        info = station_capacity(int(station["id"]))
        info["品类匹配"] = (
            category is None or not category.strip()
            or category.strip() in str(station.get("物资品类", ""))
        )
        result.append(info)
    return result


def _refresh_slip(slip: dict[str, Any]) -> None:
    remaining = int(slip["分配数量"]) - int(slip["已收数量"]) - int(slip["拒收数量"])
    if slip.get("status") == "已撤回":
        return
    if remaining <= 0:
        slip["status"] = "已签收"
    elif int(slip["已收数量"]) > 0 or int(slip["拒收数量"]) > 0:
        slip["status"] = "部分签收"
    else:
        slip["status"] = "待签收"
    slip["待收数量"] = max(0, remaining)


def _refresh_check_status(check: dict[str, Any]) -> None:
    if check.get("status") == "已结清":
        check["pending"] = False
        return
    q = derived_quantities(int(check["id"]))
    slips = _slips_for(int(check["id"]))
    active = [s for s in slips if s.get("status") in ACTIVE_SLIP_STATUS]
    pending_returns = [
        n for n in _returns_for(int(check["id"])) if n.get("status") == "待确认"
    ]
    check["abnormal"] = q["拒收总量"] > 0 or bool(pending_returns)

    if q["待分配数量"] == 0 and not active and not pending_returns:
        check["status"] = "待结清"
    elif q["实收总量"] > 0 or q["拒收总量"] > 0 or any(
        s.get("status") in TERMINAL_SLIP_STATUS for s in slips
    ):
        check["status"] = "部分签收"
    elif slips:
        check["status"] = "已分配"
    else:
        check["status"] = "待审批"
    check["pending"] = check["status"] != "已结清"


class InboundService:
    """入站核定用例集合；状态变更只在本服务内发生。"""

    def station_capacity(self, station_id: int) -> dict[str, Any]:
        return station_capacity(station_id)

    def list_station_capacities(self, category: str | None = None) -> list[dict[str, Any]]:
        return list_station_capacities(category)

    # ---- 核定单 -------------------------------------------------------

    def create_check(self, values: dict[str, Any]) -> dict[str, Any]:
        donor = str(values.get("捐赠方") or "").strip()
        category = str(values.get("品类") or "").strip()
        unit = str(values.get("单位") or "箱").strip() or "箱"
        try:
            total = int(values.get("捐赠总数"))
        except (TypeError, ValueError):
            raise InboundError("捐赠总数必须是正整数")
        if not donor:
            raise InboundError("缺少捐赠方")
        if not category:
            raise InboundError("缺少捐赠品类")
        if total <= 0:
            raise InboundError("捐赠总数必须大于0")
        donation_id = values.get("donation_id")
        if donation_id is not None:
            if store.find("donation", int(donation_id)) is None:
                raise InboundError(f"关联捐赠记录 {donation_id} 不存在")
        check = {
            "id": _next_id(CHECK_TABLE),
            "donation_id": int(donation_id) if donation_id is not None else None,
            "捐赠方": donor,
            "品类": category,
            "单位": unit,
            "捐赠总数": total,
            "拆箱同意": "未同意",
            "拆箱经办": "",
            "拆箱时间": "",
            "撤回时间": "",
            "封锁站点": [],
            "备注说明": str(values.get("备注说明") or ""),
            "status": "待审批",
            "pending": True,
            "abnormal": False,
        }
        _checks().append(check)
        return self.get_check(int(check["id"]))

    def list_checks(self) -> list[dict[str, Any]]:
        return [self._summary(check) for check in _checks()]

    def _summary(self, check: dict[str, Any]) -> dict[str, Any]:
        data = dict(check)
        data.update(derived_quantities(int(check["id"])))
        return data

    def get_check(self, check_id: int) -> dict[str, Any]:
        check = _require_check(check_id)
        data = self._summary(check)
        data["分配联"] = [dict(s) for s in _slips_for(check_id)]
        data["到站回执"] = [dict(r) for r in _receipts_for(check_id)]
        data["退回凭据"] = [dict(n) for n in _returns_for(check_id)]
        return data

    # ---- 审批分配：出具入站分配联 -------------------------------------

    def approve_allocation(
        self, check_id: int, lines: list[dict[str, Any]]
    ) -> dict[str, Any]:
        check = _require_check(check_id)
        if check.get("status") == "已结清":
            raise InboundError("核定单已结清，不能再审批分配")
        if not lines:
            raise InboundError("至少需要一条分配线路")

        normalized: list[tuple[int, int]] = []
        seen: set[int] = set()
        for line in lines:
            try:
                station_id = int(line.get("station_id"))
                quantity = int(line.get("quantity"))
            except (TypeError, ValueError):
                raise InboundError("分配线路的站点和数量必须是整数")
            if quantity <= 0:
                raise InboundError(f"站点 {station_id} 的分配数量必须大于0")
            if station_id in seen:
                raise InboundError(f"站点 {station_id} 在同一次审批中出现多次")
            seen.add(station_id)
            normalized.append((station_id, quantity))

        q = derived_quantities(check_id)
        if sum(quantity for _, quantity in normalized) > q["待分配数量"]:
            raise InboundError(
                f"分配总量 {sum(qty for _, qty in normalized)} 超过待分配数量 "
                f"{q['待分配数量']}"
            )

        blocked = [int(x) for x in check.get("封锁站点", [])]
        created: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for station_id, quantity in normalized:
            station = store.find("supply_station", station_id)
            if station is None:
                rejected.append({"station_id": station_id, "quantity": quantity,
                                 "原因": "储备站不存在"})
                continue
            if station_id in blocked:
                rejected.append({"station_id": station_id, "quantity": quantity,
                                 "原因": "捐赠方已撤回拆分同意，未实收部分不得再分配给原接收站点"})
                continue
            if station.get("status") != "已启用":
                rejected.append({"station_id": station_id, "quantity": quantity,
                                 "原因": f"站点未启用（当前状态：{station.get('status')}）"})
                continue
            if check["品类"] not in str(station.get("物资品类", "")):
                rejected.append({"station_id": station_id, "quantity": quantity,
                                 "原因": f"站点物资品类「{station.get('物资品类')}」不含「{check['品类']}」"})
                continue
            capacity = station_capacity(station_id)
            if quantity > capacity["剩余接收能力"]:
                rejected.append({
                    "station_id": station_id, "quantity": quantity,
                    "原因": f"超过站点接收上限，剩余接收能力仅 {capacity['剩余接收能力']}{check['单位']}",
                })
                continue
            slip = {
                "id": _next_id(SLIP_TABLE),
                "check_id": check_id,
                "station_id": station_id,
                "站点名称": station.get("站点名称"),
                "分配数量": quantity,
                "已收数量": 0,
                "拒收数量": 0,
                "待收数量": quantity,
                "status": "待签收",
                "创建时间": _now(),
            }
            _slips().append(slip)
            created.append(dict(slip))

        if not created:
            raise InboundError("全部分配线路均不满足接收条件，未出具任何分配联："
                               + "；".join(item["原因"] for item in rejected))
        _refresh_check_status(check)
        message = f"已出具 {len(created)} 张入站分配联"
        if rejected:
            message += f"，{len(rejected)} 条线路被驳回，对应数量保留为待分配"
        return {
            "ok": True,
            "message": message,
            "check": self.get_check(check_id),
            "slips": created,
            "rejected_lines": rejected,
        }

    # ---- 到站回执：签收/拒收，幂等 ------------------------------------

    def submit_receipt(
        self,
        check_id: int,
        slip_id: int,
        receipt_no: str,
        received: int,
        rejected: int = 0,
        reason: str = "",
    ) -> dict[str, Any]:
        check = _require_check(check_id)
        slip = _require_slip(slip_id)
        if int(slip.get("check_id")) != check_id:
            raise InboundError("分配联不属于该入站核定单")
        receipt_no = str(receipt_no or "").strip()
        if not receipt_no:
            raise InboundError("到站回执编号不能为空")
        if received < 0 or rejected < 0:
            raise InboundError("实收、拒收数量不能为负")
        if received == 0 and rejected == 0:
            raise InboundError("实收和拒收不能同时为0")

        # 幂等：同一回执编号重复提交，直接回放原回执，不再入账。
        for existing in _receipts():
            if str(existing.get("回执编号")) == receipt_no:
                return {
                    "ok": True,
                    "message": "该到站回执已提交过，按幂等规则只入账一回，未重复计入",
                    "receipt": dict(existing),
                    "check": self.get_check(check_id),
                }

        if slip.get("status") == "已撤回":
            raise InboundError("该分配联已随拆分同意撤回而作废，不能再提交到站回执")
        if slip.get("status") == "已签收":
            raise InboundError("该分配联已全部签收，重复提交不再入账")

        remaining = int(slip["分配数量"]) - int(slip["已收数量"]) - int(slip["拒收数量"])
        if received + rejected > remaining:
            raise InboundError(
                f"本次实收{received}+拒收{rejected}超过分配联待收数量{remaining}"
            )

        return_note = None
        if rejected > 0:
            note_no = f"RT-{receipt_no}"
            return_note = {
                "id": _next_id(RETURN_TABLE),
                "check_id": check_id,
                "slip_id": slip_id,
                "receipt_id": None,
                "凭据编号": note_no,
                "拒收数量": rejected,
                "拒收原因": reason or "包装破损",
                "status": "待确认",
                "创建时间": _now(),
                "确认时间": "",
            }
            _returns().append(return_note)

        receipt = {
            "id": _next_id(RECEIPT_TABLE),
            "check_id": check_id,
            "slip_id": slip_id,
            "回执编号": receipt_no,
            "实收数量": received,
            "拒收数量": rejected,
            "拒收原因": reason or "",
            "退回凭据编号": return_note["凭据编号"] if return_note else "",
            "status": "已提交",
            "提交时间": _now(),
        }
        _receipts().append(receipt)
        if return_note is not None:
            return_note["receipt_id"] = receipt["id"]

        # 只有良品签收才计入站点现存数量；拒收品不进站。
        if received > 0:
            station = store.find("supply_station", int(slip["station_id"]))
            station["现存数量"] = int(station.get("现存数量", 0)) + received
        slip["已收数量"] = int(slip["已收数量"]) + received
        slip["拒收数量"] = int(slip["拒收数量"]) + rejected
        _refresh_slip(slip)
        _refresh_check_status(check)

        message = f"回执 {receipt_no} 已入账：实收 {received}{check['单位']}"
        if rejected:
            message += f"，拒收 {rejected}{check['单位']} 已转退回办理"
        return {
            "ok": True,
            "message": message,
            "receipt": dict(receipt),
            "return_note": dict(return_note) if return_note else None,
            "check": self.get_check(check_id),
        }

    def confirm_return(self, note_id: int) -> dict[str, Any]:
        note = store.find(RETURN_TABLE, note_id)
        if note is None:
            raise InboundError(f"退回凭据 {note_id} 不存在")
        if note.get("status") == "已确认退回":
            raise InboundError("该退回凭据已确认，不能重复确认")
        note["status"] = "已确认退回"
        note["确认时间"] = _now()
        check = _require_check(int(note["check_id"]))
        _refresh_check_status(check)
        return {"ok": True, "message": "捐赠方已确认退回，拒收批次闭环",
                "return_note": dict(note), "check": self.get_check(int(note["check_id"]))}

    # ---- 拆箱同意：保存签认 / 撤回 ------------------------------------

    def save_unseal_agreement(self, check_id: int, handler: str) -> dict[str, Any]:
        check = _require_check(check_id)
        handler = str(handler or "").strip()
        if not handler:
            raise InboundError("拆箱同意必须保存捐赠经办的实际签认人")
        check["拆箱同意"] = "已同意"
        check["拆箱经办"] = handler
        check["拆箱时间"] = _now()
        return {"ok": True, "message": f"拆箱同意已由捐赠经办「{handler}」签认保存",
                "check": self.get_check(check_id)}

    def withdraw_unseal(self, check_id: int) -> dict[str, Any]:
        check = _require_check(check_id)
        if check.get("status") == "已结清":
            raise InboundError("核定单已结清，不能撤回拆箱同意")
        if check.get("拆箱同意") != "已同意":
            raise InboundError("捐赠方尚未签认拆箱同意，无可撤回的拆分安排")
        blocked = [int(x) for x in check.get("封锁站点", [])]
        cancelled = []
        # 该批拆分涉及的全部原接收站都进入封锁：已签收完的联虽无数量可撤，
        # 其站点同样不得再承接本批未实收部分。
        for slip in _slips_for(check_id):
            station_id = int(slip["station_id"])
            if station_id not in blocked:
                blocked.append(station_id)
            if slip.get("status") not in ACTIVE_SLIP_STATUS:
                continue
            undelivered = (
                int(slip["分配数量"]) - int(slip["已收数量"]) - int(slip["拒收数量"])
            )
            slip["status"] = "已撤回"
            slip["待收数量"] = 0
            slip["撤回时间"] = _now()
            slip["撤回数量"] = undelivered
            cancelled.append(dict(slip))
        check["封锁站点"] = blocked
        check["拆箱同意"] = "已撤回"
        check["撤回时间"] = _now()
        _refresh_check_status(check)
        if not cancelled:
            return {"ok": True,
                    "message": "没有剩余未收的拆分安排；已签收部分保留，原接收站点仍予封锁",
                    "cancelled_slips": [], "check": self.get_check(check_id)}
        return {
            "ok": True,
            "message": (
                f"已撤回 {len(cancelled)} 张分配联的剩余未收安排并退回待分配池，"
                "已签收部分保留；未实收部分不得再分给原接收站点"
            ),
            "cancelled_slips": cancelled,
            "check": self.get_check(check_id),
        }

    # ---- 结清 ---------------------------------------------------------

    def settle(self, check_id: int) -> dict[str, Any]:
        check = _require_check(check_id)
        q = derived_quantities(check_id)
        if q["待分配数量"] > 0:
            raise InboundError(
                f"仍有 {q['待分配数量']}{check['单位']} 实物待分配，不能结清"
            )
        active = [s for s in _slips_for(check_id) if s.get("status") in ACTIVE_SLIP_STATUS]
        if active:
            raise InboundError("仍有未完成签收的入站分配联，不能结清")
        pending_returns = [
            n for n in _returns_for(check_id) if n.get("status") != "已确认退回"
        ]
        if pending_returns:
            raise InboundError("存在捐赠方尚未确认退回的拒收凭据，不能结清")
        check["status"] = "已结清"
        check["pending"] = False
        return {"ok": True, "message": "入站核定单已结清，已入站部分可正常结算",
                "check": self.get_check(check_id)}

    # ---- 捐赠记录联动 -------------------------------------------------

    def annotate_donations(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """给社会捐赠记录附上入站核定视角，仍能看出哪些实物等待分配。"""
        linked = {int(c["donation_id"]): c for c in _checks() if c.get("donation_id")}
        for row in rows:
            check = linked.get(int(row.get("id", 0)))
            if check is None:
                row["入站核定"] = None
                continue
            q = derived_quantities(int(check["id"]))
            row["入站核定"] = {
                "核定单": check["id"],
                "核定状态": check["status"],
                **q,
            }
        return rows


inbound_service = InboundService()
