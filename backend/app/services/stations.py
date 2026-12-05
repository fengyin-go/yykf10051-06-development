"""桩号解析、车道归一化与重叠测段台账的纯函数。

平整度分段导入的所有长度计算都集中在这里：桩号统一换算成米，
重叠区间按端点切分成 elementary pieces，保证重叠 50 米在同一轮
评级中只计一次，同时保留每一份仪器读数的候选凭据。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# 桩号
# ---------------------------------------------------------------------------

_STATION_RE = re.compile(
    r"^\s*(?:[A-Za-z]{0,4})?\s*(\d+(?:\.\d+)?)\s*[+＋]\s*(\d+(?:\.\d+)?)\s*m?\s*$"
)
_PLAIN_METERS_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:m|米)?\s*$")
_PREFIX_RE = re.compile(r"^\s*([A-Za-z]{0,6}\d+(?:\.\d+)?)\s*[+＋]")


def parse_station(value: Any) -> float | None:
    """把 ``K6+150`` / ``k6+150.5`` / ``6150`` 之类的桩号换算为绝对米数。

    无法识别时返回 None，由调用方决定报错或兜底。
    """
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    match = _STATION_RE.match(text)
    if match:
        km = float(match.group(1))
        meters = float(match.group(2))
        return round(km * 1000.0 + meters, 3)
    match = _PLAIN_METERS_RE.match(text)
    if match:
        return round(float(match.group(1)), 3)
    return None


def format_station(meters: float | int | None) -> str:
    """把米数格式化为 ``K6+150`` 形式（整数米不带小数）。"""
    if meters is None:
        return "—"
    total = round(float(meters), 3)
    km = int(total // 1000)
    rest = total - km * 1000
    if abs(rest - round(rest)) < 1e-6:
        return f"K{km}+{int(round(rest)):03d}"
    return f"K{km}+{rest:06.3f}"


def station_prefix(value: Any) -> str:
    """从桩号文本里取路线前缀，如 ``K6+000`` -> ``K6``。"""
    if value is None:
        return ""
    match = _PREFIX_RE.match(str(value))
    return match.group(1).upper() if match else ""


def parse_range_text(text: str) -> tuple[float, float] | None:
    """解析 ``K6+000~K6+200`` / ``K6+000-K6+200`` / ``K6+000 至 K6+200``。"""
    if not text:
        return None
    tokens = re.findall(r"[A-Za-z]{0,4}\d+(?:\.\d+)?\s*[+＋]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?", str(text))
    stations = [parse_station(t) for t in tokens]
    stations = [s for s in stations if s is not None]
    if len(stations) >= 2:
        return min(stations[0], stations[1]), max(stations[0], stations[1])
    return None


def parse_iri(value: Any) -> float:
    """IRI 读数转 float；兼容 ``2.0 m/km`` 之类带单位的写法。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if value is None:
        raise ValueError("IRI 值为空")
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    if not match:
        raise ValueError(f"无法识别 IRI 值：{value!r}")
    return round(float(match.group(0)), 3)


def format_iri(value: Any) -> str:
    """IRI 展示：整数读数保留一位小数（2.0），其余按有效数字输出（2.25）。"""
    try:
        number = round(float(value), 3)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return f"{number:.1f}"
    return f"{number:g}"


# ---------------------------------------------------------------------------
# 车道归一化
# ---------------------------------------------------------------------------

_DIRECTION_ALIASES: dict[str, str] = {
    "东行": "东行", "向东": "东行", "东向": "东行", "east": "东行",
    "eastbound": "东行", "eb": "东行", "e": "东行", "上行东": "东行",
    "西行": "西行", "向西": "西行", "西向": "西行", "west": "西行",
    "westbound": "西行", "wb": "西行", "w": "西行",
    "南行": "南行", "向南": "南行", "south": "南行", "southbound": "南行", "sb": "南行",
    "北行": "北行", "向北": "北行", "north": "北行", "northbound": "北行", "nb": "北行",
}

_OTHER_DIRECTIONS = {"东行": "西行", "西行": "东行", "南行": "北行", "北行": "南行"}


def normalize_lane_text(value: Any) -> str:
    """归一化车道检索文本：去掉空格、管道、分隔符并小写，便于 K6东行 匹配 K6|东行| / K6 东行。"""
    return re.sub(r"[\s|｜/\\_\-—:：、]+", "", str(value or "")).casefold()


def lane_query_matches(query: str | None, *haystacks: Any) -> bool:
    if not query:
        return True
    needle = normalize_lane_text(query)
    if not needle:
        return True
    return any(needle in normalize_lane_text(hay) for hay in haystacks)


def canonical_direction(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    low = text.lower().replace(" ", "")
    if low in _DIRECTION_ALIASES:
        return _DIRECTION_ALIASES[low]
    for canonical in ("东行", "西行", "南行", "北行"):
        if canonical in text:
            return canonical
    for alias, canonical in _DIRECTION_ALIASES.items():
        if alias not in ("e", "w", "s", "n") and alias in low:
            return canonical
    return text


@dataclass(frozen=True)
class LaneInfo:
    route: str = ""
    direction: str = ""
    lane_no: str = ""

    @property
    def key(self) -> str:
        return "|".join([self.route or "未注明路线", self.direction or "方向未注明", self.lane_no])

    @property
    def label(self) -> str:
        parts = [self.route, self.direction]
        if self.lane_no:
            parts.append(f"{self.lane_no}车道")
        return " ".join(p for p in parts if p) or "未注明车道"

    def matches_text(self, text: str) -> bool:
        """判断评级记录里的路段编号/附注文本是否描述本车道。"""
        if not text:
            return False
        hay = str(text)
        score = 0
        if self.route and self.route.upper() in hay.upper():
            score += 2
        if self.direction:
            if self.direction in hay:
                score += 2
            other = _OTHER_DIRECTIONS.get(self.direction)
            if other and other in hay and self.direction not in hay:
                return False
        if self.lane_no and re.search(rf"(?<!\d){re.escape(str(self.lane_no))}(?!\d)", hay):
            score += 1
        return score >= 2


def _pick(payload: dict[str, Any], *keys: str) -> Any:
    """按给定别名取字段，先精确匹配再做大小写不敏感匹配。"""
    for key in keys:
        if key in payload and str(payload.get(key) or "").strip() != "":
            return payload[key]
    lowered = {str(k).casefold(): v for k, v in payload.items()}
    for key in keys:
        value = lowered.get(key.casefold())
        if value is not None and str(value or "").strip() != "":
            return value
    return None


def resolve_lane(payload: dict[str, Any], segments: Iterable[dict[str, Any]] | None = None) -> LaneInfo:
    """从上传报文里识别路线/方向/车道号；缺失的路线可由桩号前缀推断。"""
    route = _pick(payload, "路线编号", "路线", "路段编号", "路段", "路线名称", "route", "road", "highway")
    direction_raw = _pick(payload, "方向", "车道方向", "行车方向", "direction", "dir")
    lane_no = _pick(payload, "车道号", "车道编号", "lane_no", "laneNo", "lane")
    combined_lane = _pick(payload, "车道", "lane")

    route_text = str(route).strip() if route is not None else ""
    direction = canonical_direction(direction_raw)

    # “K6东行” 这类合并写法可能出现在车道字段里。
    if combined_lane is not None:
        combined = str(combined_lane).strip()
        if not direction:
            direction = canonical_direction(combined)
        if not route_text:
            prefix = station_prefix(combined)
            if prefix:
                route_text = prefix
            else:
                match = re.search(r"[A-Za-z]{0,4}\d+(?:\.\d+)?", combined)
                if match and not canonical_direction(combined):
                    route_text = match.group(0).upper()
        lane_match = re.search(r"(?:^|[^\d])(\d{1,2})\s*车道", combined)
        if not lane_no and lane_match:
            lane_no = lane_match.group(1)
        # 合并字段本身可能就是 “东行”，不要把它当车道号。
        if lane_no is not None and canonical_direction(str(lane_no)) == str(lane_no).strip() and not re.search(r"\d", str(lane_no)):
            lane_no = ""

    if not route_text and segments:
        for seg in segments:
            prefix = station_prefix(seg.get("start_station")) or station_prefix(seg.get("end_station"))
            if prefix:
                route_text = prefix
                break

    if lane_no is None:
        lane_no = ""
    return LaneInfo(route=route_text.upper(), direction=direction, lane_no=str(lane_no).strip())


# ---------------------------------------------------------------------------
# 测段与重叠台账
# ---------------------------------------------------------------------------

@dataclass
class SegmentReading:
    segment_uid: str
    file_id: int
    file_code: str
    file_name: str
    basis_no: int
    seq: int
    start_station: str
    end_station: str
    start_m: float
    end_m: float
    iri: float

    @property
    def length_m(self) -> float:
        return round(self.end_m - self.start_m, 3)

    def candidate(self) -> dict[str, Any]:
        return {
            "file_id": self.file_id,
            "file_code": self.file_code,
            "file_name": self.file_name,
            "basis_no": self.basis_no,
            "segment_uid": self.segment_uid,
            "seq": self.seq,
            "start_station": self.start_station or format_station(self.start_m),
            "end_station": self.end_station or format_station(self.end_m),
            "start_m": self.start_m,
            "end_m": self.end_m,
            "length_m": self.length_m,
            "iri": self.iri,
        }


def _round3(value: float) -> float:
    return round(float(value) + 0.0, 3)


def build_ledger(sources: list[dict[str, Any]]) -> dict[str, Any]:
    """把若干份仪器文件的测段切成最小区间并计算重叠台账。

    返回 pieces（按端点切分的 elementary pieces）、有效长度（并集，
    重叠只算一次）、重叠长度与重叠明细。
    """
    readings: list[SegmentReading] = []
    for source in sources:
        source_id = int(source.get("id") or source.get("file_id") or 0)
        for seg in source.get("segments", []):
            readings.append(
                SegmentReading(
                    segment_uid=seg.get("segment_uid") or f"{source.get('file_code')}-S{seg.get('seq', 1)}",
                    file_id=source_id,
                    file_code=source.get("file_code") or f"RF-{source_id:04d}",
                    file_name=source.get("file_name") or "",
                    basis_no=int(source.get("basis_no") or 1),
                    seq=int(seg.get("seq") or 1),
                    start_station=str(seg.get("start_station") or ""),
                    end_station=str(seg.get("end_station") or ""),
                    start_m=_round3(seg["start_m"]),
                    end_m=_round3(seg["end_m"]),
                    iri=parse_iri(seg["iri"]),
                )
            )

    endpoints = sorted({r.start_m for r in readings} | {r.end_m for r in readings})
    pieces: list[dict[str, Any]] = []
    for index in range(len(endpoints) - 1):
        start_m, end_m = endpoints[index], endpoints[index + 1]
        if end_m <= start_m:
            continue
        covering = [
            r for r in readings
            if r.start_m <= start_m + 1e-9 and r.end_m >= end_m - 1e-9
        ]
        if not covering:
            continue
        covering.sort(key=lambda r: (r.basis_no, r.file_id, r.seq))
        pieces.append(
            {
                "key": f"{int(round(start_m))}-{int(round(end_m))}"
                if abs(start_m - round(start_m)) < 1e-6 and abs(end_m - round(end_m)) < 1e-6
                else f"{start_m:.3f}-{end_m:.3f}",
                "seq": len(pieces) + 1,
                "start_m": start_m,
                "end_m": end_m,
                "start_station": format_station(start_m),
                "end_station": format_station(end_m),
                "range_text": f"{format_station(start_m)}~{format_station(end_m)}",
                "length_m": _round3(end_m - start_m),
                "overlap": len(covering) >= 2,
                "candidates": [r.candidate() for r in covering],
            }
        )

    effective_length = _round3(sum(p["length_m"] for p in pieces))
    overlap_pieces = [p for p in pieces if p["overlap"]]
    overlap_length = _round3(sum(p["length_m"] for p in overlap_pieces))

    overlaps: list[dict[str, Any]] = []
    for piece in overlap_pieces:
        overlaps.append(
            {
                "key": piece["key"],
                "range_text": piece["range_text"],
                "start_m": piece["start_m"],
                "end_m": piece["end_m"],
                "length_m": piece["length_m"],
                "readings": piece["candidates"],
            }
        )

    return {
        "pieces": pieces,
        "effective_length_m": effective_length,
        "overlap_length_m": overlap_length,
        "overlaps": overlaps,
        "segment_count": len(readings),
        "file_count": len(sources),
    }


def choose_piece_adoption(
    piece: dict[str, Any],
    decision: Any = None,
    policy: str = "first",
) -> dict[str, Any]:
    """为一个 elementary piece 选择本轮采纳的读数候选。

    ``decision`` 可以是 file_id / file_code / segment_uid，也可以是
    候选 dict；显式选择必须落在该段的候选凭据内。
    """
    candidates = piece["candidates"]
    chosen = None
    if decision not in (None, "", {}):
        wanted = decision
        if isinstance(wanted, dict):
            wanted = wanted.get("file_id") or wanted.get("segment_uid") or wanted.get("file_code")
        wanted_text = str(wanted)
        for cand in candidates:
            if wanted_text in {
                str(cand["file_id"]),
                str(cand["file_code"]),
                str(cand["segment_uid"]),
            }:
                chosen = cand
                break
        if chosen is None:
            raise ValueError(
                f"重叠段 {piece['range_text']} 的采纳来源 {wanted_text!r} 不在仪器凭据候选中"
            )
    if chosen is None:
        if policy in ("latest", "supplement", "newest", "last"):
            chosen = max(candidates, key=lambda c: (c["basis_no"], c["file_id"]))
        else:  # first / earliest：默认沿用首次采集依据
            chosen = min(candidates, key=lambda c: (c["basis_no"], c["file_id"]))
    return chosen


def resolve_adoptions(
    ledger: dict[str, Any],
    decisions: dict[str, Any] | None = None,
    policy: str = "first",
) -> list[dict[str, Any]]:
    """给台账每一段落定采纳版本，返回带 adopted/alternative 标记的 pieces。"""
    decisions = decisions or {}
    resolved: list[dict[str, Any]] = []
    for piece in ledger["pieces"]:
        chosen = choose_piece_adoption(piece, decisions.get(piece["key"]), policy)
        item = dict(piece)
        item["adopted"] = chosen
        item["alternatives"] = [c for c in piece["candidates"] if c != chosen]
        resolved.append(item)
    return resolved


def merge_adopted_segments(resolved_pieces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把相邻且来自同一份仪器测段的采纳切片合并成“本轮采用的每段”。"""
    merged: list[dict[str, Any]] = []
    for piece in resolved_pieces:
        adopted = piece["adopted"]
        overlap = piece["overlap"]
        if merged and merged[-1]["segment_uid"] == adopted["segment_uid"] and abs(
            merged[-1]["end_m"] - piece["start_m"]
        ) < 1e-6:
            target = merged[-1]
            target["end_m"] = piece["end_m"]
            target["end_station"] = piece["end_station"]
            target["length_m"] = _round3(target["end_m"] - target["start_m"])
            target["range_text"] = f"{target['start_station']}~{target['end_station']}"
            target["contains_overlap"] = target["contains_overlap"] or overlap
            target["overlap_piece_keys"].append(piece["key"])
        else:
            merged.append(
                {
                    "segment_uid": adopted["segment_uid"],
                    "file_id": adopted["file_id"],
                    "file_code": adopted["file_code"],
                    "file_name": adopted["file_name"],
                    "basis_no": adopted["basis_no"],
                    "iri": adopted["iri"],
                    "start_m": piece["start_m"],
                    "end_m": piece["end_m"],
                    "start_station": piece["start_station"],
                    "end_station": piece["end_station"],
                    "range_text": f"{piece['start_station']}~{piece['end_station']}",
                    "length_m": piece["length_m"],
                    "contains_overlap": overlap,
                    "overlap_piece_keys": [piece["key"]] if overlap else [],
                }
            )
    for index, item in enumerate(merged, start=1):
        item["seq"] = index
    return merged


def weighted_iri(adopted_pieces: list[dict[str, Any]]) -> float:
    total_length = sum(p["length_m"] for p in adopted_pieces)
    if total_length <= 0:
        return 0.0
    return round(sum(p["length_m"] * float(p["adopted"]["iri"]) for p in adopted_pieces) / total_length, 3)


def suggest_grade(iri: float) -> tuple[str, str]:
    """按加权 IRI 给一个确定性的建议等级（最终等级由评级员签字确认）。"""
    if iri <= 2.0:
        return "A", "优"
    if iri <= 3.0:
        return "B", "良"
    if iri <= 4.0:
        return "C", "中"
    return "D", "次/差"
