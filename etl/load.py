# -*- coding: utf-8 -*-
"""装载层:DDL、COPY 批量写入、质量元数据、校验与视图构建

整个装载流程在一个数据库事务内完成:DDL → COPY → meta → ANALYZE → DWS/ADS。
任一步失败全量回滚,保留上一次成功装载的数据;并发执行由事务级 advisory lock 互斥。
提交后回读各表行数与构建结果比对,校验失败会在日志中明确标出。
"""
import io
import logging
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from config import DB_CONFIG

logger = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).parent / 'schema.sql'
VIEW_FILES = ('dws_views.sql', 'ads_views.sql')

# Task 5 产物清单:构建后逐一校验对象存在,防止脚本被裁剪后 ETL 仍"成功"
REQUIRED_VIEWS = (
    'dws.mv_sales_day', 'dws.mv_sales_month_country', 'dws.mv_sales_month_product',
    'ads.v_kpi_summary', 'ads.v_customer_kpi', 'ads.v_abc_analysis',
    'ads.v_rfm_segments', 'ads.v_rfm_summary', 'ads.v_sales_hour',
    'ads.v_returns_monthly', 'ads.v_quality_stats',
    'ads.v_sales_time_rollup', 'ads.v_sales_country_cube',
    'ads.v_sales_grouping_sets',
)

# 装载顺序:ODS → 维度 → 事实(满足外键依赖)
LOAD_ORDER = (
    'ods.retail_raw',
    'dwd.dim_date', 'dwd.dim_product', 'dwd.dim_customer', 'dwd.dim_country',
    'dwd.fact_sales', 'dwd.fact_invoice',
)

# 仅分析查询使用的维表/事实表需要统计信息;ODS 只落地、不参与分析
ANALYZE_TABLES = (
    'dwd.dim_date', 'dwd.dim_product', 'dwd.dim_customer', 'dwd.dim_country',
    'dwd.fact_sales', 'dwd.fact_invoice',
)

# 并发 ETL 互斥锁:事务提交/回滚时自动释放
ADVISORY_LOCK_KEY = 20261205
# 等锁/表锁超时:并发 ETL 或后端长查询占用时快速失败,避免无限等待
LOCK_TIMEOUT = '30s'

_QUALITY_INSERT = text("""
    INSERT INTO meta.etl_quality_stats
        (check_key, check_name, layer, row_count, pct, note)
    VALUES (:check_key, :check_name, :layer, :row_count, :pct, :note)
""")


def _db_params() -> dict:
    """校验数据库配置,缺失或非法时抛出带变量名的明确错误"""
    missing = [key for key in ('host', 'port', 'user', 'database')
               if not str(DB_CONFIG[key]).strip()]
    if missing:
        raise ValueError(f'数据库配置缺失:{missing},请检查 .env')
    try:
        port = int(DB_CONFIG['port'])
    except ValueError as exc:
        raise ValueError(
            f'DB_PORT 必须是整数,当前值:{DB_CONFIG["port"]!r}') from exc
    return {
        'username': DB_CONFIG['user'],
        'password': DB_CONFIG['password'],
        'host': DB_CONFIG['host'],
        'port': port,
        'database': DB_CONFIG['database'],
    }


def get_engine():
    """用 URL.create 构造连接串,避免密码含 @ 等字符时被静默错解析"""
    return create_engine(
        URL.create('postgresql+psycopg2', **_db_params()))


def _copy_load(conn, table_name: str, df) -> None:
    """COPY ... FROM STDIN 高速装载;列清单取自 DataFrame 并逐列带引号"""
    started = time.perf_counter()
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep='\\N')
    buf.seek(0)
    columns = ', '.join(f'"{c}"' for c in df.columns)
    sql = f"COPY {table_name} ({columns}) FROM STDIN WITH (FORMAT csv, NULL '\\N')"
    try:
        with conn.connection.cursor() as cur:
            cur.copy_expert(sql, buf)
    except Exception as exc:
        raise RuntimeError(f'表 {table_name} 装载失败') from exc
    logger.info('[COPY] %-24s %10s 行 %6.2fs',
                table_name, f'{len(df):,}', time.perf_counter() - started)


def _load_quality_stats(conn, stats: list) -> None:
    conn.execute(_QUALITY_INSERT, stats)
    logger.info('[meta] etl_quality_stats    %10s 项', len(stats))


def _run_schema(conn) -> None:
    started = time.perf_counter()
    # utf-8-sig 兼容带 BOM 的 SQL 文件,避免 BOM 被当作 SQL 语法错误
    conn.execute(text(SCHEMA_FILE.read_text(encoding='utf-8-sig')))
    logger.info('[DDL] ODS/DWD/meta 重建完成 %6.2fs', time.perf_counter() - started)


def _analyze(conn) -> None:
    started = time.perf_counter()
    for table_name in ANALYZE_TABLES:
        conn.execute(text(f'ANALYZE {table_name}'))
    logger.info('[ANALYZE] %s 张表统计信息已更新 %6.2fs',
                len(ANALYZE_TABLES), time.perf_counter() - started)


def _create_views(conn) -> None:
    """构建 DWS/ADS;Task 5 后两个视图脚本均为必需,缺失即失败回滚"""
    for file_name in VIEW_FILES:
        path = Path(__file__).parent / file_name
        if not path.exists():
            raise FileNotFoundError(
                f'视图脚本缺失:{file_name}(DWS/ADS 层构建必需)')
        started = time.perf_counter()
        try:
            # 同一事务内建视图,与表结构和数据保持一致
            conn.execute(text(path.read_text(encoding='utf-8-sig')))
        except Exception as exc:
            raise RuntimeError(f'视图脚本 {file_name} 执行失败') from exc
        logger.info('[views] %-16s 执行完成 %6.2fs',
                    file_name, time.perf_counter() - started)

    missing = [view_name for view_name in REQUIRED_VIEWS
               if conn.execute(text('SELECT to_regclass(:name)'),
                               {'name': view_name}).scalar() is None]
    if missing:
        raise RuntimeError(f'视图对象未创建:{missing}')
    logger.info('[verify] 视图对象 %s 个 PASS', len(REQUIRED_VIEWS))


def _verify_counts(conn, expected: dict) -> None:
    """回读行数并与构建结果比对(事务内执行,失败随事务回滚)"""
    failures = []
    for table_name in LOAD_ORDER:
        actual = conn.execute(
            text(f'SELECT count(*) FROM {table_name}')).scalar()
        ok = actual == expected[table_name]
        logger.info('[verify] %-24s %10s 行 %s',
                    table_name, f'{actual:,}', 'PASS' if ok else 'FAIL')
        if not ok:
            failures.append(
                f'{table_name}: 期望 {expected[table_name]:,},实际 {actual:,}')
    if failures:
        raise RuntimeError('装载行数校验失败:' + '; '.join(failures))


def load_all(tables: dict, stats: list) -> None:
    """单事务装载:失败全量回滚,校验失败同样回滚"""
    started = time.perf_counter()
    expected = {table_name: len(tables[table_name]) for table_name in LOAD_ORDER}
    engine = get_engine()
    try:
        with engine.connect() as conn:
            with conn.begin():
                # 先设锁等待超时,再取并发互斥锁;避免第二个 ETL 无限等待
                conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
                logger.info('[lock] 等待并发 ETL 互斥锁...')
                conn.execute(
                    text('SELECT pg_advisory_xact_lock(:key)'),
                    {'key': ADVISORY_LOCK_KEY}).scalar()

                _run_schema(conn)
                for table_name in LOAD_ORDER:
                    _copy_load(conn, table_name, tables[table_name])
                _load_quality_stats(conn, stats)
                _analyze(conn)
                _create_views(conn)
                # 校验放在事务内:失败可整体回滚,且处于互斥锁保护范围内
                _verify_counts(conn, expected)

            logger.info('[OK] 装载事务已提交,装载阶段耗时 %.1fs',
                        time.perf_counter() - started)
    finally:
        engine.dispose()
