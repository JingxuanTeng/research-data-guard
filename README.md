# 研数盾 (Research Data Guard)

科研数据治理平台 —— 异常影响追踪系统

## 技术栈

- **前端**: Vue 3 + Element Plus + ECharts + Pinia + Vue Router
- **后端**: FastAPI + SQLAlchemy ORM + PyMySQL + JWT
- **数据库**: MySQL 8（16 张表 + 索引 + 视图 + 存储过程 + 触发器）

## 核心功能

1. **数据导入与质检** — CSV 上传、表头校验、行级质检规则（required/unique/enum/format）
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
│   ├── sql/                    # 数据库脚本
│   │   ├── 01_schema.sql       # 16 表 DDL（PK/FK/UNIQUE/CHECK）
│   │   ├── 02_index.sql        # 索引
│   │   ├── 03_view.sql         # 3 个视图（血缘边/版本摘要/实验对比）
│   │   ├── 04_proc.sql         # 2 个存储过程（发布/对比）
│   │   ├── 05_trigger.sql      # 5 个触发器（计数维护/回写/审计）
│   │   └── 06_seed.sql         # 种子数据（答辩演示）
│   ├── app/
│   │   ├── core/               # 配置、数据库、安全、依赖
│   │   ├── models/             # ORM 模型（16 表）
│   │   ├── schemas/            # Pydantic DTO
│   │   ├── api/v1/             # 10 个 Router 模块
│   │   └── main.py             # FastAPI 入口
│   ├── requirements.txt
│   └── .env
└── frontend/
    ├── src/
    │   ├── api/                # Axios 封装
    │   ├── stores/             # Pinia（用户/项目）
    │   ├── router/             # Vue Router
    │   ├── views/              # 7 个页面
    │   ├── styles/
    │   └── App.vue
    ├── package.json
    └── vite.config.js
```

## 快速开始

### 1. 数据库

```bash
mysql -u root -p < backend/sql/01_schema.sql
mysql -u root -p < backend/sql/02_index.sql
mysql -u root -p < backend/sql/03_view.sql
mysql -u root -p < backend/sql/04_proc.sql
mysql -u root -p < backend/sql/05_trigger.sql
mysql -u root -p < backend/sql/06_seed.sql
```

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

## 演示账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin | 管理员 |
| alice | alice123 | 编辑 |
| bob | bob123 | 审核员 |

## 答辩演示链路

导入 CSV → 质检（异常检出）→ 发布 V1.0 → 实验 E1 → 修复异常 → 生成 V1.1 → 实验 E2 → 实验对比 → 血缘追踪
