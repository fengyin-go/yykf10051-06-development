"""仪器记录文件文本解析：支持 JSON / CSV / 空格分隔的桩号读数文本。

前端可以把仪器导出的文件读成文本随 JSON 上传（环境不依赖
python-multipart）；解析失败时给出可读的中文错误。
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from app.services.stations import parse_iri, parse_station, station_prefix

_START_KEYS = {"起点桩号", "起点", "桩号起点", "start_station", "start", "begin", "begin_station", "startstation"}
_END_KEYS = {"终点桩号", "终点", "桩号终点", "end_station", "end", "finish", "endstation"}
_IRI_KEYS = {"iri值", "iri", "国际平整度指数", "平整度iri", "iri（m/km）", "iri(m/km)"}
_LANE_KEYS = {"车道", "车道号", "车道方向", "方向", "路线", "路线编号", "路段编号", "lane", "direction", "route"}


class InstrumentParseError(ValueError):
    pass


def _header_key(name: str) -> str:
    return re.sub(r"[\s_\-（）()单位]", "", str(name).casefold())


def _find_key(row: dict[str, Any], candidates: set[str]) -> Any:
    normalized = {_header_key(k): v for k, v in row.items()}
    for cand in candidates:
        hit = normalized.get(_header_key(cand))
        if hit is not None and str(hit).strip() != "":
            return hit
    # 宽松包含匹配
    for key, value in normalized.items():
        if value is not None and any(_header_key(c) in key or key in _header_key(c) for c in candidates):
            if str(value).strip():
                return value
    return None


def _segment_from_mapping(row: dict[str, Any], seq: int) -> dict[str, Any] | None:
    start_raw = _find_key(row, _START_KEYS)
    end_raw = _find_key(row, _END_KEYS)
    iri_raw = _find_key(row, _IRI_KEYS)
    if start_raw is None or end_raw is None or iri_raw is None:
        return None
    start_m = parse_station(start_raw)
    end_m = parse_station(end_raw)
    if start_m is None or end_m is None or end_m <= start_m:
        raise InstrumentParseError(f"第 {seq} 行测段桩号无效：{start_raw!r} → {end_raw!r}")
    try:
        iri = parse_iri(iri_raw)
    except ValueError as exc:
        raise InstrumentParseError(f"第 {seq} 行 IRI 无效：{iri_raw!r}") from exc
    return {
        "seq": seq,
        "start_station": str(start_raw).strip(),
        "end_station": str(end_raw).strip(),
        "start_m": start_m,
        "end_m": end_m,
        "iri": iri,
    }


def _parse_json(text: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    meta: dict[str, Any] = {}
    raw_segments: list[Any] = []
    if isinstance(data, list):
        raw_segments = data
    elif isinstance(data, dict):
        for key in ("segments", "测段", "测段列表", "records", "读数"):
            if isinstance(data.get(key), list):
                raw_segments = data[key]
                break
        else:
            # 单测段报文本身
            if any(k in data for k in ("起点桩号", "start_station", "start")):
                raw_segments = [data]
        for key in ("文件名", "文件名称", "file_name", "filename", "车道", "方向", "路线编号",
                    "路线", "测量日期", "仪器编号", "负责人"):
            if key in data:
                meta[key] = data[key]
    segments: list[dict[str, Any]] = []
    for index, item in enumerate(raw_segments, start=1):
        if isinstance(item, dict):
            seg = _segment_from_mapping(item, index)
            if seg is None:
                # 可能是 {start_m,end_m,iri} 之类
                seg = _segment_from_mapping(
                    {
                        "起点桩号": item.get("start_m") or item.get("start"),
                        "终点桩号": item.get("end_m") or item.get("end"),
                        "IRI值": item.get("iri") or item.get("IRI"),
                    },
                    index,
                )
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            seg = {
                "seq": index,
                "start_station": str(item[0]),
                "end_station": str(item[1]),
                "start_m": parse_station(item[0]),
                "end_m": parse_station(item[1]),
                "iri": parse_iri(item[2]),
            }
        else:
            continue
        if seg is not None:
            segments.append(seg)
    return meta, segments


def _parse_csv(text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise InstrumentParseError("CSV 文件缺少表头")
    segments: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    for index, row in enumerate(reader, start=1):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        seg = _segment_from_mapping(row, index)
        if seg is None:
            raise InstrumentParseError(
                "CSV 表头需要包含 起点桩号、终点桩号、IRI值 列（或 start/end/iri）"
            )
        segments.append(seg)
        for key in _LANE_KEYS:
            if key in row and str(row[key] or "").strip():
                meta.setdefault(key, row[key])
    return meta, segments


def _parse_lines(text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    segments: list[dict[str, Any]] = []
    for index, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        tokens = [t for t in re.split(r"[,\t;，；\s]+", line) if t]
        station_tokens = [t for t in tokens if parse_station(t) is not None and re.search(r"[+＋]", t)]
        numbers = []
        for token in tokens:
            try:
                numbers.append(parse_iri(token))
            except ValueError:
                pass
        if len(station_tokens) >= 2 and numbers:
            start_raw, end_raw = station_tokens[0], station_tokens[1]
            start_m, end_m = parse_station(start_raw), parse_station(end_raw)
            if start_m is None or end_m is None or end_m <= start_m:
                raise InstrumentParseError(f"第 {index} 行测段桩号无效：{line}")
            segments.append({
                "seq": len(segments) + 1,
                "start_station": start_raw,
                "end_station": end_raw,
                "start_m": start_m,
                "end_m": end_m,
                "iri": numbers[-1],
            })
    if not segments:
        raise InstrumentParseError(
            "无法识别仪器文件内容：请使用包含 起点桩号,终点桩号,IRI值 的 CSV/JSON，"
            "或每行 “K6+000 K6+200 2.0” 的文本"
        )
    return {}, segments


def parse_instrument_file(file_name: str | None, content: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """返回 (报文元数据, 标准化测段列表)。"""
    if content is None or not str(content).strip():
        raise InstrumentParseError("仪器文件内容为空")
    text = str(content).lstrip("﻿")
    suffix = (file_name or "").lower().rsplit(".", 1)[-1] if file_name and "." in file_name else ""

    parsed: tuple[dict[str, Any], list[dict[str, Any]]] | None = None
    if suffix == "json" or text.lstrip().startswith(("{", "[")):
        parsed = _parse_json(text)
    if parsed is None and suffix in ("csv", "tsv"):
        parsed = _parse_csv(text)
    if parsed is None and "," in text and re.search(r"[+＋]", text):
        try:
            parsed = _parse_csv(text)
        except InstrumentParseError:
            parsed = None
    if parsed is None:
        parsed = _parse_lines(text)

    meta, segments = parsed
    if not segments:
        raise InstrumentParseError("仪器文件中没有解析到有效测段")
    if file_name:
        meta.setdefault("文件名", file_name)
    # 用首段桩号前缀补路线元数据（不覆盖显式字段）
    prefix = station_prefix(segments[0].get("start_station"))
    if prefix and not any(k in meta for k in ("路线编号", "路线")):
        meta["路线"] = prefix
    return meta, segments
