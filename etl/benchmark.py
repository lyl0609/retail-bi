# -*- coding: utf-8 -*-
"""性能对比实验:DWS 物化视图 / ADS 视图 vs DWD 明细直查

对同一聚合查询分别走预聚合与明细扫描:每路径预热 1 次,随后交替测量 5 轮,
生成 docs/性能对比报告.md(数据库查询级微基准,论文"系统测试"素材)。
运行:python etl/benchmark.py(需先完成 ETL)
"""
import logging
import statistics
import sys
import time

from sqlalchemy import text

from config import PERF_REPORT_PATH
from load import ADVISORY_LOCK_KEY, LOCK_TIMEOUT, get_engine

logger = logging.getLogger(__name__)

# 与 backend/queries.py 的有效销售口径保持一致(口径变更需同步)
VALID_SALES = 'NOT f.is_cancelled AND NOT f.is_return AND NOT f.is_bad_price'
ROUNDS = 5
# 与 backend/queries.py 的 MAX_OLAP_ROWS 保持一致(生产明细回退上限)
PROD_OLAP_LIMIT = 5000

# 每组:同一聚合的两种实现(预聚合 / 明细直查)及场景说明
CASES = (
    {
        'name': '月 × 国家销售额',
        'scene': 'DWS 月×国家预聚合立方体',
        'caller': '通用 OLAP 的时间×国家组合',
        'detail_note': '全量聚合',
        'pre_agg': """
            SELECT year, month, country_cn,
                   ROUND(SUM(revenue), 2) AS revenue,
                   SUM(orders) AS orders,
                   SUM(qty) AS qty
            FROM dws.mv_sales_month_country
            GROUP BY year, month, country_cn
            ORDER BY year, month, country_cn
        """,
        'detail': f"""
            SELECT d.year, d.month, c.country_cn,
                   ROUND(SUM(f.total_amount), 2) AS revenue,
                   COUNT(DISTINCT f.invoice_no) AS orders,
                   SUM(f.quantity) AS qty
            FROM dwd.fact_sales f
            JOIN dwd.dim_date d ON f.date_key = d.date_key
            JOIN dwd.dim_country c ON f.country = c.country
            WHERE {VALID_SALES}
            GROUP BY d.year, d.month, c.country_cn
            ORDER BY d.year, d.month, c.country_cn
        """,
    },
    {
        'name': '月 × 商品销售额',
        'scene': 'DWS 商品预聚合(商品分析底座)',
        'caller': '无直接 API;商品 Top-N/ABC 在 DWS 上按商品聚合',
        'detail_note': f'全量聚合;生产明细回退带 LIMIT {PROD_OLAP_LIMIT}',
        'pre_agg': """
            SELECT year, month, stock_code,
                   ROUND(SUM(revenue), 2) AS revenue,
                   SUM(qty) AS qty
            FROM dws.mv_sales_month_product
            GROUP BY year, month, stock_code
            ORDER BY year, month, stock_code
        """,
        'detail': f"""
            SELECT d.year, d.month, p.stock_code,
                   ROUND(SUM(f.total_amount), 2) AS revenue,
                   SUM(f.quantity) AS qty
            FROM dwd.fact_sales f
            JOIN dwd.dim_date d ON f.date_key = d.date_key
            JOIN dwd.dim_product p ON f.stock_code = p.stock_code
            WHERE {VALID_SALES}
            GROUP BY d.year, d.month, p.stock_code
            ORDER BY d.year, d.month, p.stock_code
        """,
    },
    {
        'name': '月度销售趋势',
        'scene': 'ADS 时间 ROLLUP 视图(gid=0)',
        'caller': '/api/sales/trend 与环比/同比',
        'detail_note': '全量聚合',
        'pre_agg': """
            SELECT year, month,
                   ROUND(SUM(revenue), 2) AS revenue,
                   SUM(orders) AS orders,
                   SUM(qty) AS qty
            FROM ads.v_sales_time_rollup
            WHERE gid = 0
            GROUP BY year, month
            ORDER BY year, month
        """,
        'detail': f"""
            SELECT d.year, d.month,
                   ROUND(SUM(f.total_amount), 2) AS revenue,
                   COUNT(DISTINCT f.invoice_no) AS orders,
                   SUM(f.quantity) AS qty
            FROM dwd.fact_sales f
            JOIN dwd.dim_date d ON f.date_key = d.date_key
            WHERE {VALID_SALES}
            GROUP BY d.year, d.month
            ORDER BY d.year, d.month
        """,
    },
    {
        'name': 'KPI 销售指标汇总',
        'scene': 'ADS KPI 视图(销售指标部分)',
        'caller': '/api/kpi/overview(不含客户 KPI 视图)',
        'detail_note': '全量聚合',
        'pre_agg': """
            SELECT ROUND(revenue, 2) AS revenue, orders, qty
            FROM ads.v_kpi_summary
        """,
        'detail': f"""
            SELECT ROUND(SUM(f.total_amount), 2) AS revenue,
                   COUNT(DISTINCT f.invoice_no) AS orders,
                   SUM(f.quantity) AS qty
            FROM dwd.fact_sales f
            WHERE {VALID_SALES}
        """,
    },
    {
        'name': '国家销售额分布',
        'scene': 'ADS 大洲×国家 CUBE(gid=0)',
        'caller': '/api/sales/by-country',
        'detail_note': '全量聚合',
        'pre_agg': """
            SELECT country_cn,
                   ROUND(revenue, 2) AS revenue,
                   orders, qty
            FROM ads.v_sales_country_cube
            WHERE gid = 0
            ORDER BY revenue DESC
        """,
        'detail': f"""
            SELECT c.country_cn,
                   ROUND(SUM(f.total_amount), 2) AS revenue,
                   COUNT(DISTINCT f.invoice_no) AS orders,
                   SUM(f.quantity) AS qty
            FROM dwd.fact_sales f
            JOIN dwd.dim_country c ON f.country = c.country
            WHERE {VALID_SALES}
            GROUP BY c.country_cn
            ORDER BY revenue DESC
        """,
    },
)


class _MaxLevelFilter(logging.Filter):
    """WARNING 及以下输出到 stdout,ERROR 及以上输出到 stderr"""

    def __init__(self, level: int):
        super().__init__()
        self._level = level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < self._level


def _configure_logging() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(message)s', datefmt='%H:%M:%S')
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    stdout_handler.addFilter(_MaxLevelFilter(logging.ERROR))
    root.addHandler(stdout_handler)
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.ERROR)
    stderr_handler.setFormatter(formatter)
    root.addHandler(stderr_handler)


def _timed(conn, sql: str) -> float:
    started = time.perf_counter()
    conn.execute(text(sql)).fetchall()
    return (time.perf_counter() - started) * 1000


def _measure_pair(conn, pre_sql: str, detail_sql: str):
    """预热 1 次(同时取结果做一致性校验)后交替测量 ROUNDS 轮

    返回 (预聚合结果, 明细结果, 预聚合计时列表, 明细计时列表)。
    """
    pre_rows = conn.execute(text(pre_sql)).fetchall()
    detail_rows = conn.execute(text(detail_sql)).fetchall()
    pre_times, detail_times = [], []
    for _ in range(ROUNDS):
        pre_times.append(_timed(conn, pre_sql))
        detail_times.append(_timed(conn, detail_sql))
    return pre_rows, detail_rows, pre_times, detail_times


def _stats(times: list) -> dict:
    return {
        'times': times,
        'mean': statistics.mean(times),
        'min': min(times),
        'max': max(times),
        'stddev': statistics.stdev(times) if len(times) > 1 else 0.0,
    }


def _canonical(rows) -> list:
    """完整结果行排序后逐行比较(含分组键,NULL 与 0/空串区分)"""
    return sorted(
        tuple('<NULL>' if value is None else str(value) for value in row)
        for row in rows)


def _settings(conn) -> dict:
    keys = ('shared_buffers', 'work_mem',
            'max_parallel_workers_per_gather', 'jit')
    return {key: conn.execute(text(f'SHOW {key}')).scalar() for key in keys}


def _cross_invoice_stats(conn) -> dict:
    row = conn.execute(text("""
        SELECT MAX(CASE WHEN check_key = 'cross_date_invoices'
                        THEN row_count END) AS cross_date,
               MAX(CASE WHEN check_key = 'cross_country_invoices'
                        THEN row_count END) AS cross_country
        FROM meta.etl_quality_stats
    """)).mappings().first()
    return dict(row) if row else {}


def _fmt(value: float) -> str:
    """亚毫秒保留 3 位小数,其余保留 1 位"""
    return f'{value:.3f}' if value < 1 else f'{value:,.1f}'


def write_report(context: dict, results: list, path) -> None:
    vers = context['vers']
    rows_count = context['rows_count']
    settings = context['settings']
    cross = context['cross']
    same_all = all(item['same'] for item in results)
    lines = [
        '# 性能对比报告(DWS/ADS 预聚合 vs 明细直查)', '',
        '> 本报告为**数据库查询级微基准**,衡量同一聚合在预聚合路径与明细'
        '扫描路径下的耗时差异;不等同于接口端到端响应时间(不含 pandas 取数、'
        'FastAPI 序列化与网络开销)。', '',
        f'> 由 `etl/benchmark.py` 自动生成于 '
        f'{time.strftime("%Y-%m-%d %H:%M:%S")}。', '',
        f'- 数据库:{vers}',
        f'- DWD 明细行数:{rows_count:,}',
        '- 测试条件:单连接、未施加并发负载(仅排除 ETL 互斥)、热缓存',
        '- 关键参数:' + ', '.join(f'`{k}={v}`' for k, v in settings.items()),
        f'- 测量方法:每路径预热 1 次(同时做一致性校验);随后交替测量 '
        f'{ROUNDS} 轮(每轮依次执行预聚合与明细直查);'
        '加速比按未舍入平均耗时计算', '',
        '## 用例说明', '',
        '| 用例 | 业务场景 | 对应接口/调用 | 明细查询说明 |',
        '|---|---|---|---|',
    ]
    for case in CASES:
        lines.append(
            f"| {case['name']} | {case['scene']} | {case['caller']} | "
            f"{case['detail_note']} |")

    lines += [
        '', '## 实验结果', '',
        '| 用例 | 预聚合平均(ms) | 明细直查平均(ms) | 加速比 | '
        '结果一致性 |',
        '|---|---|---|---|---|',
    ]
    for item in results:
        lines.append(
            f"| {item['name']} | {_fmt(item['pre']['mean'])} | "
            f"{_fmt(item['detail']['mean'])} | {item['speedup']:.1f}x | "
            f"{'一致' if item['same'] else '不一致'} |")

    lines += [
        '', f'## 原始样本({ROUNDS} 次,ms)', '',
        '| 用例 | 路径 | ' + ' | '.join(
            f'第 {i} 次' for i in range(1, ROUNDS + 1)) + ' |',
        '|---|---|' + '---|' * ROUNDS,
    ]
    for item in results:
        lines.append(
            f"| {item['name']} | 预聚合 | "
            + ' | '.join(_fmt(t) for t in item['pre']['times']) + ' |')
        lines.append(
            f"| {item['name']} | 明细直查 | "
            + ' | '.join(_fmt(t) for t in item['detail']['times']) + ' |')

    def _cross_text(value):
        return '元数据缺失' if value is None else f'{value} 张'

    cross_date = _cross_text(cross.get('cross_date'))
    cross_country = _cross_text(cross.get('cross_country'))
    lines += [
        '', '## 限制与说明', '',
        '1. 结果为热缓存下的查询耗时,首次冷启动或并发场景可能更慢;',
        f'2. 明细直查未施加生产回退路径的 `LIMIT {PROD_OLAP_LIMIT}`,'
        '属全量聚合基准;KPI 用例仅覆盖销售指标部分,'
        '完整接口还包含客户 KPI 视图;',
        f'3. `orders` 的两种实现等价性依赖“无跨日期/跨国发票”:'
        f'当前质量元数据为 跨日期 {cross_date}、跨国 {cross_country};',
        '4. 一致性校验对完整结果行排序后逐行比较,结果不一致时脚本以非零码退出。',
        '', '## 结论', '',
    ]
    if same_all:
        detail_means = [item['detail']['mean'] for item in results]
        speedup_all = all(item['speedup'] > 1 for item in results)
        benefit = ('显著降低数据库查询耗时' if speedup_all
                   else '部分场景未降低查询耗时')
        lines.append(
            f'1. 全部对比组结果一致;预聚合路径将重复聚合前置到 ETL 阶段'
            f'(物化视图),ADS 视图只在小结果集上聚合,在 {rows_count:,} 行'
            f'数据集上{benefit};')
        lines.append(
            f'2. 明细直查需扫描 {rows_count:,} 行并完成连接、分组、排序与'
            f'去重聚合,实测耗时 {min(detail_means):,.0f}–'
            f'{max(detail_means):,.0f} 毫秒;')
        if speedup_all:
            lines.append('3. 本结论限于数据库查询层,接口级收益另见系统演示。')
        else:
            lines.append('3. 部分用例中预聚合未体现优势,请结合执行计划复核。')
    else:
        lines.append(
            '1. 存在结果不一致的对比组,当前数据不可直接作为性能结论引用;')
        lines.append('2. 请先排查预聚合与明细口径的差异。')

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + '.tmp')
    try:
        tmp_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _run() -> None:
    engine = get_engine()
    results = []
    vers, rows_count = '', 0
    settings, cross = {}, {}
    try:
        with engine.connect() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            logger.info('等待 ETL 互斥锁...')
            conn.execute(text('SELECT pg_advisory_xact_lock(:key)'),
                         {'key': ADVISORY_LOCK_KEY}).scalar()

            vers = conn.execute(text('SELECT version()')).scalar()
            rows_count = conn.execute(
                text('SELECT count(*) FROM dwd.fact_sales')).scalar()
            valid_rows = conn.execute(text(
                f'SELECT count(*) FROM dwd.fact_sales f WHERE {VALID_SALES}'
            )).scalar()
            if not rows_count or not valid_rows:
                raise RuntimeError('DWD 明细为空或没有有效销售行,请先运行 ETL')
            settings = _settings(conn)
            cross = _cross_invoice_stats(conn)
            logger.info('数据库:%s', vers.split(',')[0])
            logger.info('DWD 明细行数:%s', f'{rows_count:,}')
            if cross.get('cross_date') or cross.get('cross_country'):
                logger.warning('存在跨日期/跨国发票,orders 口径可能不一致: %s',
                               cross)

            for case in CASES:
                logger.info('测量:%s', case['name'])
                pre_rows, detail_rows, pre_times, detail_times = _measure_pair(
                    conn, case['pre_agg'], case['detail'])
                same = _canonical(pre_rows) == _canonical(detail_rows)
                pre, detail = _stats(pre_times), _stats(detail_times)
                speedup = detail['mean'] / pre['mean'] if pre['mean'] else 0
                results.append({
                    'name': case['name'], 'pre': pre, 'detail': detail,
                    'speedup': speedup, 'same': same,
                })
                logger.info(
                    '  预聚合 %.3fms / 明细 %.1fms / 加速 %.1fx / %s',
                    pre['mean'], detail['mean'], speedup,
                    '一致' if same else '不一致')
    finally:
        engine.dispose()

    same_all = all(item['same'] for item in results)
    context = {'vers': vers, 'rows_count': rows_count,
               'settings': settings, 'cross': cross}
    write_report(context, results, PERF_REPORT_PATH)
    logger.info('性能对比报告 → %s', PERF_REPORT_PATH)
    if not same_all:
        logger.error('存在结果不一致的对比组,请检查口径')
        sys.exit(1)


def main() -> None:
    _configure_logging()
    started = time.time()
    try:
        _run()
    except SystemExit:
        raise
    except Exception:
        logger.exception('性能对比失败')
        sys.exit(1)
    finally:
        logger.info('总耗时 %.1f 秒', time.time() - started)


if __name__ == '__main__':
    main()
