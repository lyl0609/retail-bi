-- ============================================================================
-- 分层数仓建表脚本:ODS(原始)→ DWD(明细)→ meta(质量元数据)
-- DWS(聚合)/ADS(应用)由 dws_views.sql / ads_views.sql 构建
-- 对应论文"数据仓库分层设计"章节;脚本可重复执行(先 DROP 再 CREATE)
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS ods;
CREATE SCHEMA IF NOT EXISTS dwd;
CREATE SCHEMA IF NOT EXISTS dws;   -- DWS/ADS schema 在此统一创建,视图脚本可独立重跑
CREATE SCHEMA IF NOT EXISTS ads;
CREATE SCHEMA IF NOT EXISTS meta;

-- ===================== ODS 层:原始数据落地(保留全部脏数据)=====================
-- 数值/时间列用 TEXT 保留原始文本,确保任意脏值都能原样落库;
-- 类型解析与清洗在 DWD 层完成(ODS 只负责可追溯)
DROP TABLE IF EXISTS ods.retail_raw;
CREATE TABLE ods.retail_raw (
    invoice_no   VARCHAR(20),
    stock_code   VARCHAR(20),
    description  TEXT,
    quantity     TEXT,
    invoice_date TEXT,
    unit_price   TEXT,
    customer_id  VARCHAR(20),
    country      VARCHAR(40)
);

-- ===================== DWD 层:清洗后明细 =====================
-- 事实表依赖维度表,必须先删事实表;CASCADE 同时清理旧 DWS/ADS 依赖对象
DROP TABLE IF EXISTS dwd.fact_sales CASCADE;
DROP TABLE IF EXISTS dwd.fact_invoice CASCADE;
DROP TABLE IF EXISTS dwd.dim_date CASCADE;
DROP TABLE IF EXISTS dwd.dim_product CASCADE;
DROP TABLE IF EXISTS dwd.dim_customer CASCADE;
DROP TABLE IF EXISTS dwd.dim_country CASCADE;

-- 日期维(层次:年 → 季 → 月 → 日,支持下钻/上卷)
CREATE TABLE dwd.dim_date (
    date_key   DATE PRIMARY KEY,
    year       SMALLINT NOT NULL,
    quarter    SMALLINT NOT NULL,
    month      SMALLINT NOT NULL,
    month_cn   VARCHAR(10) NOT NULL,
    day        SMALLINT NOT NULL,
    weekday    SMALLINT NOT NULL,
    is_weekend BOOLEAN NOT NULL
);

-- 商品维(描述已规范化:去空白/去控制字符,同编码取最高频描述)
CREATE TABLE dwd.dim_product (
    stock_code  VARCHAR(20) PRIMARY KEY,
    description VARCHAR(200)
);

-- 客户维(含首单日期,支撑 RFM 的 R/F 计算)
CREATE TABLE dwd.dim_customer (
    customer_id      VARCHAR(20) PRIMARY KEY,
    country          VARCHAR(40),
    first_order_date DATE
);

-- 国家维(中文名 + 大洲分组,支撑国家/大洲两级下钻)
CREATE TABLE dwd.dim_country (
    country    VARCHAR(40) PRIMARY KEY,
    country_cn VARCHAR(40),
    region_cn  VARCHAR(20)
);

-- 销售事实表(发票行粒度:每行 = 发票中的一条商品明细,粒度含数量/单价,
-- InvoiceNo + StockCode 组合不唯一——同一发票可多次出现同一商品)
-- 保留取消单/退货/异常价格行并以标记字段区分,分析时统一按"有效销售口径"过滤
CREATE TABLE dwd.fact_sales (
    sale_id      BIGSERIAL PRIMARY KEY,
    invoice_no   VARCHAR(20) NOT NULL,
    stock_code   VARCHAR(20) NOT NULL REFERENCES dwd.dim_product(stock_code),
    customer_id  VARCHAR(20) REFERENCES dwd.dim_customer(customer_id),
    country      VARCHAR(40) NOT NULL REFERENCES dwd.dim_country(country),
    date_key     DATE NOT NULL REFERENCES dwd.dim_date(date_key),
    hour_of_day  SMALLINT,
    quantity     INTEGER,
    unit_price   NUMERIC(10,3),
    total_amount NUMERIC(12,2),
    -- 标记列不设 DEFAULT:COPY 漏列时直接报错,避免脏数据被静默归入有效销售口径
    is_cancelled BOOLEAN NOT NULL,
    is_return    BOOLEAN NOT NULL,
    is_bad_price BOOLEAN NOT NULL
);
CREATE INDEX idx_fact_sales_date ON dwd.fact_sales(date_key);
CREATE INDEX idx_fact_sales_product ON dwd.fact_sales(stock_code);
CREATE INDEX idx_fact_sales_customer ON dwd.fact_sales(customer_id);
CREATE INDEX idx_fact_sales_country ON dwd.fact_sales(country);
-- 退货分析只命中约 1 万行,部分索引避免全表扫描
CREATE INDEX idx_fact_sales_return ON dwd.fact_sales(date_key) WHERE is_return;

-- 发票事实表(发票粒度,事实表粒度分级)
-- 订单量/客单价/复购率直接在此粒度统计,避免在明细层反复 COUNT(DISTINCT)
-- 度量列不设 DEFAULT:COPY 缺列时直接报错,避免漏列被静默写成 0
CREATE TABLE dwd.fact_invoice (
    invoice_no      VARCHAR(20) PRIMARY KEY,
    customer_id     VARCHAR(20) REFERENCES dwd.dim_customer(customer_id),
    country         VARCHAR(40) NOT NULL REFERENCES dwd.dim_country(country),
    date_key        DATE NOT NULL REFERENCES dwd.dim_date(date_key),
    hour_of_day     SMALLINT,
    item_rows       INTEGER NOT NULL,           -- 该发票原始明细行数
    valid_rows      INTEGER NOT NULL,           -- 有效销售行数
    qty             INTEGER NOT NULL,           -- 有效行数量合计
    revenue         NUMERIC(12,2) NOT NULL,     -- 有效行金额合计
    return_amount   NUMERIC(12,2) NOT NULL,     -- 负数量行金额绝对值(退货金额)
    cancelled_rows  INTEGER NOT NULL,           -- 取消行数
    has_valid_sales BOOLEAN NOT NULL,           -- 是否含有效销售行
    is_cancelled    BOOLEAN NOT NULL,           -- 发票号是否以 C 开头
    CONSTRAINT chk_fact_invoice_rows CHECK (valid_rows BETWEEN 0 AND item_rows),
    CONSTRAINT chk_fact_invoice_valid CHECK (has_valid_sales = (valid_rows > 0)),
    CONSTRAINT chk_fact_invoice_cancelled_rows CHECK (cancelled_rows BETWEEN 0 AND item_rows),
    CONSTRAINT chk_fact_invoice_return_amount CHECK (return_amount >= 0),
    CONSTRAINT chk_fact_invoice_cancelled CHECK (is_cancelled = (upper(left(invoice_no, 1)) = 'C'))
);

-- ===================== meta 层:ETL 质量元数据 =====================
-- 每个清洗环节一行,供数据质量报告与 ADS 质量视图共用,保证报告可追溯
DROP TABLE IF EXISTS meta.etl_quality_stats CASCADE;
CREATE TABLE meta.etl_quality_stats (
    check_key  TEXT PRIMARY KEY,   -- 机器可读键,如 raw_rows / dedup_rows
    check_name TEXT NOT NULL,      -- 中文检查项名称
    layer      TEXT NOT NULL,      -- 所属层:ODS / DWD
    row_count  BIGINT NOT NULL,    -- 行数
    pct        NUMERIC(6,2),       -- 占原始行数比例(%)
    note       TEXT                -- 口径备注
);
