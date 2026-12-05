"""路况评级领域服务：通用评级台账 + 分段平整度评级轮次的签字/退回分派。"""
from __future__ import annotations

import json
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class GradeService(BaseModuleService):
    def compute_grade(self, segment_id: str):
        penalty = 0
        for row in store.rows("crack"):
            if segment_id in row.get("裂缝编号", ""): penalty += 2
        for row in store.rows("pothole"):
            if segment_id in row.get("坑槽编号", ""): penalty += 3
        for row in store.rows("rut"):
            if segment_id in row.get("车辙编号", ""): penalty += 2
        g = "A" if penalty <= 5 else "B" if penalty <= 12 else "C" if penalty <= 20 else "D"
        return {"penalty": penalty, "grade": g}

    MODULE = "grade"
    ENTITY = "路况评级"
    OPERATION_TERM = "评级确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["评级编号", "路段编号", "评定等级", "评定日期", "负责人", "附注"]
    REQUIRED_FIELDS = ["评级编号", "路段编号", "评定等级"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "评级确认": "已确认",
        "签字确认": "已确认",
        "提交确认": "待确认",
        "要求重新核对": "待确认",
        "退回核对": "待确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录", "要求重新核对", "退回核对"]

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        """评级记录若关联分段平整度轮次，附带轮次台账与固化回执。"""
        row = super().get_entry(entry_id)
        if row is not None and row.get("round_id"):
            try:
                from app.services.flatness import get_round_detail

                detail = get_round_detail(entry_id)
            except Exception:
                return row
            row = dict(row)
            row["round"] = detail["round"]
            row["ledger"] = detail["ledger"]
            row["receipt"] = detail.get("receipt")
        return row

    def run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """轮次型评级把“评级确认/签字确认”分派到回执签字领域，其余走通用状态机。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and entry.get("round_id") and action in ("评级确认", "签字确认"):
            from app.services.flatness import FlatnessError, sign_round_by_grade

            payload: dict[str, Any] = {"policy": "first", "signer": entry.get("负责人") or "评级员"}
            if remark:
                try:
                    parsed = json.loads(remark)
                    if isinstance(parsed, dict):
                        payload.update(parsed)
                    else:
                        payload["remark"] = remark
                except (json.JSONDecodeError, TypeError):
                    payload["remark"] = remark
            try:
                result = sign_round_by_grade(entry_id, payload)
            except FlatnessError as exc:
                return None, str(exc)
            return result.get("grade") or result.get("round"), result.get("message", "评级已签字")

        if entry is not None and entry.get("round_id") and action in ("要求重新核对", "退回核对"):
            from app.services.flatness import FlatnessError, recheck_round_by_grade

            try:
                result = recheck_round_by_grade(
                    entry_id, {"reason": remark or "评级员要求重新核对",
                               "signer": entry.get("负责人") or "评级员"}
                )
            except FlatnessError as exc:
                return None, str(exc)
            return result.get("grade") or result.get("round"), result.get("message", "已退回重新核对")

        return super().run_action(entry_id, action, remark)
