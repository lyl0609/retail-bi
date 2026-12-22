# -*- coding: utf-8 -*-
"""多维聚合查询层(Online Retail 分层数仓版)

常用聚合按维度组合路由到 ADS/DWS 预聚合视图(时间 ROLLUP、大洲×国家 CUBE、
月×国家/商品预聚合),复杂组合保留 DWD 明细钻透。维度/指标/表名全部来自
代码白名单,过滤值参数化,从根本上防 SQL 注入(论文素材)。
"""
from datetime import date, timedelta

import pandas as pd

from db import engine

# 有效销售口径(与 DWS/ADS 层一致):排除取消单、退货行、异常价格行
VALID_SALES = 'NOT f.is_cancelled AND NOT f.is_return AND NOT f.is_bad_price'

# 通用 OLAP 单次返回上限;覆盖商品维全量(4,070),防止超大多维结果拖垮接口
MAX_OLAP_ROWS = 5000

# 维度白名单:名称 → (别名, 列名, 表名)
DIMENSIONS = {
    'time.year':        ('d', 'year', 'dwd.dim_date'),
    'time.quarter':     ('d', 'quarter', 'dwd.dim_date'),
    'time.month':       ('d', 'month', 'dwd.dim_date'),
    'customer.country': ('c', 'country_cn', 'dwd.dim_country'),
    'country.region':   ('c', 'region_cn', 'dwd.dim_country'),
    'product.item':     ('p', 'stock_code', 'dwd.dim_product'),
}

# 指标白名单:名称 → 聚合表达式
METRICS = {
    'revenue':         'SUM(f.total_amount)',
    'orders':          'COUNT(DISTINCT f.invoice_no)',
    'qty':             'SUM(f.quantity)',
    'avg_order_value': 'ROUND(SUM(f.total_amount) / NULLIF(COUNT(DISTINCT f.invoice_no), 0), 2)',
    'avg_unit_price':  'ROUND(SUM(f.total_amount) / NULLIF(SUM(f.quantity), 0), 2)',
}

# 返回列名的中文别名(前端/AI 表格直接显示)
_DIM_LABELS = {
    'time.year': '年份', 'time.quarter': '季度', 'time.month': '月份',
    'customer.country': '国家', 'country.region': '大洲', 'product.item': '商品编码',
}
_METRIC_LABELS = {
    'revenue': '销售额', 'orders': '订单量', 'qty': '销量',
    'avg_order_value': '客单价', 'avg_unit_price': '件均价',
}

# 时间趋势粒度 → (ROLLUP 层级 gid, SELECT 列)
_TREND_LEVELS = {
    'year': (3, 'year'),
    'quarter': (1, 'year, quarter'),
    'month': (0, 'year, quarter, month'),
}

# 快路径使用的维度列映射
_TIME_COLS = {'time.year': 'year', 'time.quarter': 'quarter', 'time.month': 'month'}
_GEO_COLS = {'customer.country': 'country_cn', 'country.region': 'region_cn'}
# 月×国家预聚合中的列表达式(该视图无 quarter 列,按 month 派生)
_MONTH_GEO_EXPR = {
    'time.year': 'year',
    'time.quarter': '((month - 1) / 3 + 1)',
    'time.month': 'month',
    'customer.country': 'country_cn',
    'country.region': 'region_cn',
}


def _parse_filters(filters):
    """解析并校验过滤条件,返回 [(维度, 别名, 列名, 值, 表名)]

    格式错误或时间维度值非整数时抛 ValueError(由路由映射为 400),
    未知维度抛 KeyError。
    """
    parsed = []
    for raw in filters:
        raw = raw.strip()
        if not raw:
            continue
        dim, sep, val = raw.partition('=')
        dim, val = dim.strip(), val.strip()
        if not sep or not dim or not val:
            raise ValueError(f'过滤条件格式错误:{raw!r},应为 维度=值')
        if dim not in DIMENSIONS:
            raise KeyError(dim)
        if dim in _TIME_COLS:
            try:
                val = int(val)
            except ValueError as exc:
                raise ValueError(f'时间维度过滤值必须是整数:{raw!r}') from exc
        alias, col, table = DIMENSIONS[dim]
        parsed.append((dim, alias, col, val, table))
    return parsed


def _metric_sql(metric, prefix=''):
    """预聚合视图上的指标聚合表达式(列名与视图列一致)"""
    revenue = f'{prefix}revenue'
    orders = f'{prefix}orders'
    qty = f'{prefix}qty'
    if metric == 'revenue':
        return f'SUM({revenue}) AS "销售额"'
    if metric == 'orders':
        return f'SUM({orders}) AS "订单量"'
    if metric == 'qty':
        return f'SUM({qty}) AS "销量"'
    if metric == 'avg_order_value':
        return (f'ROUND(SUM({revenue}) / NULLIF(SUM({orders}), 0), 2) '
                f'AS "客单价"')
    if metric == 'avg_unit_price':
        return (f'ROUND(SUM({revenue}) / NULLIF(SUM({qty}), 0), 2) '
                f'AS "件均价"')
    raise KeyError(f'指标 {metric} 不支持预聚合路径')


def _month_bounds(start, end):
    """把 YYYY-MM-DD 转成 (year, month) 边界条件,供月粒度视图过滤"""
    where, params = [], {}
    if start:
        where.append('(year, month) >= (%(start_y)s, %(start_m)s)')
        params['start_y'], params['start_m'] = int(start[:4]), int(start[5:7])
    if end:
        where.append('(year, month) <= (%(end_y)s, %(end_m)s)')
        params['end_y'], params['end_m'] = int(end[:4]), int(end[5:7])
    return where, params


def _is_month_aligned(start, end):
    """月粒度快路径仅接受月初/月末边界,否则回退明细保证日期精确"""
    if start and int(start[8:10]) != 1:
        return False
    if end:
        year, month, day = int(end[:4]), int(end[5:7]), int(end[8:10])
        next_first = date(year + (month == 12), month % 12 + 1, 1)
        if day != (next_first - timedelta(days=1)).day:
            return False
    return True


def _run_agg(from_sql, select_dims, group_cols, metrics, where, params,
             order_cols, prefix=''):
    """执行预聚合视图上的分组聚合查询"""
    where_sql = f"WHERE {' AND '.join(where)}" if where else ''
    sql = f"""
        SELECT {', '.join(select_dims + [_metric_sql(m, prefix) for m in metrics])}
        FROM {from_sql}
        {where_sql}
        GROUP BY {', '.join(group_cols)}
        ORDER BY {', '.join(order_cols)}
        LIMIT {MAX_OLAP_ROWS}
    """
    return pd.read_sql(sql, engine, params=params).to_dict(orient='records')


def _time_fast_path(dimensions, metrics, parsed_filters, start, end):
    """纯时间维度 → 日粒度预聚合 + 日期维,支持任意日期范围"""
    if not dimensions or not set(dimensions) <= set(_TIME_COLS):
        return None
    if not set(metrics) <= set(METRICS):
        return None
    where, params = [], {}
    for i, (dim, _, _, val, _) in enumerate(parsed_filters):
        if dim not in _TIME_COLS:
            return None
        where.append(f'd.{_TIME_COLS[dim]} = %(f{i})s')
        params[f'f{i}'] = val
    if start:
        where.append('s.date_key >= %(start)s')
        params['start'] = start
    if end:
        where.append('s.date_key <= %(end)s')
        params['end'] = end
    group_cols = [f'd.{_TIME_COLS[d]}' for d in dimensions]
    select_dims = [f'd.{_TIME_COLS[d]} AS "{_DIM_LABELS[d]}"' for d in dimensions]
    from_sql = 'dws.mv_sales_day s JOIN dwd.dim_date d ON s.date_key = d.date_key'
    return _run_agg(from_sql, select_dims, group_cols, metrics, where, params,
                    group_cols, prefix='s.')


def _geo_fast_path(dimensions, metrics, parsed_filters):
    """纯国家/大洲维度(无日期) → CUBE 国家行,按销售额降序"""
    if not dimensions or not set(dimensions) <= set(_GEO_COLS):
        return None
    if not set(metrics) <= set(METRICS):
        return None
    where, params = ['gid = 0'], {}
    for i, (dim, _, _, val, _) in enumerate(parsed_filters):
        if dim not in _GEO_COLS:
            return None
        where.append(f'{_GEO_COLS[dim]} = %(f{i})s')
        params[f'f{i}'] = val
    group_cols = [_GEO_COLS[d] for d in dimensions]
    select_dims = [f'{_GEO_COLS[d]} AS "{_DIM_LABELS[d]}"' for d in dimensions]
    order_cols = ['SUM(revenue) DESC'] if 'revenue' in metrics else group_cols
    return _run_agg('ads.v_sales_country_cube', select_dims, group_cols,
                    metrics, where, params, order_cols)


def _month_geo_fast_path(dimensions, metrics, parsed_filters, start, end):
    """时间/地理任意组合 → 月×国家预聚合(如"英国月度销售")

    月粒度视图只能按月粒度过滤,日期不在月边界时返回 None 交由明细路径。
    """
    if not dimensions:
        return None
    if not set(dimensions) <= set(_MONTH_GEO_EXPR):
        return None
    if not set(metrics) <= set(METRICS):
        return None
    if not _is_month_aligned(start, end):
        return None
    where, params = [], {}
    for i, (dim, _, _, val, _) in enumerate(parsed_filters):
        if dim not in _MONTH_GEO_EXPR:
            return None
        where.append(f'{_MONTH_GEO_EXPR[dim]} = %(f{i})s')
        params[f'f{i}'] = val
    bound_where, bound_params = _month_bounds(start, end)
    where.extend(bound_where)
    params.update(bound_params)
    group_cols = [_MONTH_GEO_EXPR[d] for d in dimensions]
    select_dims = [f'{_MONTH_GEO_EXPR[d]} AS "{_DIM_LABELS[d]}"' for d in dimensions]
    if not set(dimensions) & set(_TIME_COLS) and 'revenue' in metrics:
        order_cols = ['SUM(revenue) DESC']
    else:
        order_cols = group_cols
    return _run_agg('dws.mv_sales_month_country', select_dims, group_cols,
                    metrics, where, params, order_cols)


def _product_fast_path(dimensions, metrics, parsed_filters, start, end):
    """商品维度 → 商品预聚合;按销售额降序,结果即排名

    日期仅在月边界时按 (year, month) 过滤,否则回退明细保证精确。
    """
    if dimensions != ['product.item']:
        return None
    if not set(metrics) <= {'revenue', 'qty'}:
        return None
    if not _is_month_aligned(start, end):
        return None
    where, params = [], {}
    for i, (dim, _, _, val, _) in enumerate(parsed_filters):
        if dim != 'product.item':
            return None
        where.append(f'stock_code = %(f{i})s')
        params[f'f{i}'] = val
    bound_where, bound_params = _month_bounds(start, end)
    where.extend(bound_where)
    params.update(bound_params)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ''
    select_metrics = [
        'SUM(revenue) AS "销售额"' if m == 'revenue' else 'SUM(qty) AS "销量"'
        for m in metrics
    ]
    sql = f"""
        SELECT stock_code AS "商品编码", {', '.join(select_metrics)}
        FROM dws.mv_sales_month_product
        {where_sql}
        GROUP BY stock_code
        ORDER BY SUM(revenue) DESC
        LIMIT {MAX_OLAP_ROWS}
    """
    return pd.read_sql(sql, engine, params=params).to_dict(orient='records')


def _detail_query(dims_spec, mets_spec, parsed_filters, start, end):
    """DWD 明细钻透(白名单 + 参数化 + 有效销售口径)"""
    # JOIN 集合 = SELECT 维度表 ∪ 过滤条件涉及的维度表
    needed = {t for _, _, _, t in dims_spec}
    needed |= {table for *_, table in parsed_filters}
    joins = ['JOIN dwd.dim_date d ON f.date_key = d.date_key']
    if 'dwd.dim_country' in needed:
        joins.append('JOIN dwd.dim_country c ON f.country = c.country')
    if 'dwd.dim_product' in needed:
        joins.append('JOIN dwd.dim_product p ON f.stock_code = p.stock_code')

    where, params = [], {}
    for i, (_, alias, col, val, _) in enumerate(parsed_filters):
        pname = f'f{i}'
        where.append(f'{alias}.{col} = %({pname})s')
        params[pname] = val
    if start:
        where.append('f.date_key >= %(start)s')
        params['start'] = start
    if end:
        where.append('f.date_key <= %(end)s')
        params['end'] = end

    select_cols = [f'{a}.{c} AS "{_DIM_LABELS[d]}"' for d, a, c, _ in dims_spec]
    select_cols += [f'{expr} AS "{_METRIC_LABELS[name]}"' for name, expr in mets_spec]
    group_cols = [f'{a}.{c}' for _, a, c, _ in dims_spec]

    sql = (
        f"SELECT {', '.join(select_cols)} "
        f"FROM dwd.fact_sales f {' '.join(joins)} "
        f"WHERE {VALID_SALES}"
        + (f" AND {' AND '.join(where)}" if where else '')
        + f" GROUP BY {', '.join(group_cols)} ORDER BY {', '.join(group_cols)}"
        + f" LIMIT {MAX_OLAP_ROWS}"
    )
    return pd.read_sql(sql, engine, params=params).to_dict(orient='records')


def olap_query(dimensions, metrics, filters, start=None, end=None):
    """通用多维聚合:优先走预聚合快路径,否则 DWD 明细钻透"""
    dims_spec = [(d, *DIMENSIONS[d]) for d in dimensions]
    mets_spec = [(m, METRICS[m]) for m in metrics]
    parsed_filters = _parse_filters(filters)

    # 惰性分发:命中即返回,避免重复执行被丢弃的聚合查询
    result = _time_fast_path(dimensions, metrics, parsed_filters, start, end)
    if result is not None:
        return result
    if not start and not end:
        result = _geo_fast_path(dimensions, metrics, parsed_filters)
        if result is not None:
            return result
    result = _month_geo_fast_path(
        dimensions, metrics, parsed_filters, start, end)
    if result is not None:
        return result
    result = _product_fast_path(
        dimensions, metrics, parsed_filters, start, end)
    if result is not None:
        return result
    return _detail_query(dims_spec, mets_spec, parsed_filters, start, end)


def dim_labels(dimensions):
    """维度 key → 中文列名清单(导出 Excel 时用于合并单元格定位)"""
    return [_DIM_LABELS[d] for d in dimensions]


def _to_records(df):
    """DataFrame → JSON 安全记录列表:先转 object 再替换,NaN 才能变 None"""
    return df.astype(object).where(pd.notna(df), None).to_dict(orient='records')


def kpi_overview():
    """KPI 卡片:销售额/订单量/销量/客单价/平均单价/客户数/复购率(ADS 视图)"""
    sql = """
        SELECT k.revenue, k.orders, k.qty, k.avg_order_value, k.avg_unit_price,
               c.customers, c.repeat_customers, c.repeat_rate
        FROM ads.v_kpi_summary k, ads.v_customer_kpi c
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')[0]


def sales_trend(granularity='month'):
    """时间趋势(年/季/月下钻):ROLLUP 算子视图按 gid 取对应层级"""
    gid, cols = _TREND_LEVELS.get(granularity, _TREND_LEVELS['month'])
    sql = f"""
        SELECT {cols}, revenue, orders, qty
        FROM ads.v_sales_time_rollup
        WHERE gid = {gid}
        ORDER BY {cols}
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def trend_with_growth():
    """月度趋势 + 环比/同比(ADS ROLLUP 月度行,窗口函数计算增长率)"""
    sql = """
        WITH m AS (
            SELECT year, month, revenue, orders
            FROM ads.v_sales_time_rollup
            WHERE gid = 0
        )
        SELECT year, month, revenue, orders,
               ROUND((revenue - LAG(revenue, 1) OVER w)
                     / NULLIF(LAG(revenue, 1) OVER w, 0) * 100, 1) AS mom_pct,
               ROUND((revenue - LAG(revenue, 12) OVER w)
                     / NULLIF(LAG(revenue, 12) OVER w, 0) * 100, 1) AS yoy_pct
        FROM m
        WINDOW w AS (ORDER BY year, month)
        ORDER BY year, month
    """
    return _to_records(pd.read_sql(sql, engine))


def sales_by_country():
    """国家销售分布(CUBE 算子视图,gid=0 国家行;含英文名供地图匹配)"""
    sql = """
        SELECT country, country_cn, region_cn, revenue, orders, qty
        FROM ads.v_sales_country_cube
        WHERE gid = 0
        ORDER BY revenue DESC
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def sales_by_region():
    """大洲销售分布(CUBE 算子视图,gid=1 大洲行)"""
    sql = """
        SELECT region_cn, revenue, orders
        FROM ads.v_sales_country_cube
        WHERE gid = 1
        ORDER BY revenue DESC
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def top_products(top=10):
    """商品销售 Top-N(DWS 商品预聚合是商品分析底座,此处直接消费)"""
    sql = f"""
        SELECT stock_code, MAX(description) AS description,
               SUM(revenue) AS revenue, SUM(qty) AS qty
        FROM dws.mv_sales_month_product
        GROUP BY stock_code ORDER BY revenue DESC LIMIT {int(top)}
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def abc_analysis():
    """ABC 商品分类汇总(A 类贡献 80%,ADS 视图)"""
    sql = """
        SELECT abc_class, COUNT(*) AS products, ROUND(SUM(revenue)) AS revenue
        FROM ads.v_abc_analysis
        GROUP BY abc_class ORDER BY abc_class
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def rfm_segments():
    """RFM 客户价值分层汇总(ADS 视图)"""
    sql = """
        SELECT segment, customers, ROUND(revenue) AS revenue
        FROM ads.v_rfm_summary
        ORDER BY revenue DESC
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def sales_by_hour():
    """下单时段分布(ADS 视图,发票起始小时口径)"""
    sql = """
        SELECT hour_of_day, orders, revenue
        FROM ads.v_sales_hour
        ORDER BY hour_of_day
    """
    return pd.read_sql(sql, engine).to_dict(orient='records')


def returns_monthly():
    """月度退货分析(ADS 视图,与质量统计同口径)"""
    sql = """
        SELECT year, month, return_rows, return_amount
        FROM ads.v_returns_monthly
        ORDER BY year, month
    """
    return _to_records(pd.read_sql(sql, engine))


def quality_stats():
    """数据质量统计(ADS 视图,与 meta/质量报告同源)"""
    sql = "SELECT * FROM ads.v_quality_stats"
    return pd.read_sql(sql, engine).to_dict(orient='records')[0]
