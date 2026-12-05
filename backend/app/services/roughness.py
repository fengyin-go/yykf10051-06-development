"""平整度测量领域服务：通用台账字段/状态 + 分段仪器导入分派。

分段导入、重叠核对与评级轮次的完整逻辑在 ``app.services.flatness``，
本服务保留通用模块的字段与状态机，并在直接调用 ``create_entry``
（如测试或其它服务）收到“实测起止桩号 + IRI”报文时分派到同一领域。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class RoughnessService(BaseModuleService):
    MODULE = "roughness"
    ENTITY = "平整度"
    OPERATION_TERM = "平整确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["测量编号", "IRI值", "测量长度", "评定结果", "负责人", "附注"]
    REQUIRED_FIELDS = ["测量编号", "IRI值", "测量长度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"平整确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_entry(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        from app.services.flatness import FlatnessError, _looks_like_import, import_instrument

        if isinstance(values, dict) and _looks_like_import(values):
            try:
                result = import_instrument(values)
            except FlatnessError as exc:
                return None, [str(exc)]
            if not result.get("ok"):
                return None, [result.get("message", "仪器记录导入失败")]
            entries = result.get("roughness_entries") or []
            return (entries[0] if entries else result.get("file")), []
        return super().create_entry(values)
