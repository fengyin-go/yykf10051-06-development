"""分段平整度导入与路况评级轮次领域服务。

业务主线（与验收脚本一一对应）：

1. 检测员上传仪器记录文件（可带文件名、车道、实测起止桩号、IRI），
   系统按测段内容指纹识别同一份文件；换文件名重传只增加别名，
   不产生新的采集依据。
2. 每份唯一文件的测段同步到 ``roughness`` 通用台账，并把采纳结果
   同步到 ``grade`` 路况评级送审清单：同一车道没有未签轮次时，
   依据首份文件生成“拟确认”评级轮次。
3. 补传文件挂到打开中的拟确认轮次，重叠区间按端点切台账，
   重叠 50 米在同一轮只计一次，但两份读数都保留可回查。
4. 评级员签字时逐段（或按策略）指定重叠段采纳哪份凭据，
   固化签字回执：每段长度、IRI、来源文件与另一次测得版本。
5. 已签评级可还原整轮采纳明细；平整度侧可按轮次/编号检索原测段。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from app.services.instrument_file import InstrumentParseError, parse_instrument_file
from app.services.stations import (
    LaneInfo,
    build_ledger,
    format_iri,
    format_station,
    lane_query_matches,
    merge_adopted_segments,
    parse_iri,
    resolve_adoptions,
    resolve_lane,
    suggest_grade,
    weighted_iri,
)
from app.store import store

FILE_MODULE = "roughness_file"
ROUND_MODULE = "rating_round"
ROUGH_MODULE = "roughness"
GRADE_MODULE = "grade"

OPEN_STATUSES = ("拟确认", "退回核对")
SIGNED_STATUS = "已签字"


class FlatnessError(ValueError):
    """业务校验失败；路由层转成 ``{ok: false, message}``。"""


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _fingerprint(lane: LaneInfo, segments: list[dict[str, Any]]) -> str:
    canonical = {
        "lane": lane.key,
        "segments": sorted(
            (
                round(float(seg["start_m"]), 3),
                round(float(seg["end_m"]), 3),
                round(float(seg["iri"]), 3),
            )
            for seg in segments
        ),
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _pick(payload: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in payload and str(payload.get(key) or "").strip() != "":
            return payload[key]
    lowered = {str(k).casefold(): v for k, v in payload.items()}
    for key in keys:
        value = lowered.get(key.casefold())
        if value is not None and str(value or "").strip() != "":
            return value
    return None


def _extract_segments(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """从报文里抽取标准化测段；支持嵌套 segments、文件文本和单段简写。"""
    # 仪器文件文本（前端读取本地文件后上传）
    content = _pick(payload, "content", "file_content", "text_content")
    file_name = _pick(payload, "文件名", "文件名称", "file_name", "filename", "name")
    if isinstance(content, str) and content.strip():
        try:
            meta, file_segments = parse_instrument_file(str(file_name or ""), content)
        except InstrumentParseError as exc:
            raise FlatnessError(str(exc)) from exc
        for key, value in meta.items():
            payload.setdefault(key, value)
        return file_segments

    raw_segments = _pick(payload, "segments", "测段", "测段列表", "records")
    segments: list[dict[str, Any]] = []
    if isinstance(raw_segments, list) and raw_segments:
        from app.services.instrument_file import _segment_from_mapping  # 复用别名映射

        for index, item in enumerate(raw_segments, start=1):
            if isinstance(item, dict):
                seg = _segment_from_mapping(item, index)
                if seg is None:
                    raise FlatnessError(f"第 {index} 个测段缺少有效的起点/终点桩号或 IRI")
                segments.append(seg)
            elif isinstance(item, (list, tuple)) and len(item) >= 3:
                from app.services.stations import parse_station

                start_m, end_m = parse_station(item[0]), parse_station(item[1])
                if start_m is None or end_m is None or end_m <= start_m:
                    raise FlatnessError(f"第 {index} 个测段桩号无效")
                segments.append({
                    "seq": index,
                    "start_station": str(item[0]),
                    "end_station": str(item[1]),
                    "start_m": start_m,
                    "end_m": end_m,
                    "iri": parse_iri(item[2]),
                })
        return segments

    # 单测段简写：起点桩号 / 终点桩号 / IRI值
    start_raw = _pick(payload, "起点桩号", "起点", "桩号起点", "start_station", "start")
    end_raw = _pick(payload, "终点桩号", "终点", "桩号终点", "end_station", "end")
    iri_raw = _pick(payload, "IRI值", "IRI", "iri", "iri值")
    length_raw = _pick(payload, "测量长度", "长度", "length", "length_m")
    if start_raw is None or end_raw is None:
        # 可能给了一个完整区间字段
        range_raw = _pick(payload, "桩号区间", "起止桩号", "range", "station_range")
        if range_raw is not None:
            from app.services.stations import parse_range_text

            parsed_range = parse_range_text(str(range_raw))
            if parsed_range:
                start_m, end_m = parsed_range
                start_raw, end_raw = format_station(start_m), format_station(end_m)
    if start_raw is None or end_raw is None or iri_raw is None:
        raise FlatnessError(
            "缺少实测起止桩号或 IRI：请提供 起点桩号、终点桩号、IRI值（或 segments 测段列表 / 仪器文件内容）"
        )
    from app.services.stations import parse_station

    start_m, end_m = parse_station(start_raw), parse_station(end_raw)
    if start_m is None or end_m is None:
        raise FlatnessError(f"桩号无法识别：{start_raw!r} ~ {end_raw!r}（示例 K6+000）")
    if end_m <= start_m:
        raise FlatnessError(f"终点桩号必须晚于起点桩号：{start_raw} ~ {end_raw}")
    try:
        iri = parse_iri(iri_raw)
    except ValueError as exc:
        raise FlatnessError(str(exc)) from exc
    if length_raw is not None:
        try:
            declared = float(str(length_raw).replace("米", "").replace("m", "").strip())
            if abs(declared - (end_m - start_m)) > 1.0:
                raise FlatnessError(
                    f"测量长度 {declared:g} 米与桩号推算长度 {end_m - start_m:g} 米不一致"
                )
        except ValueError:
            pass
    segments.append({
        "seq": 1,
        "start_station": str(start_raw).strip(),
        "end_station": str(end_raw).strip(),
        "start_m": start_m,
        "end_m": end_m,
        "iri": iri,
    })
    return segments


def _source_snapshot(file_row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": file_row["id"],
        "file_id": file_row["id"],
        "file_code": file_row["file_code"],
        "file_name": file_row["file_name"],
        "known_file_names": list(file_row.get("known_file_names", [file_row["file_name"]])),
        "content_hash": file_row["content_hash"],
        "basis_no": file_row["basis_no"],
        "received_at": file_row["received_at"],
        "instrument_id": file_row.get("instrument_id", ""),
        "operator": file_row.get("operator", ""),
        "measure_date": file_row.get("measure_date", ""),
        "lane_key": file_row["lane_key"],
        "lane_label": file_row["lane_label"],
        "segments": [dict(seg) for seg in file_row["segments"]],
    }


def _round_public(round_row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in round_row.items()
        if key not in ("_grade",)
    }


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------

def list_files(lane: str | None = None, keyword: str | None = None) -> dict[str, Any]:
    files = store.rows(FILE_MODULE)
    items = []
    for row in files:
        if lane and not lane_query_matches(lane, row.get("lane_key"), row.get("lane_label")):
            continue
        if keyword:
            blob = json.dumps(row, ensure_ascii=False)
            if keyword.casefold() not in blob.casefold():
                continue
        items.append(row)
    items.sort(key=lambda r: (r.get("lane_key", ""), r.get("basis_no", 0), r["id"]))
    return {"items": items, "total": len(items)}


def search_segments(
    keyword: str | None = None,
    lane: str | None = None,
    round_id: int | None = None,
    file_id: int | None = None,
) -> dict[str, Any]:
    files = store.rows(FILE_MODULE)
    rounds = store.rows(ROUND_MODULE)
    file_to_rounds: dict[int, list[dict[str, Any]]] = {}
    for round_row in rounds:
        for source in round_row.get("sources", []):
            file_to_rounds.setdefault(int(source["file_id"]), []).append(
                {"round_id": round_row["id"], "round_code": round_row["round_code"],
                 "grade_id": round_row.get("grade_id"), "status": round_row.get("status", "")}
            )

    items: list[dict[str, Any]] = []
    for row in files:
        if file_id is not None and int(row["id"]) != int(file_id):
            continue
        if lane and not lane_query_matches(lane, row.get("lane_key"), row.get("lane_label")):
            continue
        for seg in row.get("segments", []):
            enriched = {
                **seg,
                "file_id": row["id"],
                "file_code": row["file_code"],
                "file_name": row["file_name"],
                "basis_no": row.get("basis_no"),
                "lane_key": row.get("lane_key"),
                "lane_label": row.get("lane_label"),
                "rounds": file_to_rounds.get(int(row["id"]), []),
            }
            if round_id is not None and not any(r["round_id"] == int(round_id) for r in enriched["rounds"]):
                continue
            if keyword:
                blob = json.dumps(enriched, ensure_ascii=False)
                if keyword.casefold() not in blob.casefold():
                    continue
            items.append(enriched)
    items.sort(key=lambda s: (str(s.get("lane_key", "")), s.get("start_m", 0), s.get("file_id", 0), s.get("seq", 0)))
    return {"items": items, "total": len(items)}


def coverage(lane: str) -> dict[str, Any]:
    lane = (lane or "").strip()
    if not lane:
        raise FlatnessError("请提供车道参数 lane（如 K6东行 或 K6|东行|）")
    matched = [
        row for row in store.rows(FILE_MODULE)
        if lane_query_matches(lane, row.get("lane_key"), row.get("lane_label"))
    ]
    if not matched:
        raise FlatnessError(f"车道 {lane} 还没有已接收的仪器测段文件")
    ledger = build_ledger([_source_snapshot(row) for row in matched])
    return {
        "lane": lane,
        "lane_key": matched[0]["lane_key"],
        "lane_label": matched[0]["lane_label"],
        "files": [
            {
                "id": row["id"], "file_code": row["file_code"], "file_name": row["file_name"],
                "known_file_names": row.get("known_file_names", []), "basis_no": row.get("basis_no"),
                "content_hash": row["content_hash"], "received_at": row.get("received_at"),
                "segment_count": len(row.get("segments", [])),
            }
            for row in sorted(matched, key=lambda r: r.get("basis_no", r["id"]))
        ],
        **ledger,
    }


def list_rounds(lane: str | None = None, status: str | None = None) -> dict[str, Any]:
    rounds = store.rows(ROUND_MODULE)
    grade_rows = {row["id"]: row for row in store.rows(GRADE_MODULE)}
    items = []
    for round_row in rounds:
        if lane and not lane_query_matches(lane, round_row.get("lane_key"), round_row.get("lane_label")):
            continue
        if status and round_row.get("status") != status:
            continue
        grade = grade_rows.get(int(round_row.get("grade_id", 0)))
        items.append({
            **_round_public(round_row),
            "grade_status": grade.get("status") if grade else None,
            "grade_code": grade.get("评级编号") if grade else round_row.get("grade_code"),
        })
    items.sort(key=lambda r: r["id"], reverse=True)
    return {"items": items, "total": len(items)}


def get_round_detail(grade_id: int) -> dict[str, Any]:
    grade = store.find(GRADE_MODULE, int(grade_id))
    if grade is None:
        raise FlatnessError(f"路况评级 {grade_id} 不存在")
    round_id = grade.get("round_id")
    round_row = next((r for r in store.rows(ROUND_MODULE) if r["id"] == round_id), None)
    if round_row is None:
        raise FlatnessError(f"评级记录 {grade_id} 没有关联的分段平整度轮次")
    ledger = build_ledger(round_row.get("sources", []))
    return {"grade": grade, "round": _round_public(round_row), "ledger": ledger,
            "receipt": round_row.get("receipt")}


# ---------------------------------------------------------------------------
# 上传导入
# ---------------------------------------------------------------------------

def _looks_like_import(values: dict[str, Any]) -> bool:
    if not isinstance(values, dict):
        return False
    keys = {str(k).casefold() for k in values}
    station_keys = {"起点桩号", "起点", "start_station", "start", "桩号起点"}
    end_keys = {"终点桩号", "终点", "end_station", "end", "桩号终点"}
    return bool(keys & {k.casefold() for k in station_keys}) and bool(
        keys & {k.casefold() for k in end_keys}
    ) or "segments" in keys or "测段" in keys or ("content" in keys and "文件名" in keys)


def import_instrument(payload: dict[str, Any], *, attach_grade_id: int | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise FlatnessError("上传报文必须是 JSON 对象")
    # 兼容 {"values": {...}} 包装
    if isinstance(payload.get("values"), dict) and not _looks_like_import(payload):
        payload = payload["values"]

    segments = _extract_segments(payload)
    lane = resolve_lane(payload, segments)
    file_name = str(_pick(payload, "文件名", "文件名称", "file_name", "filename", "name") or
                    f"仪器记录_{lane.label or '车道'}_{today_text()}.iri").strip()
    instrument_id = str(_pick(payload, "仪器编号", "仪器", "设备编号", "instrument", "device") or "").strip()
    operator = str(_pick(payload, "负责人", "检测员", "操作员", "operator", "inspector") or "").strip()
    measure_date = str(_pick(payload, "测量日期", "检测日期", "日期", "measure_date", "date") or today_text()).strip()
    remark = str(_pick(payload, "附注", "备注", "remark") or "").strip()
    content_hash = _fingerprint(lane, segments)
    received_at = now_text()

    with store.write_txn():
        files = store.rows(FILE_MODULE)
        existing = next((row for row in files if row.get("content_hash") == content_hash), None)

        if existing is not None:
            names = list(existing.get("known_file_names", [existing.get("file_name", file_name)]))
            if file_name and file_name not in names:
                names.append(file_name)
            existing["known_file_names"] = names
            existing["import_count"] = int(existing.get("import_count", 1)) + 1
            existing["last_import_at"] = received_at
            if instrument_id:
                existing.setdefault("instrument_id", instrument_id)
            store.put_records(FILE_MODULE, files)

            lane_files = [r for r in files if r.get("lane_key") == lane.key]
            rounds = store.rows(ROUND_MODULE)
            linked_round = next(
                (r for r in rounds if any(s.get("file_id") == existing["id"] for s in r.get("sources", []))
                 and r.get("status") == SIGNED_STATUS),
                None,
            )
            open_round = next(
                (r for r in rounds if r.get("lane_key") == lane.key and r.get("status") in OPEN_STATUSES),
                None,
            )
            message = (
                f"文件内容与已接收凭据 {existing['file_code']} 完全一致，"
                f"换文件名重传已识别为同一份测段文件（累计上传 {existing['import_count']} 次），"
                f"不重复建立采集依据；本车道仍只有 {len(lane_files)} 份可辨认的仪器采集依据。"
            )
            result: dict[str, Any] = {
                "ok": True,
                "message": message,
                "duplicate": True,
                "file": existing,
                "lane": {"key": lane.key, "label": lane.label},
                "files_count_lane": len(lane_files),
            }
            if open_round is not None:
                ledger = build_ledger(open_round.get("sources", []))
                result["round"] = _round_public(open_round)
                result["ledger"] = ledger
            return result

        # 全新的采集依据
        file_id = store.next_id(FILE_MODULE)
        file_code = f"RF-{file_id:04d}"
        basis_no = sum(1 for r in files if r.get("lane_key") == lane.key) + 1
        normalized_segments = []
        for index, seg in enumerate(segments, start=1):
            normalized_segments.append({
                "seq": index,
                "segment_uid": f"{file_code}-S{index:02d}",
                "start_station": seg.get("start_station") or format_station(seg["start_m"]),
                "end_station": seg.get("end_station") or format_station(seg["end_m"]),
                "start_m": seg["start_m"],
                "end_m": seg["end_m"],
                "length_m": round(seg["end_m"] - seg["start_m"], 3),
                "iri": seg["iri"],
            })
        file_row = {
            "id": file_id,
            "file_code": file_code,
            "status": "已接收",
            "pending": False,
            "abnormal": False,
            "file_name": file_name,
            "known_file_names": [file_name],
            "content_hash": content_hash,
            "lane_key": lane.key,
            "lane_label": lane.label,
            "route": lane.route,
            "direction": lane.direction,
            "lane_no": lane.lane_no,
            "instrument_id": instrument_id,
            "operator": operator,
            "measure_date": measure_date,
            "remark": remark,
            "basis_no": basis_no,
            "received_at": received_at,
            "last_import_at": received_at,
            "import_count": 1,
            "segments": normalized_segments,
        }
        files.append(file_row)
        store.put_records(FILE_MODULE, files)

        # 同步一份原测段到平整度通用台账，便于 /api/roughness 检索
        rough_rows = store.rows(ROUGH_MODULE)
        rough_entries: list[dict[str, Any]] = []
        for seg in normalized_segments:
            rough_id = store.next_id(ROUGH_MODULE)
            entry = {
                "id": rough_id,
                "status": "待确认",
                "pending": True,
                "abnormal": False,
                "测量编号": seg["segment_uid"],
                "IRI值": seg["iri"],
                "测量长度": seg["length_m"],
                "评定结果": f"仪器导入 {seg['start_station']}~{seg['end_station']}",
                "负责人": operator or "检测员",
                "附注": f"来源凭据 {file_code}（{file_name}）；{lane.label}",
                # 结构化溯源字段
                "来源类型": "仪器分段导入",
                "file_id": file_id,
                "file_code": file_code,
                "segment_uid": seg["segment_uid"],
                "车道": lane.label,
                "起点桩号": seg["start_station"],
                "终点桩号": seg["end_station"],
                "start_m": seg["start_m"],
                "end_m": seg["end_m"],
            }
            rough_rows.append(entry)
            rough_entries.append(entry)
        store.put_records(ROUGH_MODULE, rough_rows)

        rounds = store.rows(ROUND_MODULE)
        grade_rows = store.rows(GRADE_MODULE)

        target_round: dict[str, Any] | None = None
        if attach_grade_id is not None:
            grade_row = next((r for r in grade_rows if r["id"] == int(attach_grade_id)), None)
            if grade_row is None:
                raise FlatnessError(f"路况评级记录 {attach_grade_id} 不存在，无法挂接补传文件")
            target_round = next((r for r in rounds if r["id"] == grade_row.get("round_id")), None)
            if target_round is None:
                raise FlatnessError(f"评级记录 {attach_grade_id} 尚未建立分段平整度轮次")
            if target_round.get("status") == SIGNED_STATUS:
                raise FlatnessError("该轮评级已签字固化，不能再挂接补传文件；请发起新一轮评级")
            if target_round.get("lane_key") != lane.key:
                raise FlatnessError(
                    f"文件车道 {lane.label} 与评级轮次车道 {target_round.get('lane_label')} 不一致，不能挂接"
                )
        else:
            target_round = next(
                (r for r in rounds if r.get("lane_key") == lane.key and r.get("status") in OPEN_STATUSES),
                None,
            )
            if target_round is None:
                # 送审清单里可能已有检测员手工登记的同车道拟确认评级，优先复用
                candidate_grade = next(
                    (
                        g for g in grade_rows
                        if not g.get("round_id") and g.get("status") in ("草稿", "待确认")
                        and lane.matches_text(f"{g.get('路段编号','')} {g.get('附注','')}")
                    ),
                    None,
                )
                if candidate_grade is not None:
                    target_round = _create_round(
                        grade_rows, candidate_grade["id"], lane, file_row,
                        created_at=received_at, operator=operator,
                    )
                    rounds.append(target_round)
                else:
                    round_id = store.next_id(ROUND_MODULE)
                    round_code = f"PR-{round_id:04d}"
                    grade_id = store.next_id(GRADE_MODULE)
                    grade_code = f"GRAD-{round_code}"
                    grade_row = _build_grade_row(
                        grade_id, grade_code, lane, file_row, received_at, operator,
                        round_id=round_id, round_code=round_code,
                    )
                    grade_rows.append(grade_row)
                    target_round = {
                        "id": round_id,
                        "round_code": round_code,
                        "grade_id": grade_id,
                        "grade_code": grade_code,
                        "lane_key": lane.key,
                        "lane_label": lane.label,
                        "status": "拟确认",
                        "signer": "",
                        "created_at": received_at,
                        "updated_at": received_at,
                        "sources": [_source_snapshot(file_row)],
                        "ledger": build_ledger([_source_snapshot(file_row)]),
                        "decision": None,
                        "policy": "first",
                        "receipt": None,
                        "review": None,
                    }
                    rounds.append(target_round)

        # 把新文件作为采集依据加入轮次（指纹去重已保证 file_id 全新）
        if not any(s.get("file_id") == file_id for s in target_round.get("sources", [])):
            target_round.setdefault("sources", []).append(_source_snapshot(file_row))
            target_round["ledger"] = build_ledger(target_round["sources"])
            target_round["updated_at"] = received_at
            target_round["has_supplement"] = len(target_round["sources"]) > 1

        # 同步送审清单评级行的摘要与状态
        grade_row = next((g for g in grade_rows if g["id"] == target_round.get("grade_id")), None)
        if grade_row is not None:
            ledger = target_round["ledger"]
            grade_row["round_id"] = target_round["id"]
            grade_row["round_code"] = target_round["round_code"]
            grade_row["status"] = "待确认"
            grade_row["pending"] = True
            grade_row["abnormal"] = bool(target_round.get("status") == "退回核对")
            grade_row["附注"] = (
                f"轮次 {target_round['round_code']} 已纳入 {len(target_round['sources'])} 份仪器凭据；"
                f"并集有效长度 {ledger['effective_length_m']:g} 米，"
                f"重叠 {ledger['overlap_length_m']:g} 米（同一轮只计一次）；待评级员核对长度与 IRI 后签字。"
            )

        store.put_records(GRADE_MODULE, grade_rows)
        store.put_records(ROUND_MODULE, rounds)

    ledger = build_ledger([_source_snapshot(file_row)])
    lane_files = [r for r in store.rows(FILE_MODULE) if r.get("lane_key") == lane.key]
    response: dict[str, Any] = {
        "ok": True,
        "message": (
            f"仪器记录 {file_code} 已接收：{lane.label} {normalized_segments[0]['start_station']}~"
            f"{normalized_segments[-1]['end_station']}，IRI {format_iri(normalized_segments[0]['iri'])}，"
            f"长度 {sum(s['length_m'] for s in normalized_segments):g} 米。"
        ),
        "duplicate": False,
        "file": file_row,
        "roughness_entries": rough_entries,
        "lane": {"key": lane.key, "label": lane.label},
        "files_count_lane": len(lane_files),
        "coverage": {
            "lane_label": lane.label,
            "effective_length_m": ledger["effective_length_m"],
            "overlap_length_m": ledger["overlap_length_m"],
            **{k: ledger[k] for k in ("pieces", "overlaps")},
        },
    }
    # 取回挂接/新建后的轮次详情
    if attach_grade_id is not None:
        detail = get_round_detail(int(attach_grade_id))
        response["grade_id"] = int(attach_grade_id)
        response["round"] = detail["round"]
        response["ledger"] = detail["ledger"]
    else:
        rounds_now = store.rows(ROUND_MODULE)
        linked = next((r for r in rounds_now if any(s.get("file_id") == file_id for s in r.get("sources", []))), None)
        if linked is not None:
            response["grade_id"] = linked.get("grade_id")
            response["round"] = _round_public(linked)
            response["ledger"] = linked.get("ledger")
    return response


def _create_round(
    grade_rows: list[dict[str, Any]],
    grade_id: int,
    lane: LaneInfo,
    file_row: dict[str, Any],
    *,
    created_at: str,
    operator: str,
) -> dict[str, Any]:
    """把新轮次挂到一份已存在的（手工登记的）评级记录上。"""
    round_id = store.next_id(ROUND_MODULE)
    round_code = f"PR-{round_id:04d}"
    grade_row = next(g for g in grade_rows if g["id"] == grade_id)
    grade_row["round_id"] = round_id
    grade_row["round_code"] = round_code
    grade_row["status"] = "待确认"
    grade_row["pending"] = True
    grade_row["abnormal"] = False
    grade_row["负责人"] = grade_row.get("负责人") or operator or "评级员"
    grade_row["评定日期"] = today_text()
    grade_row["附注"] = (
        f"平整度分段导入同步：依据仪器凭据 {file_row['file_code']}"
        f"（{file_row['file_name']}，{file_row['segments'][0]['start_station']}~"
        f"{file_row['segments'][-1]['end_station']}，IRI {format_iri(file_row['segments'][0]['iri'])}）"
        f"生成拟确认轮次 {round_code}。"
    )
    return {
        "id": round_id,
        "round_code": round_code,
        "grade_id": grade_id,
        "grade_code": grade_row.get("评级编号", f"GRAD-{round_code}"),
        "lane_key": lane.key,
        "lane_label": lane.label,
        "status": "拟确认",
        "signer": "",
        "created_at": created_at,
        "updated_at": created_at,
        "sources": [_source_snapshot(file_row)],
        "ledger": build_ledger([_source_snapshot(file_row)]),
        "decision": None,
        "policy": "first",
        "receipt": None,
        "review": None,
    }


def _build_grade_row(
    grade_id: int,
    grade_code: str,
    lane: LaneInfo,
    file_row: dict[str, Any],
    received_at: str,
    operator: str,
    *,
    round_id: int | None,
    round_code: str = "",
) -> dict[str, Any]:
    first_seg = file_row["segments"][0]
    return {
        "id": grade_id,
        "status": "待确认",
        "pending": True,
        "abnormal": False,
        "评级编号": grade_code,
        "路段编号": lane.label,
        "评定等级": "待签字确认",
        "评定日期": today_text(),
        "负责人": operator or "评级员",
        "附注": (
            f"平整度分段导入同步：依据仪器凭据 {file_row['file_code']}"
            f"（{file_row['file_name']}，{first_seg['start_station']}~{first_seg['end_station']}，"
            f"IRI {format_iri(first_seg['iri'])}，{first_seg['length_m']:g} 米）生成拟确认轮次。"
        ),
        "round_id": round_id,
        "round_code": round_code,
    }


# ---------------------------------------------------------------------------
# 补传挂接（评级员打开拟确认记录后上传）
# ---------------------------------------------------------------------------

def supplement_to_grade(grade_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    detail = get_round_detail(int(grade_id))
    round_row = detail["round"]
    if round_row.get("status") == SIGNED_STATUS:
        raise FlatnessError("该轮评级已签字，回执已固化；补传文件请发起新一轮评级")
    payload = dict(payload or {})
    payload.setdefault("attach_grade_id", int(grade_id))
    # import_instrument 只认关键字参数 attach_grade_id，这里通过专用参数传入
    return import_instrument(payload, attach_grade_id=int(grade_id))


# ---------------------------------------------------------------------------
# 签字回执与重新核对
# ---------------------------------------------------------------------------

def sign_round_by_grade(grade_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    detail = get_round_detail(int(grade_id))
    grade = detail["grade"]
    round_row = detail["round"]
    rounds = store.rows(ROUND_MODULE)
    round_obj = next(r for r in rounds if r["id"] == round_row["id"])

    # 幂等：已签字的轮次重复提交签字，原样返回固化回执
    if round_obj.get("status") == SIGNED_STATUS and round_obj.get("receipt"):
        return {
            "ok": True,
            "already_signed": True,
            "message": f"轮次 {round_obj['round_code']} 已签字，回执已固化，不重复计轮。",
            "grade": grade,
            "round": _round_public(round_obj),
            "receipt": round_obj["receipt"],
        }

    ledger = build_ledger(round_obj.get("sources", []))
    decisions = payload.get("decision") or payload.get("decisions") or {}
    if isinstance(decisions, str):
        try:
            decisions = json.loads(decisions)
        except json.JSONDecodeError:
            decisions = {}
    policy = str(payload.get("policy") or round_obj.get("policy") or "first")
    try:
        resolved = resolve_adoptions(ledger, decisions=decisions if isinstance(decisions, dict) else {}, policy=policy)
    except ValueError as exc:
        raise FlatnessError(str(exc)) from exc

    adopted_segments = merge_adopted_segments(resolved)
    effective_length = round(sum(p["length_m"] for p in resolved), 3)
    overlap_ledger = []
    for piece in resolved:
        if not piece["overlap"]:
            continue
        adopted = piece["adopted"]
        alt_text = "、".join(
            f"{c['file_code']}（{c['file_name']}，IRI {format_iri(c['iri'])}）"
            for c in piece["alternatives"]
        )
        overlap_ledger.append({
            "key": piece["key"],
            "range_text": piece["range_text"],
            "start_m": piece["start_m"],
            "end_m": piece["end_m"],
            "length_m": piece["length_m"],
            "adopted_version": adopted,
            "other_versions": piece["alternatives"],
            "note": (
                f"重叠 {piece['length_m']:g} 米在同一轮评级中只计一次：本轮已采纳版本为 "
                f"{adopted['file_code']}（{adopted['file_name']}）的 IRI {format_iri(adopted['iri'])}；"
                f"另一次测得版本为 {alt_text}，旧读数与采用值均可分别回查。"
            ),
        })

    weighted = weighted_iri(resolved)
    suggested_letter, suggested_label = suggest_grade(weighted)
    grade_letter = str(payload.get("grade") or payload.get("评定等级") or suggested_letter).strip()
    signer = str(payload.get("signer") or payload.get("签字人") or grade.get("负责人") or "评级员").strip()
    remark = str(payload.get("remark") or payload.get("备注") or "").strip()
    signed_at = now_text()
    receipt_id = f"RC-{round_obj['round_code'].replace('PR-', '')}"

    receipt = {
        "receipt_id": receipt_id,
        "round_id": round_obj["id"],
        "round_code": round_obj["round_code"],
        "grade_id": int(grade["id"]),
        "grade_code": grade.get("评级编号"),
        "lane_key": round_obj["lane_key"],
        "lane_label": round_obj["lane_label"],
        "signer": signer,
        "signed_at": signed_at,
        "status": SIGNED_STATUS,
        "policy": policy,
        "decisions": decisions if isinstance(decisions, dict) else {},
        "effective_length_m": effective_length,
        "overlap_length_m": ledger["overlap_length_m"],
        "weighted_iri": weighted,
        "suggested_grade": f"{suggested_letter}（{suggested_label}）",
        "adopted_grade": grade_letter,
        "adopted_segments": adopted_segments,
        "ledger_pieces": [
            {
                "key": p["key"],
                "range_text": p["range_text"],
                "length_m": p["length_m"],
                "iri": p["adopted"]["iri"],
                "source_file_code": p["adopted"]["file_code"],
                "source_file_id": p["adopted"]["file_id"],
                "source_segment_uid": p["adopted"]["segment_uid"],
                "overlap": p["overlap"],
            }
            for p in resolved
        ],
        "overlap_ledger": overlap_ledger,
        "source_files": [
            {
                "file_id": s["file_id"],
                "file_code": s["file_code"],
                "file_name": s["file_name"],
                "known_file_names": s.get("known_file_names", [s["file_name"]]),
                "basis_no": s["basis_no"],
                "content_hash": s["content_hash"],
                "received_at": s.get("received_at"),
            }
            for s in round_obj["sources"]
        ],
        "remark": remark,
        "reconstruction": (
            f"本轮共采纳 {len(adopted_segments)} 段、有效长度 {effective_length:g} 米；"
            + (
                f"其中重叠 {ledger['overlap_length_m']:g} 米只计一次，"
                + "；".join(
                    f"{o['range_text']} 采用 {o['adopted_version']['file_code']} "
                    f"IRI {format_iri(o['adopted_version']['iri'])}"
                    for o in overlap_ledger
                )
                + "。"
                if overlap_ledger else "各测段无重叠。"
            )
        ),
    }

    round_obj["status"] = SIGNED_STATUS
    round_obj["signed_at"] = signed_at
    round_obj["signer"] = signer
    round_obj["policy"] = policy
    round_obj["decision"] = decisions if isinstance(decisions, dict) else {}
    round_obj["receipt"] = receipt
    round_obj["ledger"] = ledger
    round_obj["updated_at"] = signed_at
    store.put_records(ROUND_MODULE, rounds)

    grade_rows = store.rows(GRADE_MODULE)
    grade_row = next(g for g in grade_rows if g["id"] == int(grade["id"]))
    grade_row["status"] = "已确认"
    grade_row["pending"] = False
    grade_row["abnormal"] = False
    grade_row["评定等级"] = grade_letter
    grade_row["评定日期"] = today_text()
    summary = receipt["reconstruction"]
    if remark:
        summary += f" 签字备注：{remark}"
    grade_row["附注"] = summary
    grade_row["receipt_id"] = receipt_id
    store.put_records(GRADE_MODULE, grade_rows)

    return {
        "ok": True,
        "already_signed": False,
        "message": f"签字完成：轮次 {round_obj['round_code']} 已确认，签字回执 {receipt_id} 已固化，可还原每段长度与 IRI。",
        "grade": grade_row,
        "round": _round_public(round_obj),
        "receipt": receipt,
    }


def recheck_round_by_grade(grade_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    detail = get_round_detail(int(grade_id))
    grade = detail["grade"]
    round_row = detail["round"]
    if round_row.get("status") == SIGNED_STATUS:
        raise FlatnessError("已签评级不能直接退回；如需重新核对请发起新一轮评级")
    reason = str(payload.get("reason") or payload.get("remark") or "评级员要求重新核对仪器测段").strip()
    signer = str(payload.get("signer") or grade.get("负责人") or "评级员").strip()
    at = now_text()

    rounds = store.rows(ROUND_MODULE)
    round_obj = next(r for r in rounds if r["id"] == round_row["id"])
    round_obj["status"] = "退回核对"
    round_obj["review"] = {"reason": reason, "signer": signer, "at": at}
    round_obj["updated_at"] = at
    store.put_records(ROUND_MODULE, rounds)

    grade_rows = store.rows(GRADE_MODULE)
    grade_row = next(g for g in grade_rows if g["id"] == int(grade["id"]))
    grade_row["status"] = "待确认"
    grade_row["pending"] = True
    grade_row["abnormal"] = True
    grade_row["附注"] = f"【要求重新核对】{reason}（{signer} {at}）；请回查仪器测段凭据后再签字。"
    store.put_records(GRADE_MODULE, grade_rows)

    return {
        "ok": True,
        "message": f"轮次 {round_obj['round_code']} 已退回重新核对：{reason}",
        "grade": grade_row,
        "round": _round_public(round_obj),
    }
