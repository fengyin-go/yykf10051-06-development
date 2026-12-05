#!/usr/bin/env python3
"""通过真实 HTTP 接口跑题面 K6 重叠场景，断言关键不变量。仅用标准库。

用法（建议使用全新数据库，脚本内的 RF-0001/PR-0001/RC-0001 编号按首跑断言）：

    cd backend
    rm -f /tmp/wb-accept.sqlite3
    WORKBENCH_DB=/tmp/wb-accept.sqlite3 .venv/bin/uvicorn app.main:app --port 8000 &
    BASE=http://127.0.0.1:8000 python3 scripts/acceptance_http.py
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("BASE", "http://127.0.0.1:8011")
failures = []


def call(method, path, body=None):
    url = BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def check(name, condition, detail=""):
    print(("PASS" if condition else "FAIL"), "-", name, ("" if condition else f":: {detail}"))
    if not condition:
        failures.append(name)


# 健康检查
status, health = call("GET", "/api/health")
check("health ok", status == 200 and health.get("ok") is True, health)

# 1) 上传 A：K6+000~K6+200 IRI 2.0
a_payload = {
    "文件名": "K6东行-首测-000-200.iri",
    "路线编号": "K6", "方向": "东行",
    "起点桩号": "K6+000", "终点桩号": "K6+200", "IRI值": 2.0,
    "仪器编号": "IRI-0001", "负责人": "检测员甲",
}
st, a = call("POST", "/api/roughness/import", a_payload)
check("upload A ok", st == 200 and a.get("ok") and not a.get("duplicate"), a)
check("A code RF-0001", a["file"]["file_code"] == "RF-0001", a["file"]["file_code"])
grade_id = a["grade_id"]
check("A 同步生成拟确认评级", grade_id and a["round"]["status"] == "拟确认", a.get("round"))
check("A 轮次仅 1 份来源且长度200", a["ledger"]["effective_length_m"] == 200.0, a["ledger"])

# 2) 上传 B：K6+150~K6+250 IRI 3.0
b_payload = {
    "文件名": "K6东行-补传-150-250.iri",
    "路线编号": "K6", "方向": "东行",
    "起点桩号": "K6+150", "终点桩号": "K6+250", "IRI值": 3.0,
    "仪器编号": "IRI-0002", "负责人": "检测员乙",
}
st, b = call("POST", "/api/roughness/import", b_payload)
check("upload B ok", b.get("ok") and not b.get("duplicate"), b)
check("B code RF-0002", b["file"]["file_code"] == "RF-0002", b["file"]["file_code"])
check("完整覆盖长度 250 米", b["ledger"]["effective_length_m"] == 250.0, b["ledger"]["effective_length_m"])
check("重叠长度 50 米", b["ledger"]["overlap_length_m"] == 50.0, b["ledger"]["overlap_length_m"])

# 3) 覆盖核对接口
q = urllib.parse.urlencode({"lane": "K6东行"})
st, cov = call("GET", f"/api/roughness/coverage?{q}")
check("coverage api 250/50", cov.get("effective_length_m") == 250.0 and cov.get("overlap_length_m") == 50.0, cov)
ov = cov["overlaps"][0]
check("重叠区间 K6+150~K6+200", ov["range_text"] == "K6+150~K6+200" and ov["length_m"] == 50.0, ov)
iris = {c["file_code"]: c["iri"] for c in ov["readings"]}
check("重叠两份读数 2.0/3.0 可回查", iris == {"RF-0001": 2.0, "RF-0002": 3.0}, iris)

# 4) 换文件名重传 B
renamed = dict(b_payload, 文件名="K6东行-补传-改名重传.iri")
st, dup = call("POST", "/api/roughness/import", renamed)
check("改名重传识别为重复", dup.get("ok") and dup.get("duplicate") and dup["file"]["id"] == b["file"]["id"], dup)
check("新文件名进入别名", "K6东行-补传-改名重传.iri" in dup["file"]["known_file_names"], dup["file"]["known_file_names"])
st, files = call("GET", "/api/roughness/files?" + urllib.parse.urlencode({"lane": "K6东行"}))
check("仍只有两份采集依据", files["total"] == 2 and {f["file_code"] for f in files["items"]} == {"RF-0001", "RF-0002"}, files["total"])
st, rounds = call("GET", "/api/grade/rounds?" + urllib.parse.urlencode({"lane": "K6东行"}))
check("只有一个评级轮次", rounds["total"] == 1, rounds["total"])

# 5) 评级员打开拟确认记录 -> 直接用 grade 专属补传端点再传一次 B 的改名副本（应判重）
st, recon = call("GET", f"/api/grade/{grade_id}/reconciliation")
check("reconciliation ok", recon.get("ok") and recon["round"]["status"] == "拟确认", recon.get("message"))
st, supp_dup = call("POST", f"/api/grade/{grade_id}/supplement", renamed)
check("grade 补传改名副本幂等", supp_dup.get("ok") and supp_dup.get("duplicate") is True, supp_dup.get("message"))

# 6) 签字：重叠 50 米显式采纳 RF-0002(IRI3.0)，RF-0001(IRI2.0) 为另一次测得版本
sign_body = {"signer": "评级员李工", "grade": "B", "decision": {"6150-6200": "RF-0002"},
             "remark": "按补传凭据接续 K6+200~K6+250，重叠段采用补测值"}
st, sign = call("POST", f"/api/grade/{grade_id}/sign", sign_body)
check("sign ok", sign.get("ok") and sign.get("receipt"), sign.get("message"))
rc = sign["receipt"]
check("回执有效长度 250", rc["effective_length_m"] == 250.0, rc["effective_length_m"])
adopted = {s["file_code"]: s for s in rc["adopted_segments"]}
check("采纳段 A=K6+000~K6+150/150/2.0",
      adopted["RF-0001"]["range_text"] == "K6+000~K6+150" and adopted["RF-0001"]["length_m"] == 150.0
      and adopted["RF-0001"]["iri"] == 2.0, adopted["RF-0001"])
check("采纳段 B=K6+150~K6+250/100/3.0 含重叠",
      adopted["RF-0002"]["range_text"] == "K6+150~K6+250" and adopted["RF-0002"]["length_m"] == 100.0
      and adopted["RF-0002"]["iri"] == 3.0 and adopted["RF-0002"]["contains_overlap"], adopted["RF-0002"])
olo = rc["overlap_ledger"][0]
check("回执区分采纳版本/另一版本",
      olo["adopted_version"]["file_code"] == "RF-0002" and olo["adopted_version"]["iri"] == 3.0
      and olo["other_versions"][0]["file_code"] == "RF-0001" and olo["other_versions"][0]["iri"] == 2.0,
      olo)

# 7) 已签评级详情 / 回执接口
st, got = call("GET", f"/api/grade/{grade_id}")
check("grade detail 已确认且带 receipt", got.get("status") == "已确认" and got.get("receipt", {}).get("receipt_id") == "RC-0001",
      {k: got.get(k) for k in ("status", "receipt_id")})
st, receipt_api = call("GET", f"/api/grade/{grade_id}/receipt")
check("receipt endpoint", receipt_api.get("ok") and receipt_api["receipt"]["effective_length_m"] == 250.0)

# 8) 返回平整度检索该轮原测段
st, segs = call("GET", "/api/roughness/segments?" + urllib.parse.urlencode({"keyword": "PR-0001"}))
check("按轮次号检索到 2 条原测段", segs["total"] == 2 and {s["segment_uid"] for s in segs["items"]} == {"RF-0001-S01", "RF-0002-S01"}, segs["total"])
st, segs2 = call("GET", "/api/roughness/segments?" + urllib.parse.urlencode({"round_id": 1}))
check("按 round_id 检索原测段", segs2["total"] == 2, segs2["total"])

# 9) 通用登记入口也能导入（兼容 POST /api/roughness {values}）
st, generic = call("POST", "/api/roughness", {"values": {
    "文件名": "K12东行通用入口.iri", "方向": "东行",
    "起点桩号": "K12+000", "终点桩号": "K12+080", "IRI值": 2.4}})
check("generic roughness create dispatches import", generic.get("ok") and generic.get("entry", {}).get("file_code") == "RF-0003", generic)

# 10) 通用动作入口对轮次型评级执行默认首据签字（另起一条车道）
st, g2 = call("POST", "/api/roughness/import", {
    "文件名": "K13东.iri", "方向": "东行", "起点桩号": "K13+000", "终点桩号": "K13+120", "IRI值": 2.1})
gid2 = g2["grade_id"]
st, act = call("POST", f"/api/grade/{gid2}/actions", {"action": "评级确认"})
check("generic action signs round", act.get("ok") and act["entry"]["status"] == "已确认", act.get("message"))
st, r2 = call("GET", f"/api/grade/{gid2}/receipt")
check("generic-sign receipt length 120", r2.get("receipt", {}).get("effective_length_m") == 120.0, r2)

print()
if failures:
    print(f"HTTP ACCEPTANCE FAILED: {len(failures)} -> {failures}")
    sys.exit(1)
print("HTTP ACCEPTANCE ALL PASSED")
