"""分段平整度导入 / 重叠核对 / 评级轮次签字回执接口。

所有写接口沿用工作台约定：业务校验失败返回 200 与
``{ok: false, message}``，便于检测员端直接展示中文原因。
路径上保留少量语义别名，方便不同调用方按业务词汇接入。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body

from app.services.flatness import (
    FlatnessError,
    coverage,
    get_round_detail,
    import_instrument,
    list_files,
    list_rounds,
    recheck_round_by_grade,
    search_segments,
    sign_round_by_grade,
    supplement_to_grade,
)

router = APIRouter(prefix="/api", tags=["分段平整度与评级轮次"])


def _fail(exc: FlatnessError) -> dict[str, Any]:
    return {"ok": False, "message": str(exc)}


# ---------------------------------------------------------------------------
# 仪器记录上传 / 分段导入
# ---------------------------------------------------------------------------

@router.post("/roughness/import")
@router.post("/roughness/segment-import")
@router.post("/roughness/import-segments")
@router.post("/roughness/upload")
@router.post("/flatness/import")
def upload_instrument(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """上传一份仪器测段文件（JSON 报文，或带 file_name+content 的文本文件）。"""
    try:
        return import_instrument(payload)
    except FlatnessError as exc:
        return _fail(exc)


@router.post("/grade/{grade_id:int}/supplement")
@router.post("/grade/{grade_id:int}/upload")
@router.post("/grade/{grade_id:int}/attach-upload")
def upload_supplement(grade_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """评级员打开拟确认记录后，向该轮补传仪器文件。"""
    try:
        return supplement_to_grade(grade_id, payload)
    except FlatnessError as exc:
        return _fail(exc)


# ---------------------------------------------------------------------------
# 平整度侧查询：采集依据、原测段检索、覆盖核对
# ---------------------------------------------------------------------------

@router.get("/roughness/files")
@router.get("/roughness/basis")
@router.get("/roughness/sources")
def get_files(lane: str | None = None, keyword: str | None = None) -> dict[str, Any]:
    return list_files(lane=lane, keyword=keyword)


@router.get("/roughness/segments")
@router.get("/roughness/original-segments")
def get_segments(
    keyword: str | None = None,
    lane: str | None = None,
    round_id: int | None = None,
    file_id: int | None = None,
) -> dict[str, Any]:
    """检索仪器原测段；可按评级轮次 round_id 或关键词（轮次号/桩号/IRI）过滤。"""
    return search_segments(keyword=keyword, lane=lane, round_id=round_id, file_id=file_id)


@router.get("/roughness/coverage")
@router.get("/roughness/overlap")
@router.get("/roughness/summary")
def get_coverage(lane: str) -> dict[str, Any]:
    """同一车道全部已接收依据的并集覆盖：有效长度（重叠只算一次）与重叠读数。"""
    try:
        return coverage(lane)
    except FlatnessError as exc:
        return {"ok": False, "message": str(exc)}


# ---------------------------------------------------------------------------
# 路况评级送审轮次
# ---------------------------------------------------------------------------

@router.get("/grade/rounds")
def get_rounds(lane: str | None = None, status: str | None = None) -> dict[str, Any]:
    return list_rounds(lane=lane, status=status)


@router.get("/grade/{grade_id:int}/reconciliation")
def get_reconciliation(grade_id: int) -> dict[str, Any]:
    """打开拟确认记录：轮次来源、切分台账、重叠候选与（签字后）回执。"""
    try:
        return {"ok": True, **get_round_detail(grade_id)}
    except FlatnessError as exc:
        return _fail(exc)


@router.get("/grade/{grade_id:int}/receipt")
def get_receipt(grade_id: int) -> dict[str, Any]:
    try:
        detail = get_round_detail(grade_id)
    except FlatnessError as exc:
        return _fail(exc)
    if not detail.get("receipt"):
        return {"ok": False, "message": f"评级记录 {grade_id} 尚未签字，暂无签字回执"}
    return {"ok": True, "receipt": detail["receipt"], "round": detail["round"]}


@router.post("/grade/{grade_id:int}/sign")
@router.post("/grade/{grade_id:int}/sign-off")
def sign_grade(grade_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """签字确认本轮采纳方案，固化可还原的长度/IRI/来源回执。"""
    try:
        return sign_round_by_grade(grade_id, payload)
    except FlatnessError as exc:
        return _fail(exc)


@router.post("/grade/{grade_id:int}/recheck")
@router.post("/grade/{grade_id:int}/request-recheck")
def request_recheck(grade_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """评级员要求重新核对（合法范围外或凭据存疑时退回）。"""
    try:
        return recheck_round_by_grade(grade_id, payload)
    except FlatnessError as exc:
        return _fail(exc)
