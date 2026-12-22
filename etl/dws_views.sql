-- ============================================================================
-- DWS 聚合层(物化视图)
-- 有效销售口径:排除取消单、退货行、异常价格行
-- 每次构建先 DROP 再 CREATE,保证重跑 ETL 时聚合数据同步刷新
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS dws;

-- 日粒度销售(趋势分析入口,支持任意时间维度聚合)
DROP MATERIALIZED VIEW IF EXISTS dws.mv_sales_day CASCADE;
CREATE MATERIALIZED VIEW dws.mv_sales_day AS
SELECT date_key,
       SUM(total_amount)          AS revenue,
       COUNT(DISTINCT invoice_no) AS orders,
       SUM(quantity)              AS qty
FROM dwd.fact_sales
WHERE NOT is_cancelled AND NOT is_return AND NOT is_bad_price
GROUP BY date_key;
CREATE UNIQUE INDEX ux_mv_sales_day_date ON dws.mv_sales_day(date_key);

-- 月 × 国家(国家/大洲贡献度分析,预聚合立方体)
DROP MATERIALIZED VIEW IF EXISTS dws.mv_sales_month_country CASCADE;
CREATE MATERIALIZED VIEW dws.mv_sales_month_country AS
SELECT d.year, d.month, f.country, c.country_cn, c.region_cn,
       SUM(f.total_amount)          AS revenue,
       COUNT(DISTINCT f.invoice_no) AS orders,
       SUM(f.quantity)              AS qty
FROM dwd.fact_sales f
JOIN dwd.dim_date d    ON f.date_key = d.date_key
JOIN dwd.dim_country c ON f.country = c.country
WHERE NOT f.is_cancelled AND NOT f.is_return AND NOT f.is_bad_price
GROUP BY d.year, d.month, f.country, c.country_cn, c.region_cn;
CREATE UNIQUE INDEX ux_mv_sales_month_country
    ON dws.mv_sales_month_country(year, month, country);

-- 月 × 商品(商品分析/ABC 基础)
DROP MATERIALIZED VIEW IF EXISTS dws.mv_sales_month_product CASCADE;
CREATE MATERIALIZED VIEW dws.mv_sales_month_product AS
SELECT d.year, d.month, p.stock_code, p.description,
       SUM(f.total_amount) AS revenue,
       SUM(f.quantity)     AS qty
FROM dwd.fact_sales f
JOIN dwd.dim_date d    ON f.date_key = d.date_key
JOIN dwd.dim_product p ON f.stock_code = p.stock_code
WHERE NOT f.is_cancelled AND NOT f.is_return AND NOT f.is_bad_price
GROUP BY d.year, d.month, p.stock_code, p.description;
CREATE UNIQUE INDEX ux_mv_sales_month_product
    ON dws.mv_sales_month_product(year, month, stock_code);

-- 新建物化视图后立即收集统计信息,不依赖 autoanalyze
ANALYZE dws.mv_sales_day;
ANALYZE dws.mv_sales_month_country;
ANALYZE dws.mv_sales_month_product;
