# 路面检测协作台

检测员协同记录路面裂缝、坑槽和车辙检测数据，分段评定路况等级并核对养护建议。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 路段划分 | `segment` | 路段 | 路段编号、起点桩号、终点桩号 |
| 裂缝记录 | `crack` | 裂缝 | 裂缝编号、裂缝类型、裂缝长度 |
| 坑槽标记 | `pothole` | 坑槽 | 坑槽编号、坑槽面积、坑槽深度 |
| 车辙测量 | `rut` | 车辙 | 车辙编号、车辙深度、车辙宽度 |
| 路况评级 | `grade` | 路况评级 | 评级编号、路段编号、评定等级 |
| 养护方案 | `repair` | 养护方案 | 方案编号、病害类型、处置措施 |
| 纹理检测 | `texture` | 纹理 | 纹理编号、构造深度、摩擦系数 |
| 弯沉检测 | `deflection` | 弯沉 | 弯沉编号、弯沉数值、加载轴重 |
| 芯样采集 | `core` | 芯样 | 芯样编号、采集位置、芯样直径 |
| 标线评估 | `marking` | 标线 | 标线编号、标线类型、逆反射值 |
| 排水设施 | `drainage` | 排水设施 | 设施编号、设施类型、堵塞程度 |
| 材料取样 | `material` | 材料取样 | 取样编号、材料类型、取样日期 |
| 接缝检查 | `joint` | 接缝 | 接缝编号、接缝类型、嵌缝料状态 |
| 日常巡查 | `patrol` | 巡查 | 巡查编号、巡查路线、巡查日期 |
| 抗滑检测 | `skid` | 抗滑检测 | 检测编号、摆式摩擦值、检测速度 |
| 平整度测量 | `roughness` | 平整度 | 测量编号、IRI值、测量长度 |
| 桥面检测 | `bridge` | 桥面 | 桥面编号、桥面铺装、伸缩缝状态 |
| 气候记录 | `climate` | 气候 | 记录日期、气温读数、降水量值 |
| 完工验收 | `accept` | 完工验收 | 验收编号、养护方案、验收日期 |
| 费用台账 | `budget` | 费用台账 | 台账编号、费用类别、发生金额 |

## 分段平整度导入与重叠评级轮次

平整度模块在通用台账之外新增了**仪器记录上传 → 分段测段凭据 → 路况评级送审轮次 → 签字回执**的闭环，
核心规则：

- 每份仪器文件按「车道 + 各测段起止桩号 + IRI」的内容指纹去重；**换文件名重传同一份文件只增加别名，
  不产生新的采集依据或读数轮次**。
- 桩号统一换算为米（`K6+150` = 6150 米）。同一车道多份文件的重叠区间按端点切分台账，
  并集有效长度中**重叠距离只计一次**，但每一份读数都作为候选凭据保留、可分别回查。
- 首份文件导入后自动在 `grade` 路况评级送审清单生成一条「拟确认」轮次（只依据首次数据）；
  补传文件可挂到打开中的轮次，评级员逐段（或按首次/最新策略）裁定重叠段采纳哪份记录。
- 签字固化**签字回执**：本轮采纳的每段桩号区间、长度、IRI、来源凭据编号，以及重叠段的
  「本轮已采纳版本 vs 另一次测得版本」；已签评级可完整还原本轮明细，平整度侧可按轮次号/桩号
  检索该轮全部原测段。评级员也可「要求重新核对」退回轮次。

### 主要接口

| 接口 | 说明 |
| --- | --- |
| `POST /api/roughness/import` | 上传仪器记录（JSON 单测段/`segments` 列表，或 `{file_name, content}` 传 CSV/JSON/TXT 文本）；别名 `/segment-import`、`/upload` |
| `GET /api/roughness/files?lane=&keyword=` | 已接收仪器采集依据（含指纹、别名、测段） |
| `GET /api/roughness/segments?keyword=&lane=&round_id=&file_id=` | 检索仪器原测段（可按评级轮次过滤） |
| `GET /api/roughness/coverage?lane=K6东行` | 并集覆盖长度、重叠长度与重叠两份读数 |
| `GET /api/grade/rounds` | 路况评级送审轮次清单 |
| `GET /api/grade/{id}/reconciliation` | 打开拟确认记录：来源凭据、切分台账、候选与回执 |
| `POST /api/grade/{id}/supplement` | 评级员打开记录后上传补传文件 |
| `POST /api/grade/{id}/sign` | 签字；body 可带 `decision: {"6150-6200": "RF-0002"}`、`policy: first\|latest`、`signer`、`grade` |
| `POST /api/grade/{id}/recheck` | 要求重新核对 |
| `GET /api/grade/{id}/receipt` | 读取固化签字回执 |

`POST /api/roughness`（通用登记入口）收到含起止桩号的报文时也会走同一导入领域；
`POST /api/grade/{id}/actions` 的「评级确认」对轮次型记录等价于按首次依据签字。

### 题面场景的自动化验收

`backend/tests/test_flatness_overlap.py` 用领域服务完整复现：K6 东行
`K6+000~K6+200 / IRI 2.0` 与 `K6+150~K6+250 / IRI 3.0` 两次上传 → 覆盖 250 米、
重叠 50 米 → 第二份换文件名重传仍只有两份依据 → 签字区分采纳 `RF-0002` 与另测 `RF-0001`
→ 回执还原 150+100=250 米及各自 IRI → 按 `PR-0001` 检索到两条原测段；并覆盖退回核对、
CSV/JSON 解析、手工评级记录复用等分支。运行：

```bash
cd backend && .venv/bin/pytest tests/ -q
```

前端 `/roughness` 为分段导入工作台（上传、覆盖核对、依据列表、原测段检索），
`/grade` 为评级轮次办理台（送审清单、补传、重叠裁定、签字回执）；
两个模块的原有通用工作台保留在 `/workbench/roughness`、`/workbench/grade`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
