# -*- coding: utf-8 -*-
"""分段平整度导入 + 重叠评级轮次的端到端业务验收（对应题面脚本）。

覆盖：
- 东行 K6+000~K6+200 IRI2.0 与 K6+150~K6+250 IRI3.0 两次上传；
- 并集完整覆盖 250 米、重叠 50 米且读数分别保留；
- 第二个文件换文件名重传仍只识别为两份采集依据；
- 首次数据自动生成只依据 A 的拟确认评级记录；
- 补传挂接后签字回执区分本轮采纳版本与另一次测得版本；
- 已签评级可还原每段长度/IRI/来源，平整度侧可检索该轮原测段；
- 退回重新核对分支与通用动作入口。
"""
from __future__ import annotations

import json

import pytest

from app.services import flatness as fd
from app.services.flatness import FlatnessError
from app.services.grade import GradeService
from app.services.roughness import RoughnessService
from app.services.stations import format_station, parse_station
from app.store import store


def _upload_a(**overrides):
    payload = {
        "文件名": "K6东行_首测_K6+000-K6+200.iri",
        "路线编号": "K6",
        "方向": "东行",
        "起点桩号": "K6+000",
        "终点桩号": "K6+200",
        "IRI值": 2.0,
        "测量日期": "2026-12-05",
        "仪器编号": "IRI-0001",
        "负责人": "检测员甲",
    }
    payload.update(overrides)
    return fd.import_instrument(payload)


def _upload_b(**overrides):
    payload = {
        "文件名": "K6东行_补传_K6+150-K6+250.iri",
        "路线编号": "K6",
        "方向": "东行",
        "起点桩号": "K6+150",
        "终点桩号": "K6+250",
        "IRI值": 3.0,
        "测量日期": "2026-12-05",
        "仪器编号": "IRI-0002",
        "负责人": "检测员乙",
    }
    payload.update(overrides)
    return fd.import_instrument(payload)


class TestK6OverlapScenario:
    def test_full_narrative(self):
        # 1) 首份文件：K6+000~K6+200，IRI 2.0，200 米
        first = _upload_a()
        assert first["ok"] is True
        assert first["duplicate"] is False
        file_a = first["file"]
        assert file_a["file_code"] == "RF-0001"
        assert file_a["basis_no"] == 1
        seg_a = file_a["segments"][0]
        assert (seg_a["start_m"], seg_a["end_m"], seg_a["length_m"], seg_a["iri"]) == (
            6000.0, 6200.0, 200.0, 2.0
        )

        # 首次数据即同步出“只依据首次数据”的拟确认评级记录
        grade_id = first["grade_id"]
        assert grade_id is not None
        detail = fd.get_round_detail(grade_id)
        grade = detail["grade"]
        round_row = detail["round"]
        assert grade["status"] == "待确认"
        assert round_row["status"] == "拟确认"
        assert len(round_row["sources"]) == 1
        assert round_row["sources"][0]["file_code"] == "RF-0001"
        assert detail["ledger"]["effective_length_m"] == 200.0
        assert detail["ledger"]["overlap_length_m"] == 0.0

        # 平整度通用台账里也能按测段编号找到原测段
        rough = store.rows("roughness")
        mirror = next(r for r in rough if r.get("segment_uid") == "RF-0001-S01")
        assert mirror["IRI值"] == 2.0 and mirror["测量长度"] == 200

        # 2) 补传文件：K6+150~K6+250，IRI 3.0
        second = _upload_b()
        assert second["ok"] is True
        assert second["duplicate"] is False
        file_b = second["file"]
        assert file_b["file_code"] == "RF-0002"
        assert file_b["basis_no"] == 2
        seg_b = file_b["segments"][0]
        assert (seg_b["start_m"], seg_b["end_m"], seg_b["length_m"], seg_b["iri"]) == (
            6150.0, 6250.0, 100.0, 3.0
        )

        # 3) 完整覆盖长度核对为 250 米；重叠 50 米，两份读数都在
        cov = fd.coverage("K6东行")
        assert cov["effective_length_m"] == 250.0
        assert cov["overlap_length_m"] == 50.0
        assert cov["file_count"] == 2
        overlap = cov["overlaps"][0]
        assert overlap["range_text"] == "K6+150~K6+200"
        assert overlap["length_m"] == 50.0
        iris = {c["file_code"]: c["iri"] for c in overlap["readings"]}
        assert iris == {"RF-0001": 2.0, "RF-0002": 3.0}

        # 补传自动挂到打开中的同一轮
        detail = fd.get_round_detail(grade_id)
        assert detail["round"]["id"] == round_row["id"]
        assert len(detail["round"]["sources"]) == 2
        ledger = detail["ledger"]
        keys = [p["key"] for p in ledger["pieces"]]
        assert keys == ["6000-6150", "6150-6200", "6200-6250"]
        overlap_piece = next(p for p in ledger["pieces"] if p["key"] == "6150-6200")
        assert overlap_piece["overlap"] is True and len(overlap_piece["candidates"]) == 2

        # 4) 第二个文件换文件名重传：内容指纹一致 -> 不新增采集依据/轮次读数
        renamed = _upload_b(文件名="K6东行_补传_换了个名字.iri")
        assert renamed["ok"] is True
        assert renamed["duplicate"] is True
        assert renamed["file"]["id"] == file_b["id"]
        assert renamed["file"]["file_code"] == "RF-0002"
        assert "K6东行_补传_换了个名字.iri" in renamed["file"]["known_file_names"]
        assert "K6东行_补传_K6+150-K6+250.iri" in renamed["file"]["known_file_names"]
        files_resp = fd.list_files(lane="K6东行")
        assert files_resp["total"] == 2  # 仍只有两轮可辨认采集依据
        rounds_resp = fd.list_rounds(lane="K6东行")
        assert rounds_resp["total"] == 1  # 同一评级轮次

        # 同一份文件再次重传（原名）也幂等
        again = _upload_b()
        assert again["duplicate"] is True and again["file"]["id"] == file_b["id"]

        # 5) 评级员签字：重叠 50 米显式采纳补传凭据 RF-0002（IRI 3.0），
        #    旧读数 RF-0001（IRI 2.0）作为另一次测得版本保留
        sign = fd.sign_round_by_grade(grade_id, {
            "signer": "评级员李工",
            "decision": {"6150-6200": "RF-0002"},
            "grade": "B",
        })
        assert sign["ok"] is True
        receipt = sign["receipt"]
        assert receipt["status"] == "已签字"
        assert receipt["effective_length_m"] == 250.0
        assert receipt["overlap_length_m"] == 50.0
        assert receipt["adopted_grade"] == "B"

        # 采纳的分段按来源凭据合并还原：A 贡献 K6+000~K6+150 共 150m/IRI2.0，
        # B 贡献 K6+150~K6+250 共 100m/IRI3.0（重叠段由 B 提供）
        adopted = receipt["adopted_segments"]
        by_code = {s["file_code"]: s for s in adopted}
        assert set(by_code) == {"RF-0001", "RF-0002"}
        assert (by_code["RF-0001"]["start_station"], by_code["RF-0001"]["end_station"],
                by_code["RF-0001"]["range_text"], by_code["RF-0001"]["length_m"], by_code["RF-0001"]["iri"]) == (
            "K6+000", "K6+150", "K6+000~K6+150", 150.0, 2.0)
        assert (by_code["RF-0002"]["start_station"], by_code["RF-0002"]["end_station"],
                by_code["RF-0002"]["range_text"], by_code["RF-0002"]["length_m"], by_code["RF-0002"]["iri"]) == (
            "K6+150", "K6+250", "K6+150~K6+250", 100.0, 3.0)
        assert by_code["RF-0002"]["contains_overlap"] is True
        assert sum(s["length_m"] for s in adopted) == 250.0

        # 回执重叠台账明确区分“本轮已采纳版本”与“另一次测得版本”
        overlap_receipt = receipt["overlap_ledger"][0]
        assert overlap_receipt["range_text"] == "K6+150~K6+200"
        assert overlap_receipt["length_m"] == 50.0
        assert overlap_receipt["adopted_version"]["file_code"] == "RF-0002"
        assert overlap_receipt["adopted_version"]["iri"] == 3.0
        assert len(overlap_receipt["other_versions"]) == 1
        other = overlap_receipt["other_versions"][0]
        assert other["file_code"] == "RF-0001" and other["iri"] == 2.0
        assert "RF-0001" in overlap_receipt["note"] and "2.0" in overlap_receipt["note"]

        # 已签评级行状态与摘要
        signed_grade = store.find("grade", grade_id)
        assert signed_grade["status"] == "已确认"
        assert signed_grade["pending"] is False
        assert signed_grade["receipt_id"] == "RC-0001"
        assert "RF-0002" in signed_grade["附注"]

        # GET 评级详情能看到固化回执与重叠来源
        detail_signed = fd.get_round_detail(grade_id)
        assert detail_signed["receipt"]["receipt_id"] == "RC-0001"
        assert detail_signed["grade"]["status"] == "已确认"

        # 通用 GradeService.get_entry 也附带 round/receipt
        svc = GradeService()
        embedded = svc.get_entry(grade_id)
        assert embedded["receipt"]["effective_length_m"] == 250.0
        assert embedded["round"]["status"] == "已签字"

        # 6) 返回平整度检索该轮原测段：按轮次号/关键词都能找回两份原测段
        by_round = fd.search_segments(round_id=detail["round"]["id"])
        assert by_round["total"] == 2
        codes = {s["segment_uid"] for s in by_round["items"]}
        assert codes == {"RF-0001-S01", "RF-0002-S01"}
        by_keyword = fd.search_segments(keyword="PR-0001")
        assert by_keyword["total"] == 2
        by_station = fd.search_segments(keyword="K6+150")
        assert {s["file_code"] for s in by_station["items"]} == {"RF-0002"}

        # 签字幂等：重复签字返回同一回执，不产生第二轮
        resign = fd.sign_round_by_grade(grade_id, {"signer": "重复提交"})
        assert resign["already_signed"] is True
        assert resign["receipt"]["signer"] == "评级员李工"
        assert fd.list_rounds(lane="K6东行")["total"] == 1

    def test_default_first_policy_keeps_first_reading_for_overlap(self):
        a = _upload_a(路线编号="K7", 方向="西行", 文件名="K7西A.iri",
                      起点桩号="K7+000", 终点桩号="K7+200", IRI值=2.2)
        b = _upload_b(路线编号="K7", 方向="西行", 文件名="K7西B.iri",
                     起点桩号="K7+150", 终点桩号="K7+250", IRI值=3.4)
        gid = a["grade_id"]
        result = fd.sign_round_by_grade(gid, {"signer": "王评级"})  # 默认 first
        receipt = result["receipt"]
        overlap = receipt["overlap_ledger"][0]
        # K7 车道在共享库中紧随 K6 场景之后：文件编号为 RF-0003/RF-0004，轮次 PR-0002
        assert overlap["adopted_version"]["file_code"] == "RF-0003"
        assert overlap["adopted_version"]["iri"] == 2.2
        assert overlap["other_versions"][0]["file_code"] == "RF-0004"
        adopted = {s["file_code"]: s for s in receipt["adopted_segments"]}
        assert adopted["RF-0003"]["length_m"] == 200.0 and adopted["RF-0003"]["iri"] == 2.2
        assert adopted["RF-0004"]["length_m"] == 50.0 and adopted["RF-0004"]["iri"] == 3.4
        assert receipt["weighted_iri"] == round((200 * 2.2 + 50 * 3.4) / 250, 3)

    def test_explicit_bad_decision_rejected(self):
        a = _upload_a(路线编号="K8", 方向="南行", 文件名="K8南A.iri",
                     起点桩号="K8+000", 终点桩号="K8+200", IRI值=1.8)
        _upload_b(路线编号="K8", 方向="南行", 文件名="K8南B.iri",
                  起点桩号="K8+150", 终点桩号="K8+250", IRI值=2.8)
        with pytest.raises(FlatnessError):
            fd.sign_round_by_grade(a["grade_id"], {"decision": {"8150-8200": "RF-9999"}})

    def test_recheck_branch_and_generic_action(self):
        a = _upload_a(路线编号="K9", 方向="北行", 文件名="K9北A.iri",
                      起点桩号="K9+000", 终点桩号="K9+200", IRI值=2.5)
        gid = a["grade_id"]
        recheck = fd.recheck_round_by_grade(gid, {"reason": "重叠段读数疑似漂移", "signer": "赵评级"})
        assert recheck["ok"] is True
        assert recheck["round"]["status"] == "退回核对"
        grade_row = store.find("grade", gid)
        assert grade_row["abnormal"] is True and "要求重新核对" in grade_row["附注"]

        # 退回后仍可补传并最终签字
        b = _upload_b(路线编号="K9", 方向="北行", 文件名="K9北B.iri",
                      起点桩号="K9+150", 终点桩号="K9+250", IRI值=2.9)
        assert b["grade_id"] == gid
        sign = fd.sign_round_by_grade(gid, {"policy": "latest", "signer": "赵评级"})
        assert sign["receipt"]["overlap_ledger"][0]["adopted_version"]["iri"] == 2.9

        # 通用动作入口（/api/grade/{id}/actions 的服务层等价物）
        a2 = _upload_a(路线编号="K10", 方向="东行", 文件名="K10东A.iri",
                       起点桩号="K10+000", 终点桩号="K10+100", IRI值=2.1)
        svc = GradeService()
        entry, message = svc.run_action(a2["grade_id"], "评级确认")
        assert entry is not None and entry["status"] == "已确认"
        assert "签字回执" in message
        embedded = svc.get_entry(a2["grade_id"])
        assert embedded["receipt"]["effective_length_m"] == 100.0

        # 已签轮次不能再退回
        with pytest.raises(FlatnessError):
            fd.recheck_round_by_grade(a2["grade_id"], {"reason": "x"})

    def test_file_text_csv_and_json_upload(self):
        csv_text = "起点桩号,终点桩号,IRI值,车道\nK11+000,K11+120,1.9,东行\nK11+120,K11+240,2.3,东行\n"
        result = fd.import_instrument({"文件名": "k11.csv", "content": csv_text})
        assert result["ok"] is True
        assert [
            (s["start_m"], s["end_m"], s["length_m"], s["iri"])
            for s in result["file"]["segments"]
        ] == [(11000.0, 11120.0, 120.0, 1.9), (11120.0, 11240.0, 120.0, 2.3)]
        assert [s["segment_uid"] for s in result["file"]["segments"]] == [
            result["file"]["file_code"] + "-S01", result["file"]["file_code"] + "-S02"]
        cov = fd.coverage("K11东行")
        assert cov["effective_length_m"] == 240.0 and cov["overlap_length_m"] == 0.0

        json_text = json.dumps({"segments": [
            {"起点桩号": "K12+000", "终点桩号": "K12+050", "IRI值": 2.0},
            {"起点桩号": "K12+050", "终点桩号": "K12+100", "IRI值": 2.6},
        ]}, ensure_ascii=False)
        j = fd.import_instrument({"文件名": "k12.json", "content": json_text, "方向": "东行"})
        assert j["ok"] and fd.coverage("K12东行")["effective_length_m"] == 100.0

    def test_station_helpers(self):
        assert parse_station("K6+150") == 6150.0
        assert parse_station("K6+000.5") == 6000.5
        assert format_station(6200) == "K6+200"
        with pytest.raises(Exception):
            fd.import_instrument({"起点桩号": "K1+000", "终点桩号": "K1+000", "IRI值": 2.0})

    def test_manual_grade_record_is_reused(self):
        # 检测员先在评级模块手工登记一条 K13 东行拟确认记录，再上传首份文件
        grade_svc = GradeService()
        entry, missing = grade_svc.create_entry({
            "评级编号": "GRAD-MANUAL-K13",
            "路段编号": "K13 东行",
            "评定等级": "待评定",
            "评定日期": "2026-12-05",
            "负责人": "评级员周",
            "附注": "等待平整度凭据",
        })
        assert entry is not None and not missing
        uploaded = _upload_a(路线编号="K13", 方向="东行", 文件名="K13东A.iri",
                             起点桩号="K13+000", 终点桩号="K13+200", IRI值=2.1)
        assert uploaded["grade_id"] == entry["id"]
        detail = fd.get_round_detail(entry["id"])
        assert detail["round"]["sources"][0]["file_code"].startswith("RF-")
        assert store.find("grade", entry["id"])["round_id"] == detail["round"]["id"]

    def test_signed_round_rejects_supplement_and_mismatch_rolls_back(self):
        a = _upload_a(路线编号="K14", 方向="东行", 文件名="K14东A.iri",
                      起点桩号="K14+000", 终点桩号="K14+100", IRI值=2.0)
        gid = a["grade_id"]
        fd.sign_round_by_grade(gid, {"signer": "评级员"})

        # 已签字固化的轮次不能再挂补传文件
        with pytest.raises(FlatnessError):
            fd.supplement_to_grade(gid, {
                "文件名": "K14东B.iri", "路线编号": "K14", "方向": "东行",
                "起点桩号": "K14+090", "终点桩号": "K14+200", "IRI值": 3.0})

        # 车道不一致的文件挂到“未签字”轮次会被拒，事务回滚、不留采集依据
        open_round = _upload_a(路线编号="K16", 方向="东行", 文件名="K16东A.iri",
                               起点桩号="K16+000", 终点桩号="K16+100", IRI值=2.0)
        with pytest.raises(FlatnessError):
            fd.supplement_to_grade(open_round["grade_id"], {
                "文件名": "K15西X-误挂.iri", "路线编号": "K15", "方向": "西行",
                "起点桩号": "K15+000", "终点桩号": "K15+050", "IRI值": 2.5})

        all_files = fd.list_files()["items"]
        assert not any(f["file_name"] == "K15西X-误挂.iri" for f in all_files)
        detail = fd.get_round_detail(open_round["grade_id"])
        assert len(detail["round"]["sources"]) == 1
        assert detail["round"]["status"] == "拟确认"
        # 已签 K14 轮次仍只有一份来源
        signed_detail = fd.get_round_detail(gid)
        assert len(signed_detail["round"]["sources"]) == 1
        assert signed_detail["round"]["status"] == "已签字"

    def test_roughness_service_create_dispatches_import(self):
        # 直接调用通用服务登记入口（不经 HTTP 路由），桩号报文同样进入分段导入
        svc = RoughnessService()
        entry, missing = svc.create_entry({
            "方向": "东行",
            "路线编号": "K17",
            "起点桩号": "K17+000",
            "终点桩号": "K17+060",
            "IRI值": "2.2",
        })
        assert not missing
        assert entry is not None
        assert entry["测量编号"] == f"{entry['file_code']}-S01" if "file_code" in entry else entry["测量编号"].endswith("-S01")
        assert entry["IRI值"] == 2.2
        assert entry["测量长度"] == 60.0
        # 通用必填字段的普通登记仍走基类
        plain, plain_missing = svc.create_entry({})
        assert plain is None and "测量编号" in plain_missing
