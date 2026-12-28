# 研数盾 (Research Data Guard)

科研数据治理平台 —— 异常影响追踪系统

## 技术栈

- **前端**: Vue 3 + Element Plus + ECharts + Pinia + Vue Router
- **后端**: FastAPI + SQLAlchemy ORM + PyMySQL + JWT
- **数据库**: MySQL 8（**30 张基表** = 22 张业务表（含冷表 `audit_log_archive` 与冲刺新增 3 表：`quality_check_run`/`experiment_version`/`experiment_config`）+ 8 张实验中心支撑表（6 `lab_*` + 2 `backup_*`）；**85 索引**（业务表 69 全 BTREE + 实验支撑 16，含 1 个 HASH）；**15 视图**（14 业务 + 1 实验 `v_lab_dataset_basic`）；3 函数 + 8 存储过程 + 23 触发器 + 1 事件）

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
│   ├── sql/                    # 数据库脚本（17 支 .sql，按序号执行；另有 backup_db.ps1 备份脚本）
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
│   │   ├── 14_cleanup_exp3.sql    # 实验三并发实验残留清理（按 FK 顺序，DDL 账号执行，可选）
│   │   ├── 15_lab_center.sql      # 实验中心增量：+8 表（6 lab_* + 2 backup_*）+1 视图 v_lab_dataset_basic +3 账号（rdg_backup / rdg_lab_admin / rdg_lab_demo），幂等可重跑（需 root）
│   │   ├── 16_reviews.sql         # 实验复核任务、事件和索引
│   │   └── 17_publish_readiness.sql  # 发布检查视图与发布事务
│   ├── app/
│   │   ├── core/               # 配置、数据库、安全、依赖、统一错误处理（errors.py）
│   │   ├── models/             # ORM 模型（19 张表；冷表 audit_log_archive 由归档过程直接 SQL 写入，不建 ORM 模型）
│   │   ├── schemas/            # Pydantic DTO
│   │   ├── api/v1/             # 15 个 Router 模块（auth/projects/datasets/imports/quality/repairs/versions/experiments/lineage/stats/audit/ai + 实验中心 lab/lab_backup/lab_acl）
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
    │   ├── router/             # Vue Router（11 主导航：工作空间 3 + 治理与分析 5 + 平台 3）
    │   ├── views/              # 29 个视图（含 Login；本冲刺新增 QualityReport / PermissionMatrix / BatchList / System；实验中心 Lab.vue + views/lab/ 8 个面板）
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

`-Demo` 在本机回环地址 13306 创建独立数据库，首次按 `backend/sql/bootstrap.txt` 导入基础表、冲刺增量、种子数据和实验中心，并为本机演示账号生成随机数据库口令，写入 `backend/.env`。默认从 `C:\Program Files\MySQL\MySQL Server 8.0\bin` 读取 MySQL 程序，可设置 `RDG_MYSQL_BIN` 指向其他安装目录。演示数据保存在 `.rdg-demo`（兼容旧的 `.git/rdg-demo`），停止前后端时保留。已有配置或目录时不会重新导入种子数据。若使用自己的数据库，请提前配置 `backend/.env` 内的 `DATABASE_URL` 和 `READONLY_DATABASE_URL`。后续启动可直接运行以下命令。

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
mysql -u root -p < backend/sql/15_lab_center.sql   # 须用 root（含 SET PERSIST / 建账号 / 全局授权）
mysql -u root -p < backend/sql/16_reviews.sql
mysql -u root -p < backend/sql/17_publish_readiness.sql
```

> `13_sprint_verify.sql` 只读自检（断言 32 项）；`14_sprint_seed.sql` 幂等，可重复执行；`14_cleanup_exp3.sql` 仅用于清理实验三并发实验的残留数据（按外键顺序，需 DDL 账号），常规初始化**不需要**执行；**`15_lab_center.sql` 幂等**（`CREATE TABLE IF NOT EXISTS` / `CREATE OR REPLACE VIEW` / `CREATE USER IF NOT EXISTS` / `INSERT ... WHERE NOT EXISTS`），可重复执行不重复种子；它含 `SET PERSIST log_bin_trust_function_creators = 1`、`CREATE USER` 与 `GRANT ... ON *.*`，**必须用 root（或具备 SYSTEM_VARIABLES_ADMIN / SYSTEM_USER / CREATE USER 的账号）执行**，因此不放入「最小权限账号」的常规脚本集合。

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

## 发布检查与实验复核衔接

CSV 导入生成草稿后，在版本页打开「修复与发布」。执行质检后可核对质检批次、覆盖样本数、开放异常与豁免数量；通过检查的草稿需要审核员及以上权限才能发布。发布事务对目标版本加行锁，复用 `v_publish_readiness` 重新检查条件。审计日志记录发布时的质检批次和豁免数量。

从旧快照生成修复版本后，应在新版本上检查并发布。已发布的修复版本可以直接跳转「实验复核」，查看引用旧快照的关联实验。既有已发布快照继续可读，页面会如实显示历史质检记录是否存在。发布检查核对当前启用规则与最近批次的样本覆盖量；调过质检规则后应重新运行检查。

独立演示库启动时自动补齐增量脚本。自建库已部署 16 号脚本时，执行一次 `mysql -u root -p < backend/sql/17_publish_readiness.sql`。全新环境按 `backend/sql/bootstrap.txt` 初始化。

## 实验复核与复现包

本版增加「实验复核」导航（`/reviews`）。已完成 01–15 初始化的自建库执行一次 `mysql -u root -p < backend/sql/16_reviews.sql`。独立演示库用 `scripts/start.ps1 -Demo` 时自动补建复核表。全新演示库和 CI 使用 `backend/sql/bootstrap.txt`。升级前生成的备份缺少复核表及其记录，请按对应版本恢复后再执行增量脚本。

1. 登录管理员，在「实验复核」查看 S003。系统按原始版本实际用途查找引用实验，匹配一条修复记录与一个实验。分派时创建 `experiment_review`，后续操作按修订号检查并发更新，写入 `review_event` 与审计日志。
2. 分派给复核员，查看原值、修复值与质检批次。点击「解读影响」查看事实及建议。配置 `DEEPSEEK_API_KEY` 后使用已有模型接口解读用途、变动字段与指标，离线时显示规则结论和来源。未记录的质检结果会明确标出。
3. 关联已使用 V1.1 的 E2，查看同名同划分的六项指标、复现配置和对比图。也可由编辑登记新复跑实验，原配置随记录复制，在外部训练环境运行后录入真实指标。
4. 复核人或项目负责人选择结论并填写依据。「已完成对照」要求有可比实测指标、对照实验已完成，且修复版本含有原样本并无相关开放异常。「排除影响」需要记录判断依据。重开后可以继续处理，既往结案证据仍可查看。
5. 在复核页或实验详情下载 ZIP。解压后打开 `report.html` 查看或打印报告，`manifest.json` 记录复现配置与缺失项，`inputs/` 保存各输入版本 CSV，`metrics.json` 和 `reviews.json` 保存指标、复核快照。图像和模型训练代码由实验负责人另行提供。可在解压目录执行 `sha256sum -c SHA256SUMS` 核对完整性。

## 答辩演示链路

在「数据血缘」输入样本 `S003`，查看各实验实际引用的版本与用途。演示种子中，V1.0 的标签异常已在 V1.1 中修复。仍引用 V1.0 的实验会标为「历史输入待复核」。V1.1 的记录可单独查看。表格显示对应版本最近一次质检批次，未运行质检的版本显示「暂无质检记录」。样本追踪结果支持导出 CSV。


导入 CSV → 质检（异常检出）→ 发布 V1.0 → 实验 E1 → 修复异常 → 生成 V1.1 → 实验 E2 → 实验对比 → 血缘追踪

## 数据库能力清单（07~09 脚本新增）

> 本节为 07~09 阶段的增量清单（数字为当时口径）；`13_sprint_enhance.sql` 落地后的**全库当前总数**为 **8 存储过程 / 3 函数 / 13 视图 / 23 触发器（14 BEFORE 防篡改 + 9 AFTER 同步）/ 1 事件 / 61 索引 / 20 表**，本冲刺增量见文末「本冲刺增量」。

**存储过程 7 个**

| 过程 | 作用 | 关键设计 |
|------|------|---------|
| `sp_publish_version` | 发布版本 | `SELECT ... FOR UPDATE` 行锁 + 发布检查视图 + SIGNAL 中断 |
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
python -m pytest tests -q      # 146 passed（126 既有 + 20 实验中心；QA 复验口径见 docs/测试报告.md）

# 容器化一键启动（MySQL 首次启动按文件名顺序自动执行 backend/sql 下 01→15 脚本）
docker compose up -d --build
# 前端 http://localhost:8080   接口文档 http://localhost:8000/docs
```

CI（`.github/workflows/ci.yml`）：MySQL 8 服务容器 → 按 `backend/sql/bootstrap.txt` 初始化 → pytest（包含实验中心）；前端 `npm ci` + `vite build`。

> 说明：本机开发用 `.env` 里的 `rdg_app` 最小权限账号；容器部署用 `rdg_app@'%'`（由 `08_admin.sql` 创建），因为容器间连接不走 localhost。
> 实验中心（`/lab`）新增的 3 个账号（`rdg_backup` / `rdg_lab_admin` / `rdg_lab_demo`）只建 `@'localhost'`（最小权限，不对公网/容器网段开放）；容器化部署时 backend 以 `mysql` 主机连接不会命中这 3 个账号，`/lab` 的 DDL/备份/恢复/授权能力按设计降级为 503 + 中文提示，只读 Tab（视图/索引/完整性/过程与触发器清单/并发/创新点只读部分）仍可用。本地 `uvicorn` 部署（推荐）无此限制。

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

---

## 2026-12-22 增量：数据库实验中心（`/lab` + `15_lab_center.sql` + 认证增量）

> PRD：`docs/PRD-lab-2026-12-22.md`；架构：`docs/ARCH-lab-2026-12-22.md`；逐项对照（18 项踩分点 → Tab/按钮/接口/实测数字 + 3 分钟答辩话术）：**`docs/踩分点对照说明.md`**。

### 数据库（`backend/sql/15_lab_center.sql`，205 行，root 执行，幂等可重跑）

- **+8 张基表**（至此 **28 张基表** = 20 业务 + 8 实验支撑）：
  - `lab_view_dataset`（3 行种子 `L-001~L-003`，可见视图基表）、**`v_lab_dataset_basic`**（+1 视图，单表纯投影 → 可更新；至此 **14 视图**）
  - `lab_hash_demo`（**MEMORY** 引擎）使用 [GeoNames cities1000 快照](backend/app/data/README.md) 的 172,619 条地名记录。按地名编号查询，分别跳过和使用 `idx_lab_hash_key` 索引，预热后交替执行 20 轮，显示耗时中位数和执行计划。
    - MySQL 重启会清空 MEMORY 表。后端启动时从本地快照填充空表，也会迁移原版五行样本。若只重启了 MySQL，管理员可在「实验中心 → 索引 → HASH 实验表」中点击「重建 HASH 演示数据」。
  - `lab_ref_parent`（3 行，`pid PK` + `uk_lab_ref_name`）、`lab_ref_child`（2 行，`fk_lab_child_parent`）——实体/参照完整性演示
  - `lab_acl_demo`（2 行）——自主存取控制被授权对象
  - `lab_lock_demo`（2 行，`balance=100/100`，`CHECK (balance >= 0)`）——并发控制演示
  - `backup_record`（备份台账：`backup_id PK`、`file_name`、`file_size`、`trigger_type ENUM('manual','schedule','pre_restore')`、`operator_id→sys_user`、`status ENUM('success','failed')`、`error_msg`、`duration_ms`、`created_at`）
  - `backup_schedule`（单行配置：`id TINYINT PK CHECK(id=1)`、`enabled`、`interval_hours`、`daily_time`、`keep_n`、`last_run_at`、`next_run_at`、`updated_by`、`updated_at`；种子 `enabled=0, interval_hours=6, keep_n=7`）
- **+3 个账号**（均 `@'localhost'`，`mysql_native_password`）：`rdg_backup`（`SELECT, SHOW VIEW, TRIGGER, EVENT ON research_data_guard.*` + `SHOW_ROUTINE ON *.*`，供 mysqldump）、`rdg_lab_admin`（库级 `ALL PRIVILEGES ... WITH GRANT OPTION` + `SELECT ON mysql.*` + `SYSTEM_USER ON *.*`，供 DDL/GRANT/恢复）、`rdg_lab_demo`（初始仅 `USAGE`，ACL 演示被授权方）。账号共 **7 名 / 10 行**（root、rdg_app×2、rdg_ro×2、rdg_ai_ro×2、rdg_backup、rdg_lab_admin、rdg_lab_demo）。
- 脚本内两处为「让最小权限账号能完成 mysqldump / 恢复」的必要语句（已注释说明）：`SET PERSIST log_bin_trust_function_creators = 1`（避免 1419）、`GRANT SYSTEM_USER ON *.* TO 'rdg_lab_admin'@'localhost'`（避免 `CREATE DEFINER=... VIEW` 导入报 1227）。
- **全库口径（实查）**：28 表 / 14 视图 / 3 函数 / 8 过程 / 23 触发器 / 1 事件 / **77 索引**（业务 61 全 BTREE + 实验支撑 16，含 `lab_hash_demo` 的 HASH 1 条）/ 账号 7 名 10 行。
- `backend/.env` 追加 3 条 DSN（`LAB_ADMIN_DATABASE_URL` / `BACKUP_DATABASE_URL` / `LAB_DEMO_DATABASE_URL`）与 `BACKUP_DIR=backups`；新增 `backend/.env.example`（占位）。`config.py` 对应字段均有默认值 → 缺失时对应能力 503 降级、`/lab` 不 500。

### 后端（15 个 Router 模块；实验中心 36 个端点，前缀 `/api/v1/lab`）

- 读类（登录即可）：`GET /lab/overview`（对象计数 + 基线 5 项 + 基线守恒判定 + 能力就绪）、`/lab/catalog`、`/lab/views`、`/lab/views/{name}/rows`、`/lab/views/{name}/definition`、`/lab/indexes`、`/lab/indexes/hash`、`/lab/routines`、`/lab/triggers`、`/lab/triggers/{name}`、`/lab/acl/accounts`、`/lab/acl/grants`、`/lab/acl/ai-readonly-check`、`/lab/innovations`、`/lab/backups`、`/lab/backup-schedule`。
- 执行类（**仅 admin**，member → 403）：`POST /lab/views/ensure`、`/lab/views/demo/query`（查询为登录可读，写演示为 admin）、`/lab/views/demo/update`、`/lab/views/demo/reset`、`/lab/indexes/hash/reseed`、`/lab/integrity/run`、`/lab/routines/run`（**白名单** 5 个只读对象）、`/lab/triggers/demo`、`/lab/concurrency/run`（3 场景）、`/lab/backup`、`/lab/backups/prune`、`/lab/backups/{id}/download`（admin 附件下载）、`/lab/backups/{id}/restore`（**手输 `RESTORE`** 确认）、`PUT /lab/backup-schedule`、`/lab/acl/grant`、`/lab/acl/revoke`、`/lab/acl/test`、`/lab/reset-demo`。
- 认证增量（`api/v1/auth.py`）：`POST /auth/change-password`（旧密码校验 + 强度规则 + bcrypt 重哈希 + 审计 `change_password`，detail 不含口令）、`POST /auth/users/{user_id}/reset-password`（admin，审计 `reset_password`）。
- 关键实现（`app/core/lab_service.py`，约 2.5k 行；`lab_db.py` 提供 4 档连接与 `redact()`）：
  - 备份：`mysqldump` argv 列表（不经 shell）+ `MYSQL_PWD` 环境变量，`--single-transaction --routines --triggers --events --no-tablespaces --set-gtid-purged=OFF`，**不带 `--databases`**；文件 `backups/research_data_guard_YYYYMMDD_HHMMSS.sql`。
  - 恢复：校验确认词 → `db.rollback()` 释放本请求元数据锁 → 自动 **`pre_restore` 快照** → 正则剥离 dump 中 `DEFINER=...`（实测 49 处）→ `mysql.exe` 导入 → 丢弃连接池 → **重授 `rdg_ro@localhost` 4 条例程级 `EXECUTE`**（MySQL 8 的 `DROP PROCEDURE/FUNCTION` 会连带清除 `mysql.procs_priv` 授权，返回体 `regranted_routines=4`）→ 校验 20 张业务表 + 基线 → 补录台账/审计/重算 `next_run_at` → 删临时文件。实跑：`ms=2364`、`baseline_ok=true`（`audit_log.lab_backup_restore`）。
  - 调度：`lifespan` 启动守护线程 `rdg-lab-scheduler`（30 s 轮询，`WHERE next_run_at = :old` 条件更新抢占；`RDG_DISABLE_SCHEDULER=1` 禁用；**单后端进程假设**——多 worker 会重复触发，已在代码注释与本处说明）。
  - 并发：`lab_lock_demo` + `rdg_app` 两条独立连接 + 线程；场景 1 `FOR UPDATE` 阻塞（实测 `waited_ms=1288`，终值 110）、场景 2 `NOWAIT` → **3572** + 重试成功、场景 3 无锁 110（丢失更新）vs 加锁 120。
  - 审计：`audit_log` 新增 action `lab_view_ensure` / `lab_view_update` / `lab_view_reset` / `lab_index_reseed` / `lab_integrity_demo` / `lab_routine_call` / `lab_trigger_demo` / `lab_backup_create` / `lab_backup_restore` / `lab_backup_schedule` / `lab_acl_grant` / `lab_acl_revoke` / `lab_acl_test`（+ `lab_concurrency_run` / `lab_reset_demo` / `change_password` / `reset_password`），`detail` 经 `redact()` 脱敏，不含口令/DSN/哈希。
  - 降级：`LabConfigMissing` 统一 503；缺 `LAB_ADMIN_DATABASE_URL` 时 `overview` 触发器/事件计数走 `rdg_app` 可读口径。

### 前端（`/lab` 数据库实验中心）

- 新增 `src/views/Lab.vue`（壳页：页头对象计数 + 基线守恒 6 项 + 「刷新基线」+「重启演示数据」+ 8 Tab 懒加载）与 `src/views/lab/` 8 个面板：`LabViewsPanel` / `LabIndexesPanel` / `LabIntegrityPanel` / `LabRoutinePanel` / `LabBackupPanel` / `LabAclPanel` / `LabConcurrencyPanel` / `LabInnovationsPanel`。
- 路由与导航：`router/index.js` 新增 `/lab`（name `Lab`）；`router/navigation.js` 平台组新增 `['lab', '实验中心']` → **11 项主导航**（工作空间 3 + 治理与分析 5 + 平台 3）；`App.vue` 面包屑 `Lab: '数据库实验中心'`；`Glyph.vue` 新增 `lab` 图标。
- Element Plus 按需注册：新增 `ElCollapse` / `ElCollapseItem` / `ElInputNumber` / `ElSwitch` / `ElTooltip` → 注册组件 **40** 个（模板使用 34，缺失 0）。
- 门禁脚本：`scan_registrations.mjs` 改为递归 `src/views/**/*.vue`（扫描 30 个文件 = 29 视图 + `App.vue`）；`verify_routes.mjs` 菜单项 9→**11**，新增 `['/lab','/lab']` 用例。实跑：`REGISTRATION_CHECK: PASS`、`ROUTE_CHECK: PASS | activeMenu: PASS`、`npm run build` **0 error**（`Lab-*.js` 78.69 kB / gzip 24.38 kB）。

### 测试

- `backend/tests/conftest.py`（`RDG_DISABLE_SCHEDULER=1` + 表/凭据就绪守卫）、`backend/tests/test_lab.py`（**20** 个用例：权限门、overview、视图清单/查询/更新/复原、索引统计、HASH 证据、完整性 5 例、过程白名单、触发器 1644、备份 guard/404、ACL 全周期、账号授权口径、AI 只读 1142、并发 3 场景、创新点无哈希泄露、改密/重置/强度、reset-demo 幂等）。
- 全量回归：`pytest tests -q` → **146 passed**（126 既有未改断言 + 20 新增）。

### 文档

- 新增 `docs/踩分点对照说明.md`、`docs/PRD-lab-2026-12-22.md`、`docs/ARCH-lab-2026-12-22.md`；同步更新 `docs/数据字典.md`、`docs/技术验收表-K01-K20.md`、`docs/测试报告.md`、`docker-compose.yml` 注释（`01→15`）与 DSN 占位。

### 演示口径（一句话版）

- **对象**：28 表（20 业务 + 8 实验支撑）/ 14 视图（13 业务 + `v_lab_dataset_basic`）/ 3 函数 / 8 过程 / 23 触发器 / 1 事件 / 77 索引（业务 61 全 BTREE，`lab_hash_demo` 另含 HASH 1）/ 7 账号名 10 行 / 11 主导航。
- **基线守恒**：写操作只落 `lab_*`、`backup_*`、`v_lab_dataset_basic`（基表 `lab_view_dataset`）与 `sys_user.password`；其余演示主数据（`dataset=1`、`dataset_version=3`、`quality_rule=9`、`sample_record=15`、`quality_issue open=1`、`sys_user=3`）一条不动；`audit_log` 只增（测试与演示留痕）。
- **凭据边界**：口令只在 `backend/.env`；接口/日志/页面不出现 DSN、口令、bcrypt 哈希（`/lab/innovations` 只给 `3/3`、`60/60`、`$2b$` 前缀等统计）。
