"""社会捐赠领域服务：通用登记/流转骨架 + 入站核定实物接收联动。

入站核定规则（接收上限、品类能力、分配联、回执幂等、退回、拆箱同意）
集中在 app/services/inbound.py；本服务只负责把核定结果回写到捐赠记录视角。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class DonationService(BaseModuleService):
    MODULE = "donation"
    ENTITY = "捐赠记录"
    OPERATION_TERM = "审批分配"
    LIST_FIELDS = ["捐赠方", "捐赠内容", "评估价值", "接收日期", "分配方案", "接收单位", "捐赠状态", "备注说明"]
    REQUIRED_FIELDS = ["捐赠方", "捐赠内容", "评估价值"]
    STATUS_ORDER = ["草稿", "待审批", "已分配", "已结清"]
    ACTION_RULES = {"审批分配": "已分配", "调整分配": "草稿", "结清登记": "已结清"}
    NEGATIVE_ACTIONS = []

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        from app.services.inbound import inbound_service
        return inbound_service.annotate_donations(items), total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is None:
            return None
        from app.services.inbound import inbound_service
        return inbound_service.annotate_donations([entry])[0]
