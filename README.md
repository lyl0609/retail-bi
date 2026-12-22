# 基于多维数据模型的零售销售 BI 分析与可视化系统

基于 UCI Online Retail 公开数据集的毕业设计项目:分层数据仓库(ODS/DWD/DWS/ADS)→ 星型模型与 OLAP 多维分析 → Web 可视化工作台。

代码仓库:<https://github.com/lyl0609/retail-bi>

## 技术栈

| 层次 | 选型 |
|---|---|
| 数据仓库 / OLAP | PostgreSQL 16+(星型模型 + ROLLUP/CUBE/GROUPING SETS + 物化视图) |
| ETL | Python 3.12 + pandas |
| 后端 API | FastAPI + SQLAlchemy |
| 前端 | Vue 3 + ECharts 5 + Element Plus |
| 数据源 | UCI Online Retail(英国在线零售批发商,2010-12 ~ 2011-12,54.19 万行) |
| 查询助手 | 规则引擎(关键词匹配 + 受控查询模板,不调用大模型) |

> 不使用 Docker,全部组件 Windows 原生安装。

## 数据集

- 原始记录:541,909 行,8 个字段(发票号 / 商品编码 / 描述 / 数量 / 单价 / 客户 ID / 国家 / 日期)
- 时间范围:2010-12-01 ~ 2011-12-09
- 清洗后 DWD 明细:536,641 行;发票 25,900 张(其中取消发票 3,836 张)
- 数据质量报告(ETL 自动生成):`docs/数据质量报告.md`

## 分层数仓

`ODS(原始落地)→ DWD(4 维 + 双粒度事实)→ DWS(3 个物化视图)→ ADS(11 个应用视图)`

- 维度:日期(年/季/月/日)、商品、客户、国家(大洲→国家)
- 事实:`fact_sales`(发票行粒度)、`fact_invoice`(发票粒度)
- 有效销售口径:排除取消单、退货行、异常价格行
- OLAP 算子:ROLLUP(时间)、CUBE(大洲×国家)、GROUPING SETS(月×大洲)

## 目录结构

```
├── backend/                 # FastAPI 后端
│   ├── main.py              # API 入口(分析接口 + 导出 + 规则问答)
│   ├── queries.py           # 查询层(预聚合快路径 + DWD 明细钻透)
│   ├── config.py            # 数据库配置(URL.create + fail-fast 校验)
│   ├── db.py                # 数据库引擎
│   └── services/assistant.py  # 规则引擎(自然语言问数 + 业务洞察)
├── etl/                     # ETL 与数仓构建
│   ├── main.py              # 入口(单事务:DDL→COPY→meta→ANALYZE→视图→校验)
│   ├── benchmark.py         # 性能对比(预聚合 vs 明细直查)
│   ├── extract.py           # 原始文件读取(编码回退 / 必需列校验)
│   ├── transform.py         # 清洗、4 维、双事实表、质量统计
│   ├── quality.py           # 数据质量报告生成
│   ├── load.py              # COPY 装载、质量元数据、视图构建、回读校验
│   ├── schema.sql           # ODS / DWD / meta 建表
│   ├── dws_views.sql        # 3 个物化视图
│   └── ads_views.sql        # 指标视图 + OLAP 算子视图
├── frontend/                # Vue3 工作台(9 个页面:取数中心 + 7 个预设看板 + 查询助手)
├── data/raw/                # 原始数据放置目录(Online Retail.xlsx 不入库,下载见 data/raw/README.md)
└── docs/                    # 设计、指标、质量、答辩、报告等文档
```

## 快速开始

> 以下命令均在项目根目录执行,每个步骤可新开终端运行。

### 1. 环境要求

- Python 3.12(项目内 `.venv`)
- Node.js 18+
- PostgreSQL 16+(默认 5432 端口)

### 2. 创建数据库并配置

```sql
CREATE DATABASE retail_dw;
```

复制 `.env.example` 为 `.env`,填写数据库密码:

```
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=你的密码
DB_NAME=retail_dw
```

### 3. 安装依赖

```bash
# 创建虚拟环境(已存在可跳过)
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt

# 前端依赖
cd frontend && npm install && cd ..
```

### 4. 构建数据仓库(幂等,可重复执行)

> 数据集 `data/raw/Online Retail.xlsx` 需从 UCI 下载后放入该目录(约 23 MB,未纳入版本库)。
> 下载地址与步骤见 [`data/raw/README.md`](data/raw/README.md):<https://archive.ics.uci.edu/dataset/352/online+retail>

```bash
cd etl
../.venv/Scripts/python.exe main.py
```

成功后生成 `docs/数据质量报告.md`。装载、视图构建与行数校验在同一事务内完成,失败自动回滚并保留上一次成功数据;质量报告在事务提交后生成,报告失败不影响已装载数据(退出码非 0)。

性能对比实验(可选,依赖已完成的 ETL):

```bash
cd etl
../.venv/Scripts/python.exe benchmark.py
# 生成 docs/性能对比报告.md
```

### 5. 启动后端(端口 8000)

```bash
cd backend
../.venv/Scripts/python.exe -m uvicorn main:app --port 8000
# 接口文档: http://127.0.0.1:8000/docs
```

### 6. 启动前端(端口 5173,已配置 /api 代理)

```bash
cd frontend
npm run dev
# 浏览器打开 http://localhost:5173
```

### 7. 端到端验证(可选)

```bash
cd etl
../.venv/Scripts/python.exe verify.py
# 数据层/报告/文档/接口/前端构建全量断言;--rerun-etl 额外验证两次 ETL 幂等
```

## 主要接口

| 接口 | 说明 |
|---|---|
| `GET /api/kpi/overview` | KPI(销售额 / 订单量 / 销量 / 客单价 / 平均单价 / 客户数 / 复购客户数 / 复购率) |
| `GET /api/sales/trend?granularity=year\|quarter\|month` | 时间趋势(ROLLUP 下钻) |
| `GET /api/sales/trend-growth` | 月度环比 / 同比 |
| `GET /api/sales/by-country`、`/api/sales/by-region` | 国家 / 大洲分布(CUBE) |
| `GET /api/sales/top-products` | 商品销售 Top-N |
| `GET /api/analysis/abc`、`/api/analysis/rfm` | ABC 分类 / RFM 客户分层 |
| `GET /api/sales/by-hour` | 下单时段分布 |
| `GET /api/meta/quality`、`/api/orders/returns-monthly` | 数据质量 / 月度退货 |
| `GET /api/ai/insight` | 规则引擎业务洞察 |
| `GET /api/olap/query` | 通用多维聚合(预聚合快路径 + 明细钻透) |
| `POST /api/ai/query` | 规则引擎自然语言问数 |
| `GET /api/export/*` | CSV 导出(带 BOM,Excel 直接打开) |

## 文档

- 实践报告:`docs/实践报告.md`(课程提交稿,Word 版:`docs/实践报告.docx`)
- 多维模型设计:`docs/多维模型设计.md`
- 指标字典:`docs/指标字典.md`
- 数据质量报告:`docs/数据质量报告.md`(ETL 自动生成)
- 数据治理效果量化:`docs/数据治理效果量化.md`
- 性能对比报告:`docs/性能对比报告.md`(benchmark 自动生成)
- 业务专题分析:`docs/业务专题分析.md`
- 数据解读与答辩讲稿:`docs/数据解读与答辩讲稿.md`
- AI 辅助使用说明:`docs/AI使用说明.md`
- 核心内容自测题:`docs/核心内容自测题.md`

## 实施进度

- [x] 数据获取与分层数仓(ODS / DWD / DWS / ADS)
- [x] 双粒度事实表 + 4 张维度表
- [x] 指标视图 + OLAP 算子视图
- [x] 后端查询切换与预聚合快路径
- [x] 规则引擎自然语言问数
- [x] 数据质量报告与指标字典
- [x] 取数中心(多维自选取数 + Excel 全量导出)
- [x] 前端界面改版(清爽白风格、字体/卡片/热力图调整)
- [x] 性能对比实验报告(docs/性能对比报告.md)
- [x] 端到端验证脚本(etl/verify.py)
- [x] 课程提交材料整理(实践报告、AI 使用说明、截图)
