# 研数盾 (Research Data Guard)

科研数据治理平台 —— 异常影响追踪系统

## 技术栈

- **前端**: Vue 3 + Element Plus + ECharts + Pinia + Vue Router
- **后端**: FastAPI + SQLAlchemy ORM + PyMySQL + JWT
- **数据库**: MySQL 8（**20 张基表**（含冷表 `audit_log_archive` 与冲刺新增 3 表：`quality_check_run`/`experiment_version`/`experiment_config`）+ 61 索引 + 13 视图 + 3 函数 + 8 存储过程 + 23 触发器 + 1 事件）

## 核心功能

1. **数据导入与质检** — CSV 上传、表头校验、行级质检规则**8 类**（`required`/`unique`/`enum`/`format`/`range`/`json_format`/`class_imbalance`/`referential_integrity`）、体检报告（分数回写 + 八规则雷达图）
2. **版本管理** — 全量快照版本控制、发布事务（存储过程校验 open 异常归零）
3. **异常修复** — 修复异常生成新版本、变更历史追踪、触发器自动回写状态
4. **实验管理** — 引用已发布版本、行式指标存储
5. **实验对比** — 存储过程对齐同名指标、计算差值与变化百分比
6. **血缘追踪** — 递归 CTE 追踪异常影响传播路径（版本→实验→下游）
7. **审计日志** — 触发器自动记录实验创建等关键操作

## 项目结构

```
research-data-guard/
├── backend/
│   ├── sql/                    # 数据库脚本（16 支 .sql，按序号执行；另有 backup_db.ps1 备份脚本）
│   │   ├── 01_schema.sql       # 16 张基线业务表 DDL（PK/FK/UNIQUE/CHECK）
│   │   ├── 02_index.sql        # 索引（9 个业务索引）
│   │   ├── 03_view.sql         # 3 个视图（血缘边/版本摘要/实验对比）
│   │   ├── 04_proc.sql         # 2 个存储过程（发布/对比）
│   │   ├── 05_trigger.sql      # 5 个触发器（计数维护/回写/审计）
│   │   ├── 06_seed.sql         # 种子数据（答辩演示）
│   │   ├── 07_enhance.sql      # 增强：内容持久化/样本数触发器/4 过程/2 函数/3 视图/索引
│   │   ├── 08_admin.sql        # 运维：最小权限账号（rdg_app/rdg_ro）+ 审计归档事件
│   │   ├── 09_partition_audit.sql  # 归档冷表 audit_log_archive 按年 RANGE 分区（4 分区，至此 17 表）
│   │   ├── 10_governance.sql   # 治理：归档版本约束放宽 + 审计动作索引
│   │   ├── 11_immutability_and_ai_readonly.sql  # 防篡改（14 个 BEFORE 触发器，累计 23）+ AI 只读账号 rdg_ai_ro（27 对象 SELECT）
│   │   ├── 12_verify_perf.sql  # 性能/执行计划自检（EXPLAIN ANALYZE 4 组对比，临时数据跑完自清）
│   │   ├── 13_sprint_enhance.sql  # 本冲刺结构增量：+3 表 / +3 视图 / +1 函数 / +3 过程 / +2 触发器 / +2 索引 / +5 列 / +6 项授权（至此 20 表）
│   │   ├── 13_sprint_verify.sql   # 本冲刺自检（只读断言，不改结构/数据）
│   │   ├── 14_sprint_seed.sql     # 演示数据种子（补齐 4 类规则 → 8 类全覆盖 + 演示 draft 版本 V1.2 + 一次质检，幂等）
│   │   └── 14_cleanup_exp3.sql    # 实验三并发实验残留清理（按 FK 顺序，DDL 账号执行，可选）
│   ├── app/
│   │   ├── core/               # 配置、数据库、安全、依赖、统一错误处理（errors.py）
│   │   ├── models/             # ORM 模型（19 张表；冷表 audit_log_archive 由归档过程直接 SQL 写入，不建 ORM 模型）
│   │   ├── schemas/            # Pydantic DTO
│   │   ├── api/v1/             # 12 个 Router 模块（auth/projects/datasets/imports/quality/repairs/versions/experiments/lineage/stats/audit/ai）
│   │   └── main.py             # FastAPI 入口
│   ├── requirements.txt        # 运行依赖
│   ├── requirements-dev.txt    # 测试依赖（pytest/httpx）
│   ├── tests/                  # pytest 测试
│   └── .env
├── docs/                       # 验收文档（PRD / ARCH / PowerDesigner 模型说明 / 数据字典 / 3NF 论证 / 技术验收表 K01–K20 / 测试报告 / 答辩脚本）
├── experiments/                # 四组实验：01_index_perf / 02_quality_accuracy / 03_concurrency / 04_ml_impact（各含结果记录）
└── frontend/
    ├── src/
    │   ├── api/                # Axios 封装
    │   ├── stores/             # Pinia（用户/项目）
    │   ├── router/             # Vue Router（9 主导航）
    │   ├── views/              # 19 个视图（含 Login；本冲刺新增 QualityReport / PermissionMatrix / BatchList / System）
    │   ├── plugins/            # Element Plus 组件 / 图标按需注册清单
    │   ├── utils/              # 工具（echarts 按需引入，本冲刺增注册 Radar/Pie/Gauge）
    │   ├── styles/
    │   └── App.vue
    ├── package.json
    └── vite.config.js
scripts/                        # 一键启动 / 停止（PowerShell）
```

## 快速开始

### 0. 一键启动（推荐，Windows）

首次使用需安装 Python 3.12、Node.js 和 MySQL Server 8.0。在仓库根目录运行：

```powershell
py -3.12 -m venv backend\.venv312
.\backend\.venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd ci --prefix frontend
.\scripts\start.ps1 -Demo
```

`-Demo` 在本机回环地址 13306 创建独立数据库，首次导入 01 至 11 号 SQL 并生成 `backend/.env`。默认从 `C:\Program Files\MySQL\MySQL Server 8.0\bin` 读取 MySQL 程序，可设置 `RDG_MYSQL_BIN` 指向其他安装目录。演示数据保存在 `.rdg-demo`（兼容旧的 `.git/rdg-demo`），停止前后端时保留。已有配置或目录时不会重新导入种子数据。若使用自己的数据库，请提前配置 `backend/.env` 内的 `DATABASE_URL` 和 `READONLY_DATABASE_URL`。后续启动可直接运行以下命令。

```powershell
.\scripts\start.ps1            # 检查 MySQL → 拉起后端(8000) + 前端(5173) → 等待就绪 → 打开浏览器
.\scripts\start.ps1 -NoBrowser # 不自动开浏览器（远程桌面 / 只想跑服务时用）
.\scripts\stop.ps1             # 按端口停止 8000 / 5173 的监听进程
```

脚本特性：

- **幂等**：端口已监听则跳过，不会起重复进程，重复执行安全
- **自检**：自动复用本机演示库，后端就绪检查读取用户表和版本表。
- **就绪等待**：后端轮询 `/api/health`、前端轮询 `http://localhost:5173/`，各最多 60 秒
- **日志**：`backend/backend.log`（stdout）、`backend/backend.err.log`（stderr）、`frontend/dev.log`
- 脚本需以 UTF-8 BOM 保存（Windows PowerShell 5.1 才能正确解析中文），本仓库已如此保存

### 1. 手动初始化全新数据库（演示模式跳过此步）

以下脚本会重建业务表并写入演示数据。仅对空白、专用的数据库实例执行。

```bash
mysql -u root -p < backend/sql/01_schema.sql
mysql -u root -p < backend/sql/02_index.sql
mysql -u root -p < backend/sql/03_view.sql
mysql -u root -p < backend/sql/04_proc.sql
mysql -u root -p < backend/sql/05_trigger.sql
mysql -u root -p < backend/sql/06_seed.sql
mysql -u root -p < backend/sql/07_enhance.sql
mysql -u root -p < backend/sql/08_admin.sql
mysql -u root -p < backend/sql/09_partition_audit.sql
mysql -u root -p < backend/sql/10_governance.sql
mysql -u root -p < backend/sql/11_immutability_and_ai_readonly.sql
mysql -u root -p < backend/sql/12_verify_perf.sql
mysql -u root -p < backend/sql/13_sprint_enhance.sql
mysql -u root -p < backend/sql/13_sprint_verify.sql
mysql -u root -p < backend/sql/14_sprint_seed.sql
```

> `13_sprint_verify.sql` 只读自检（断言 32 项）；`14_sprint_seed.sql` 幂等，可重复执行；`14_cleanup_exp3.sql` 仅用于清理实验三并发实验的残留数据（按外键顺序，需 DDL 账号），常规初始化**不需要**执行。

### 2. 后端

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. 前端

```bash
cd frontend
npm install
npm run dev
```

访问 http://localhost:5173

### 4. 前端构建与产物分包

```bash
cd frontend
npm run build     # 产物在 frontend/dist
```

ECharts 采用**按需引入**（`src/utils/echarts.js` 只注册实际用到的 Bar/Line/Graph + 标题/提示框/图例/网格/坐标轴指示器 + Canvas 渲染器），Element Plus 同样改为**按需注册**（`src/plugins/element.js` 登记 35 个组件 + `v-loading` 指令，`src/plugins/icons.js` 登记 12 个图标），并由 `vite.config.js` 的 `build.rollupOptions.output.manualChunks` 按库拆包：

| 产物 chunk | 内容 | 说明 |
|-----------|------|------|
| `vendor-vue-*.js` | `vue` / `@vue/*` / `vue-router` / `pinia` | 框架底座，首屏必需 |
| `vendor-element-*.js` | `element-plus` + `@element-plus/icons-vue`（**仅实际使用的组件**） | UI 库，按需注册 |
| `vendor-echarts-*.js` | `echarts` + `zrender` | 图表页路由懒加载（**原本即是**，首屏从未加载）；本次通过按需引入 + tree-shaking 把该 chunk 由 1035 kB 降到 544 kB |
| `vendor-misc-*.js` | 其余第三方（axios、dayjs、lodash-es 等） | — |
| `index-*.js` | 业务代码（路由按页拆分） | — |

拆包函数取「最后一个 `node_modules` 之后的包名」精确匹配，避免嵌套依赖（如 `element-plus/node_modules/dayjs`）被错误归类，同时避免循环 chunk 告警。

体积对比（minify 后，Vite 十进制 kB）：

| 口径 | 上一轮（按库分包 + ECharts 按需） | 本轮（Element Plus 按需） | 变化 |
|------|----------------------------------|---------------------------|------|
| `vendor-element` JS | 964.61（gzip 296.14） | **332.21（gzip 108.92）** | **-65.6%** |
| `vendor-echarts` JS | 543.63（gzip 181.84） | 543.63（gzip 181.84） | 0（图表页路由懒加载） |
| `vendor-misc` JS | 196.00（gzip 71.45） | 162.60（gzip 59.18） | -17.0% |
| `vendor-vue` JS | 115.91（gzip 45.05） | 114.42（gzip 44.59） | -1.3% |
| 业务 JS（16 个页面 chunk） | 79.44 | 80.26 | +1.0% |
| **全部 JS** | **1899.59（gzip 628.73）** | **1233.12（gzip 429.36）** | **-35.1%** |
| Element Plus CSS | 355.14（全量 theme-chalk） | **197.88（gzip 25.91）** | **-44.3%** |

> 历史基线（第四轮，未分包）为全部 JS **2387.18 kB（gzip 788.62）**，本轮已降至 1233.12 kB，累计 **-48.3%**。

**按需注册的两个关键点**（踩坑记录，改动前必读）：

1. **禁止 `import { ElXxx } from 'element-plus'`**。根入口 `es/index.mjs` 在模块顶层执行 `makeInstaller([...全量组件])`，属有副作用的顶层调用，Rollup/Vite 无法摇树——**任何一处根导入都会把整库打进来**。实测届时 `vendor-element` 固定约 820 kB，与业务实际用了几个组件几乎无关（当时包内仍含 cascader / date-picker / tree / select-v2 / virtual-list）。必须走深层入口 `element-plus/es/components/<名>/index.mjs`；服务式组件统一从 `src/plugins/services.js` 再导出。
2. **`ElConfigProvider` 显式指定中文**。全量 `app.use(ElementPlus)` 自带 zh-cn，按需后默认回退英文，`el-table` / `el-empty` 的内置文案会变成 `No Data`。故 `App.vue` 用 `<el-config-provider :locale="zhCn">` 包裹（该组件不产生额外 DOM，不影响布局）。

新增组件时需同时改三处：`src/plugins/element.js` 的导入与 `components` 数组、对应 `.../components/<名>/style/css` 样式行；新增图标改 `src/plugins/icons.js`。漏登记会在运行时报 `Failed to resolve component`，构建期不报错。

## 演示账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin | 管理员 |
| alice | alice123 | 编辑 |
| bob | bob123 | 审核员 |

## 版本质量与异常影响

- 数据集 → 版本时间线 → 质检看板。标注质量分等于编号非空、标签有效、路径非空且有效标记为真的样本比例乘以 100，无样本不评分。标签按当前字典核对，无合法值列表时检查非空。同一快照可能因字典调整而改变分数。评分只读，不会改写质检记录或发布条件。
- 看板可按状态和严重度筛选，使用浏览器打印另存为 PDF。报告列出整个版本的分数及当前筛选的异常。
- 在 V1.0 的 S003 异常旁选择「影响分析」，可核对最多 32 层后续版本及关联实验。相同编号的标签、图片路径、标注框和有效性都一致时标橙色。引用实验需要人工复核，不能据此判断实验指标变化的原因。
- 在「版本对比」中选 V1.0 和 V1.1，搜索 S003 可定位标签和有效性的变化。
- 新接口 `GET /api/v1/versions/{id}/quality-profile`，版本差异可传 `detailed=true`，血缘接口可在 `version_id` 外加 `issue_id`。

## 答辩演示链路

导入 CSV → 质检（异常检出）→ 发布 V1.0 → 实验 E1 → 修复异常 → 生成 V1.1 → 实验 E2 → 实验对比 → 血缘追踪

## 数据库能力清单（07~09 脚本新增）

> 本节为 07~09 阶段的增量清单（数字为当时口径）；`13_sprint_enhance.sql` 落地后的**全库当前总数**为 **8 存储过程 / 3 函数 / 13 视图 / 23 触发器（14 BEFORE 防篡改 + 9 AFTER 同步）/ 1 事件 / 61 索引 / 20 表**，本冲刺增量见文末「本冲刺增量」。

**存储过程 7 个**

| 过程 | 作用 | 关键设计 |
|------|------|---------|
| `sp_publish_version` | 发布版本 | `SELECT ... FOR UPDATE` 行锁 + 三条校验 + SIGNAL 中断 |
| `sp_compare_experiment` | 实验指标对比 | 自连接取同名指标，`NULLIF` 防除零 |
| `sp_create_version_from_batch` | 批次建版本 | `JSON_TABLE` 展开行数组 → 窗口函数去重 → 写 `sample_record`，单事务 |
| `sp_run_quality_check` | 版本质检 | 集合式 `INSERT ... SELECT`，幂等（先清 open 再重算） |
| `sp_version_diff` | 两版本差异 | `LEFT JOIN` 双向 + `<=>` 判等，输出新增/删除/变更 |
| `sp_archive_audit` | 归档审计 | 搬运到 `audit_log_archive` 后删除，返回水位数 |
| `sp_archive_audit_job` | 归档作业 | 无结果集版本，供 EVENT 调度调用 |

**函数 2 个**：`fn_issue_rate`（版本异常率）、`fn_version_root`（版本链回溯，带环保护）

**视图 6 个**：`v_lineage_edge` / `v_version_summary` / `v_experiment_compare` / `v_quality_dashboard`（异常分布与异常率）/ `v_version_metric_trend`（窗口函数 LAG 算环差）/ `v_project_overview`

**触发器 8 个**：异常计数增删改维护、修复回写、实验审计，新增 `sample_record` 增删改后按 `COUNT(*)` 重算 `sample_count`（避免应用层漏写导致与明细不一致）

**索引与性能**：新增 `idx_issue_list(version_id,status,severity,detected_at)` 后，质检列表查询由 `Using filesort` 变为 `Backward index scan`（`EXPLAIN` 可验证）

**运维**：`rdg_app`（业务 DML + 过程执行）/ `rdg_ro`（只读 + 只读过程）最小权限账号；EVENT `ev_archive_audit` 每日归档 90 天前审计；归档冷表按年 RANGE 分区（MySQL 8 的 InnoDB 不支持带外键分区，故热表保留外键、冷表分区，可用 `DROP PARTITION` 秒级清理）

## 统计接口

| 接口 | 说明 |
|------|------|
| `GET /api/v1/stats/quality-dashboard` | 质检看板（视图 `v_quality_dashboard`） |
| `GET /api/v1/stats/metric-trend` | 指标趋势与环比增量（视图 `v_version_metric_trend`） |
| `GET /api/v1/stats/project-overview` | 项目概览（视图 `v_project_overview`） |
| `GET /api/v1/stats/versions/{id}/issue-rate` | 版本异常率（函数 `fn_issue_rate`） |
| `GET /api/v1/versions/diff?a=&b=` | 版本样本差异（过程 `sp_version_diff`） |
| `GET /api/v1/stats/export` | 质检看板导出 CSV |
| `GET /api/v1/versions/{id}/export` | 版本样本导出 CSV（UTF-8 BOM，Excel 不乱码） |

## 权限模型（RBAC）

`project_member.role` 由后端 `require_*_role` 依赖强制校验，系统管理员直接放行。

| 操作 | 最低角色 |
|------|---------|
| 浏览项目/数据集/版本/异常 | 项目成员（viewer） |
| 上传 CSV、建版本、执行质检、修复数据、配置字段与规则 | editor |
| 发布版本、豁免异常 | reviewer |
| 归档版本、成员增删改 | owner |

演示账号在项目「无人车障碍物识别」中的角色：`admin`（系统管理员，全放行）、`alice`（editor）、`bob`（reviewer）。
可用 `alice` 上传/修复、`bob` 发布/豁免来现场演示权限边界（越权返回 403）。

## 治理与协作接口

| 接口 | 说明 |
|------|------|
| `POST /api/v1/imports/{ds}/create-version?batch_id=&version_no=` | 把导入批次固化为 draft 版本（`JSON_TABLE` 展开入库） |
| `POST /api/v1/repairs/batch` | 批量修复多条 open 异常，单事务生成一个新版本 |
| `POST /api/v1/versions/{id}/archive` | 归档版本（保留快照，不再参与发布/实验引用） |
| `DELETE /api/v1/projects/{id}/members/{uid}` | 移除成员（所有者不可移除） |
| `PUT /api/v1/projects/{id}/members/{uid}` | 调整成员角色 |
| `GET /api/v1/auth/users` | 成员选择下拉（不含密码哈希） |
| `GET /api/v1/repairs/version/{version_id}?direction=from\|to\|all` | 按版本查修复记录：`from`（默认，该版本作为修复源）/`to`（该版本为修复产出的新版本）/`all`（两个方向都含）；非法取值返回 422 |
| `GET /api/v1/audit?entity_type=&entity_id=&limit=` | 审计日志（触发器自动写入） |

## 错误响应约定

成功体为 `{code: 0, message, data}`；所有非 2xx 响应在 `app/core/errors.py` 统一为**同构**结构（`detail` 为兼容旧前端的别名，恒等于 `message`）：

```json
{"code": 403, "message": "权限不足：需要 owner 及以上，当前为 editor", "data": null, "detail": "权限不足：需要 owner 及以上，当前为 editor"}
```

| 场景 | HTTP / `code` | `message` 形态 | `data` |
|------|---------------|----------------|--------|
| 未认证 / 令牌无效 | 401 | 中文提示（保留 `WWW-Authenticate` 响应头） | `null` |
| 越权（非成员 / 角色不足） | 403 | `权限不足：需要 <角色> 及以上，当前为 <角色>` | `null` |
| 资源不存在 | 404 | 业务文案（如 `版本不存在`） | `null` |
| 路由不存在 | 404 | `接口或资源不存在`（Starlette 英文 detail 已转中文） | `null` |
| 唯一约束 / 状态冲突 | 409 | 业务文案（如 `不能移除项目所有者`） | `null` |
| Pydantic 入参校验 | 422 | `参数校验失败：<字段> <原因>；…` | `{"errors": [...]}`（原始 `loc`/`msg`） |
| 业务规则拒绝 | 422 | 业务文案（如 `至少选择一条要修复的异常`） | `null` |
| 未捕获异常 | 500 | `服务器内部错误，请稍后重试`（堆栈进日志） | `null` |
| 数据库连接不可用 | 503 | 检查数据库服务和后端连接配置 | `null` |

前端 `src/api/index.js` 拦截器把 `message` 归一化到 `error.apiMessage`，并在 `detail` 非字符串时回填该文案（旧页面继续读 `e.response.data.detail` 也不会渲染 `[object Object]`）；401 仅在**非登录页**跳转，避免登录失败被整页刷新吞掉提示。

## 测试与部署

```bash
# 单元 + 接口冒烟测试（只读，不会污染演示数据）
cd backend
pip install -r requirements-dev.txt
python -m pytest tests -q      # 108 passed（QA 复验）

# 容器化一键启动（MySQL 首次启动按文件名顺序自动执行 backend/sql 下 01→14 脚本）
docker compose up -d --build
# 前端 http://localhost:8080   接口文档 http://localhost:8000/docs
```

CI（`.github/workflows/ci.yml`）：MySQL 8 服务容器 → 按序初始化库 → pytest；前端 `npm ci` + `vite build`。

> 说明：本机开发用 `.env` 里的 `rdg_app` 最小权限账号；容器部署用 `rdg_app@'%'`（由 `08_admin.sql` 创建），因为容器间连接不走 localhost。

## 本冲刺增量（13/14 脚本 + 前端 9 导航 + 四组实验 + 验收文档）

### 数据库（`13_sprint_enhance.sql` / `13_sprint_verify.sql` / `14_sprint_seed.sql` / `14_cleanup_exp3.sql`）

- **新表 3**（库内 20 表 = 17 基线 + 3）：`quality_check_run`（质检运行历史，含 `score` 与规则命中明细 `rule_breakdown` JSON）、`experiment_version`（实验 × 版本 M:N，替代 `experiment.version_id`）、`experiment_config`（实验复现配置 1:1，共享主键垂直拆分）
- **新列 5**：`sample_record.numeric_value`、`quality_rule.enabled` / `threshold`、`dataset_version.quality_score`、`import_batch.issue_count`
- **规则 8 类**：`quality_rule.rule_type` 由 5 类扩为 8 类（`ck_rule_type` 重建）——新增 `json_format` / `class_imbalance` / `referential_integrity`
- **视图 3 新增 + 1 重定义**（全库 13 视图）：`v_impact_sample`（样本×版本×实验×异常×修复）、`v_repair_overview`、`v_quality_score`（当前分 + 历次运行）；`v_lineage_edge` 改读 `experiment_version`
- **函数**：`fn_quality_score(version_id)`（质检得分 = 无 open 异常样本占比 × 100，空版本 100.00）；**过程**：`sp_run_quality_check`（8 类规则版，仅对 draft 版本）、`sp_restore_version`（历史版本克隆为 draft，`FOR UPDATE` 行锁）、`sp_create_version_from_batch` 重定义（`JSON_TABLE` 展开批次行）
- **触发器**：`trg_qcr_after_insert`（质检得分自动回写 `dataset_version.quality_score`）；`trg_version_before_update` 重定义（已发布/已归档版本 `quality_score` 不可篡改）
- **索引 2**：`idx_issue_sample`、`idx_batch_status_time`（全库 61 索引）
- **演示数据种子**（`14_sprint_seed.sql`，幂等）：dataset 1 补齐 `range` / `json_format` / `class_imbalance` / `referential_integrity` 4 条规则（`rule_id` 11~14，规则 8 类全覆盖），并造 1 个演示 draft 版本 V1.2（`version_id=17`，5 样本，S003 `numeric_value=1.5000` 越界）与 1 次质检（`run_id=5`、`score=80.00`、`rule_breakdown={"range":1}`、open 异常 `issue_id=18`）
- **对象计数**：20 表 / 141 基表列 + 148 视图列 / 13 视图 / 3 函数 / 8 过程 / 23 触发器（14 BEFORE + 9 AFTER）/ 1 事件 / 61 索引 / 33 FK / 9 UK / 6 CHECK；逐表字段见 `docs/数据字典.md`

### 后端

- 接口：质检与体检报告 / 规则配置（`api/v1/quality.py`）、批量修复与修复记录（`repairs.py`）、批次（`imports.py`）、血缘（`lineage.py`）、统计看板（`stats.py`）、成员与权限矩阵（`projects.py`）、AI 只读分析（`ai.py`，`rdg_ai_ro` 27 个对象只读 + SQL 安全拦截）；共 **12 个 Router 模块**
- 统一错误响应（`core/errors.py`）：越权 403 / 唯一键或状态冲突 409（released 版本质检被防篡改触发器拦截亦返回 409）/ 参数校验 422
- 测试：pytest **108 passed**（`python -m pytest tests -q`，只读不污染演示数据）

### 前端

- 主导航 **9** 项；新增 4 页：`views/QualityReport.vue`（`/quality` 体检报告）、`PermissionMatrix.vue`（`/projects/:id/permissions`）、`BatchList.vue`（`/datasets/:id/batches`）、`System.vue`（`/system`）；8 个既有视图增强
- `utils/echarts.js` 增注册 `RadarChart` / `PieChart` / `GaugeChart`；`plugins/icons.js` 14 个图标
- 构建：`npm run build` **0 error**，全部 JS **1346.89 kB**（QA 复验）

### 四组实验（`experiments/`，均为本机实跑）

| 实验 | 目录与关键文件 | 关键结论 |
|------|---------------|---------|
| 实验一 索引与执行计划 | `01_index_perf/{01_setup.sql,02_benchmark.sql,run_benchmark.py,explain_analyze_output.txt,结果记录.md}`（实测库 `rdg_exp01.idx_bench_result` 12 行） | 100w 档：全表扫描 453.152 ms → 复合索引 1.958 ms（**231.4×**，命中 3,333 行）→ 覆盖索引 85.318 ms（**5.3×**，`Using index`）；四档 12 组均无 `Using filesort` / `Using temporary` |
| 实验二 质检准确度 | `02_quality_accuracy/{run.py,02_global_confusion.txt,02_per_rule_metrics.csv,结果记录.md}` | 逐规则命中/混淆矩阵见 `结果记录.md` |
| 实验三 并发与锁 | `03_concurrency/{01_scenarios.sql,run_concurrency.py,结果记录.md}` | 五场景：`FOR UPDATE` 阻塞与释放、异常回滚、批量修复整批回滚、发布后改样本被防篡改拦、越权 `1370`；§9 为主库清理记录 |
| 实验四 ML 影响 | `04_ml_impact/{run.py,04_results.csv,结果记录.md}` | V1.0→V1.1→V1.2：随机森林 Acc 0.6444→0.7556→**0.8889**（F1 0.6485→0.7569→0.8878）；决策树 Acc 0.5556→0.7111→0.9333 |

### 验收文档（`docs/`）

`PRD-sprint-2026-12.md`（需求）、`ARCH-sprint-2026-12.md`（架构）、`PowerDesigner模型说明.md`（CDM/PDM + ER 图）、`数据字典.md`（20 表字段级，information_schema 实查导出）、`3NF论证.md`、`技术验收表-K01-K20.md`（知识点 → 落地载体 → 演示 SQL/预期）、`测试报告.md`、`答辩脚本.md`（后两份由产品经理汇总，若尚未落盘则暂不存在）；另保留既有 `ER模型与3NF设计说明.md` 与 `sequence-diagram.mermaid` / `class-diagram.mermaid` / `ER图_研数盾16表.{png,svg}`（基线 16 表版）。
