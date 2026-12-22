-- ============================================================================
-- ADS 应用层视图:指标视图 + OLAP 算子视图
-- 覆盖 KPI / 复购 / ABC / RFM / 时段 / 退货 / 质量统计,
-- 以及 ROLLUP / CUBE / GROUPING SETS 三类标准多维聚合算子
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS ads;

-- ---------- 指标视图 ----------

-- KPI 汇总(销售额/订单量/销量/客单价/平均单价)
DROP VIEW IF EXISTS ads.v_kpi_summary CASCADE;
CREATE VIEW ads.v_kpi_summary AS
SELECT COALESCE(SUM(revenue), 0) AS revenue,
       COALESCE(SUM(orders), 0)  AS orders,
       COALESCE(SUM(qty), 0)     AS qty,
       COALESCE(ROUND(SUM(revenue) / NULLIF(SUM(orders), 0), 2), 0) AS avg_order_value,
       COALESCE(ROUND(SUM(revenue) / NULLIF(SUM(qty), 0), 3), 0)    AS avg_unit_price
FROM dws.mv_sales_day;

-- 客户 KPI(客户数/复购客户数/复购率,基于有效发票口径)
DROP VIEW IF EXISTS ads.v_customer_kpi CASCADE;
CREATE VIEW ads.v_customer_kpi AS
WITH per_customer AS (
    SELECT customer_id, COUNT(*) AS invoice_count
    FROM dwd.fact_invoice
    WHERE customer_id IS NOT NULL AND NOT is_cancelled AND has_valid_sales
    GROUP BY customer_id
)
SELECT COUNT(*) AS customers,
       COALESCE(SUM(CASE WHEN invoice_count > 1 THEN 1 ELSE 0 END), 0) AS repeat_customers,
       COALESCE(ROUND(SUM(CASE WHEN invoice_count > 1 THEN 1 ELSE 0 END)::numeric
             / NULLIF(COUNT(*), 0) * 100, 1), 0) AS repeat_rate
FROM per_customer;

-- 商品 ABC 分类(A 类累计贡献 80% 销售额,帕累托)
DROP VIEW IF EXISTS ads.v_abc_analysis CASCADE;
CREATE VIEW ads.v_abc_analysis AS
WITH product_revenue AS (
    -- 从 DWS 商品预聚合汇总,避免每次 ABC 分析重扫 53.6 万行明细
    SELECT stock_code, MAX(description) AS description,
           SUM(revenue) AS revenue, SUM(qty) AS qty
    FROM dws.mv_sales_month_product
    GROUP BY stock_code
),
cumulative AS (
    SELECT *,
           SUM(revenue) OVER (ORDER BY revenue DESC) AS cum_revenue,
           SUM(revenue) OVER ()                      AS total_revenue
    FROM product_revenue
)
SELECT stock_code, description, revenue, qty,
       CASE WHEN cum_revenue <= 0.80 * total_revenue THEN 'A'
            WHEN cum_revenue <= 0.95 * total_revenue THEN 'B'
            ELSE 'C' END AS abc_class,
       ROUND(cum_revenue / NULLIF(total_revenue, 0) * 100, 1) AS cum_pct
FROM cumulative;

-- RFM 客户分层明细:含 R/F/M 得分(1~5)与 8 层分群
-- R 活跃阈值 = 数据截止日前 90 天;F/M 阈值按批发业务特征设定
DROP VIEW IF EXISTS ads.v_rfm_segments CASCADE;
CREATE VIEW ads.v_rfm_segments AS
WITH base AS (
    SELECT customer_id,
           MAX(date_key) AS last_date,
           COUNT(*)      AS freq,
           SUM(revenue)  AS money
    FROM dwd.fact_invoice
    WHERE customer_id IS NOT NULL AND NOT is_cancelled AND has_valid_sales
    GROUP BY customer_id
),
scored AS (
    SELECT b.customer_id, b.last_date, b.freq, b.money,
           (x.max_date - b.last_date) AS recency_days,
           CASE WHEN (x.max_date - b.last_date) <= 30  THEN 5
                WHEN (x.max_date - b.last_date) <= 60  THEN 4
                WHEN (x.max_date - b.last_date) <= 120 THEN 3
                WHEN (x.max_date - b.last_date) <= 240 THEN 2
                ELSE 1 END AS r_score,
           CASE WHEN b.freq >= 20 THEN 5
                WHEN b.freq >= 10 THEN 4
                WHEN b.freq >= 5  THEN 3
                WHEN b.freq >= 2  THEN 2
                ELSE 1 END AS f_score,
           CASE WHEN b.money >= 10000 THEN 5
                WHEN b.money >= 5000  THEN 4
                WHEN b.money >= 2000  THEN 3
                WHEN b.money >= 500   THEN 2
                ELSE 1 END AS m_score
    FROM base b
    CROSS JOIN (SELECT MAX(date_key) AS max_date FROM dwd.fact_sales) x
)
SELECT customer_id, last_date, freq, money, recency_days,
       r_score, f_score, m_score,
       CASE
           WHEN recency_days <= 90 AND freq >= 5 AND money >= 3000 THEN '重要价值客户'
           WHEN recency_days <= 90 AND freq >= 5                   THEN '重要发展客户'
           WHEN recency_days <= 90 AND money >= 3000               THEN '重要保持客户'
           WHEN recency_days <= 90                                THEN '新客户'
           WHEN freq >= 5 AND money >= 3000                        THEN '重要挽留客户'
           WHEN money >= 3000                                      THEN '一般保持客户'
           WHEN freq >= 5                                          THEN '一般价值客户'
           ELSE '流失客户'
       END AS segment
FROM scored;

-- RFM 分层汇总(客户数与销售额)
DROP VIEW IF EXISTS ads.v_rfm_summary CASCADE;
CREATE VIEW ads.v_rfm_summary AS
SELECT segment,
       COUNT(*) AS customers,
       ROUND(SUM(money), 2) AS revenue
FROM ads.v_rfm_segments
GROUP BY segment;

-- 下单时段分布(发票粒度:按发票起始小时归类,订单合计与 KPI 一致)
DROP VIEW IF EXISTS ads.v_sales_hour CASCADE;
CREATE VIEW ads.v_sales_hour AS
SELECT hour_of_day,
       COUNT(*)     AS orders,
       SUM(revenue) AS revenue
FROM dwd.fact_invoice
WHERE NOT is_cancelled AND has_valid_sales AND hour_of_day IS NOT NULL
GROUP BY hour_of_day;

-- 月度退货分析(全部负数量行,与质量统计 return_rows 同口径)
-- 说明:本数据集带金额的退货基本都在 C 开头取消发票内,非取消退货行多为零金额调整;
-- 若排除取消单,退货金额会恒为 0,故此处统计全部负数量行。
DROP VIEW IF EXISTS ads.v_returns_monthly CASCADE;
CREATE VIEW ads.v_returns_monthly AS
SELECT d.year, d.month,
       COUNT(*) AS return_rows,
       ROUND(SUM(ABS(f.total_amount)), 2) AS return_amount
FROM dwd.fact_sales f
JOIN dwd.dim_date d ON f.date_key = d.date_key
WHERE f.is_return
GROUP BY d.year, d.month;

-- 数据质量统计(从 meta 质量元数据透视,与报告同源)
DROP VIEW IF EXISTS ads.v_quality_stats CASCADE;
CREATE VIEW ads.v_quality_stats AS
SELECT MAX(CASE WHEN check_key = 'raw_rows'               THEN row_count END) AS raw_rows,
       MAX(CASE WHEN check_key = 'dedup_rows'             THEN row_count END) AS dedup_rows,
       MAX(CASE WHEN check_key = 'dwd_rows'               THEN row_count END) AS total_rows,
       MAX(CASE WHEN check_key = 'cancelled_rows'         THEN row_count END) AS cancelled_rows,
       MAX(CASE WHEN check_key = 'return_rows'            THEN row_count END) AS return_rows,
       MAX(CASE WHEN check_key = 'bad_price_rows'         THEN row_count END) AS bad_price_rows,
       MAX(CASE WHEN check_key = 'missing_customer_rows'  THEN row_count END) AS missing_customer_rows,
       MAX(CASE WHEN check_key = 'missing_description_rows' THEN row_count END) AS missing_description_rows,
       MAX(CASE WHEN check_key = 'invalid_time_rows'      THEN row_count END) AS invalid_time_rows,
       MAX(CASE WHEN check_key = 'invoice_rows'           THEN row_count END) AS invoice_rows,
       MAX(CASE WHEN check_key = 'cancelled_rows'         THEN pct END) AS cancelled_pct,
       MAX(CASE WHEN check_key = 'return_rows'            THEN pct END) AS return_pct,
       MAX(CASE WHEN check_key = 'bad_price_rows'         THEN pct END) AS bad_price_pct,
       MAX(CASE WHEN check_key = 'missing_customer_rows'  THEN pct END) AS missing_customer_pct,
       MAX(CASE WHEN check_key = 'cross_date_invoices'    THEN row_count END) AS cross_date_invoices,
       MAX(CASE WHEN check_key = 'cross_country_invoices' THEN row_count END) AS cross_country_invoices
FROM meta.etl_quality_stats;

-- ---------- OLAP 算子视图 ----------

-- ① 上卷/下钻:时间维 ROLLUP(年 → 季 → 月)
--    gid=0 月行 / gid=1 季度行 / gid=3 年行 / gid=7 总计
DROP VIEW IF EXISTS ads.v_sales_time_rollup CASCADE;
CREATE VIEW ads.v_sales_time_rollup AS
SELECT d.year, d.quarter, d.month,
       SUM(s.revenue) AS revenue,
       SUM(s.orders)  AS orders,
       SUM(s.qty)     AS qty,
       GROUPING(d.year, d.quarter, d.month) AS gid
FROM dws.mv_sales_day s
JOIN dwd.dim_date d ON s.date_key = d.date_key
GROUP BY ROLLUP(d.year, d.quarter, d.month);

-- ② 切块:CUBE 生成 大洲 × 国家 全组合
--    gid 是 GROUPING 位掩码,不是普通数值:
--    gid=0 国家行 / gid=1 大洲行 / gid=2 仅国家行(大洲函数依赖于国家,
--    即国家决定大洲,与 gid=0 度量重复,CUBE 固有分支) / gid=3 总计
--    消费方必须按 gid 过滤,禁止用列 IS NULL 判断层级或对视图整体求和
DROP VIEW IF EXISTS ads.v_sales_country_cube CASCADE;
CREATE VIEW ads.v_sales_country_cube AS
SELECT region_cn, country_cn,
       MAX(country) AS country,   -- 英文国名,供前端世界地图匹配
       SUM(revenue) AS revenue,
       SUM(orders)  AS orders,
       SUM(qty)     AS qty,
       GROUPING(region_cn, country_cn) AS gid
FROM dws.mv_sales_month_country
GROUP BY CUBE(region_cn, country_cn);

-- ③ 切片:GROUPING SETS 同时生成 月×大洲 / 月 / 大洲 三种粒度
--    gid 是 GROUPING 位掩码:0 月×大洲 / 1 月 / 6 大洲;消费方必须按 gid 过滤
DROP VIEW IF EXISTS ads.v_sales_grouping_sets CASCADE;
CREATE VIEW ads.v_sales_grouping_sets AS
SELECT year, month, region_cn,
       SUM(revenue) AS revenue,
       SUM(orders)  AS orders,
       GROUPING(year, month, region_cn) AS gid
FROM dws.mv_sales_month_country
GROUP BY GROUPING SETS (
    (year, month, region_cn),
    (year, month),
    (region_cn)
);
