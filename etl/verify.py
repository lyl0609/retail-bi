# -*- coding: utf-8 -*-
"""端到端验证:数据层 + 报告一致性 + 残留扫描 + 接口冒烟 + 前端构建

运行:
  python etl/verify.py                 # 只读校验 + 接口冒烟 + 前端构建
  python etl/verify.py --skip-frontend # 跳过前端构建
  python etl/verify.py --rerun-etl     # 额外执行两次完整 ETL 验证幂等(数分钟)

接口冒烟使用专用端口 18001 并自行启动后端,确保验证的是当前代码;
除 --rerun-etl 会重建数仓、前端构建会写 dist 外,其余检查只读。
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from sqlalchemy import text

from config import BASE_DIR, PERF_REPORT_PATH, QUALITY_REPORT_PATH
from load import REQUIRED_VIEWS, get_engine

PYTHON = sys.executable
API_PORT = 18001
BASE_URL = f'http://127.0.0.1:{API_PORT}'
REQUEST_TIMEOUT = 15
SERVER_START_TIMEOUT = 30

# 旧数据集残留检测关键字(拆分/转义书写,避免校验脚本自身被关键字搜索命中)
_LEGACY_KEYWORDS = ('o' + 'list', '\u96f7\u4e9a\u5c14')

# 期望行数(spec A2 黄金值)
EXPECTED_ROW_COUNTS = {
    'ods.retail_raw': 541909,
    'dwd.fact_sales': 536641,
    'dwd.fact_invoice': 25900,
    'dwd.dim_date': 374,
    'dwd.dim_product': 4070,
    'dwd.dim_customer': 4372,
    'dwd.dim_country': 38,
}

DWS_VIEWS = (
    'dws.mv_sales_day',
    'dws.mv_sales_month_country',
    'dws.mv_sales_month_product',
)
ADS_VIEWS = tuple(v for v in REQUIRED_VIEWS if v.startswith('ads.'))
# spec 要求 ≥9 项;当前 21 项,下限覆盖全部核心清洗环节
MIN_QUALITY_ITEMS = 19

# 接口冒烟:路径 → (类型, 期望行数/字段集合)
API_ENDPOINTS = {
    '/api/kpi/overview': ('dict', {
        'revenue', 'orders', 'qty', 'avg_order_value', 'avg_unit_price',
        'customers', 'repeat_customers', 'repeat_rate'}),
    '/api/sales/trend?granularity=year': ('list', 2),
    '/api/sales/trend?granularity=quarter': ('list', 5),
    '/api/sales/trend?granularity=month': ('list', 13),
    '/api/sales/trend-growth': ('list', 13),
    '/api/sales/by-country': ('list', 38),
    '/api/sales/by-region': ('list', 6),
    '/api/sales/top-products?top=5': ('list', 5),
    '/api/sales/by-hour': ('list', 15),
    '/api/analysis/abc': ('list', 3),
    '/api/analysis/rfm': ('list', 8),
    '/api/meta/quality': ('dict', {'total_rows', 'cancelled_rows', 'return_rows'}),
    '/api/orders/returns-monthly': ('list', 13),
    '/api/olap/query?dimensions=time.year&metrics=revenue': ('list', 2),
    '/api/ai/insight': ('dict', {'text', 'kpi', 'countries'}),
}

EXPORT_ENDPOINTS = (
    '/api/export/olap?dimensions=time.year&metrics=revenue',
    '/api/export/products?top=5',
    '/api/export/rfm',
    '/api/export/returns',
    '/api/export/quality',
)


class Results:
    """收集 PASS/FAIL 结果并输出"""

    def __init__(self):
        self.items = []

    def add(self, name: str, ok: bool, detail: str = '') -> None:
        self.items.append((name, bool(ok), detail))
        print(f"{'PASS' if ok else 'FAIL'} - {name}"
              + (f' ({detail})' if detail else ''))

    @property
    def ok(self) -> bool:
        return all(ok for _, ok, _ in self.items)


def _section(title: str) -> None:
    print(f'\n=== {title} ===')


def _safe(res: Results, name: str, func) -> None:
    """任一检查抛异常时记录 FAIL,不中止整个验证"""
    try:
        func(res)
    except Exception as exc:  # noqa: BLE001 - 验证脚本需兜底并保留汇总
        res.add(name, False, repr(exc))


def _with_conn(handler):
    """带锁/语句超时的只读连接,避免并发 ETL 时无限阻塞"""
    engine = get_engine()
    try:
        with engine.connect() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '15s'"))
            conn.execute(text("SET LOCAL statement_timeout = '60s'"))
            return handler(conn)
    finally:
        engine.dispose()


def check_database(res: Results) -> None:
    """数据层:各层行数、视图非空、唯一索引、算子层级、指标对账"""
    _section('数据层')

    def handler(conn):
        for table, expected in EXPECTED_ROW_COUNTS.items():
            actual = conn.execute(
                text(f'SELECT count(*) FROM {table}')).scalar()
            res.add(f'{table} 行数', actual == expected,
                    f'{actual:,} / 期望 {expected:,}')

        for view in DWS_VIEWS + ADS_VIEWS:
            rows = conn.execute(text(f'SELECT count(*) FROM {view}')).scalar()
            res.add(f'{view} 非空', rows > 0, f'{rows:,} 行')

        for view in DWS_VIEWS:
            table_name = view.split('.')[1]
            indexes = conn.execute(text("""
                SELECT count(*) FROM pg_indexes
                WHERE schemaname = 'dws' AND tablename = :table
                  AND indexdef LIKE '%UNIQUE%'
            """), {'table': table_name}).scalar()
            res.add(f'{view} 唯一索引', indexes >= 1, f'{indexes} 个')

        def gids(view):
            return {row[0] for row in conn.execute(
                text(f'SELECT DISTINCT gid FROM {view}'))}

        rollup = gids('ads.v_sales_time_rollup')
        res.add('ROLLUP 含年/季/月层级', {0, 1, 3} <= rollup,
                str(sorted(rollup)))
        cube = gids('ads.v_sales_country_cube')
        res.add('CUBE 含国家/大洲层级', {0, 1} <= cube, str(sorted(cube)))
        grouping = gids('ads.v_sales_grouping_sets')
        res.add('GROUPING SETS 含三种粒度', {0, 1, 6} <= grouping,
                str(sorted(grouping)))

        kpi = conn.execute(text("""
            SELECT revenue, orders FROM ads.v_kpi_summary
        """)).mappings().first()
        invoice = conn.execute(text("""
            SELECT ROUND(SUM(revenue), 2) AS revenue, COUNT(*) AS orders
            FROM dwd.fact_invoice
            WHERE NOT is_cancelled AND has_valid_sales
        """)).mappings().first()
        res.add('KPI 销售额对账',
                abs(float(kpi['revenue']) - float(invoice['revenue'])) < 0.01,
                f"{float(kpi['revenue']):,.2f}")
        res.add('KPI 订单量对账',
                int(kpi['orders']) == int(invoice['orders']),
                f"{int(kpi['orders']):,}")

        meta_rows = conn.execute(
            text('SELECT count(*) FROM meta.etl_quality_stats')).scalar()
        res.add('质量元数据项数', meta_rows >= MIN_QUALITY_ITEMS,
                f'{meta_rows} 项')

    _with_conn(handler)


def check_report(res: Results) -> None:
    """数据质量报告与 meta 逐项双向一致;解析失败即 FAIL"""
    _section('报告一致性')
    res.add('数据质量报告存在', QUALITY_REPORT_PATH.exists())
    if not QUALITY_REPORT_PATH.exists():
        return
    content = QUALITY_REPORT_PATH.read_text(encoding='utf-8', errors='replace')
    lines = content.splitlines()

    header = None
    name_idx = count_idx = None
    data_rows = []
    for line in lines:
        if not line.strip().startswith('|'):
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if all(set(cell) <= set('-: ') for cell in cells):
            continue
        if header is None and '行数' in cells:
            header = cells
            name_idx = cells.index('检查项') if '检查项' in cells else 0
            count_idx = cells.index('行数')
            continue
        if header is not None and len(cells) > count_idx:
            data_rows.append(cells)

    res.add('质量报告表头可解析', header is not None)
    if header is None:
        return

    meta = _with_conn(lambda conn: dict(conn.execute(text(
        'SELECT check_name, row_count FROM meta.etl_quality_stats'
    )).fetchall()))
    res.add('质量报告项数与 meta 一致', len(data_rows) == len(meta),
            f'{len(data_rows)} / {len(meta)}')

    mismatches, unparsable, report_names = [], [], set()
    for cells in data_rows:
        name = cells[name_idx]
        report_names.add(name)
        try:
            count = int(cells[count_idx].replace(',', ''))
        except ValueError:
            unparsable.append(name)
            continue
        if meta.get(name) != count:
            mismatches.append(name)
    res.add('报告数字可解析', not unparsable, ','.join(unparsable))
    res.add('报告与 meta 名称集合一致', report_names == set(meta),
            '' if report_names == set(meta) else '存在单边项')
    res.add('报告与 meta 逐项一致', not mismatches, ','.join(mismatches))


def check_residue(res: Results) -> None:
    """旧口径残留扫描 + 性能报告完整性(A8/A10)"""
    _section('文档与报告')
    roots = [BASE_DIR / 'README.md']
    roots += sorted((BASE_DIR / 'docs').glob('*.md'))
    roots += [BASE_DIR / 'frontend' / 'src', BASE_DIR / 'etl', BASE_DIR / 'backend']
    hits = []
    for root in roots:
        files = [root] if root.is_file() else [
            path for path in root.rglob('*')
            if path.is_file() and path.suffix in ('.md', '.py', '.vue', '.js', '.sql')]
        for path in files:
            # 扫描脚本自身含有检测关键字,跳过以避免自匹配
            if path.resolve() == Path(__file__).resolve():
                continue
            content = path.read_text(encoding='utf-8', errors='ignore').lower()
            if any(keyword in content for keyword in _LEGACY_KEYWORDS):
                hits.append(str(path.relative_to(BASE_DIR)))
    res.add('无旧数据集残留', not hits, ', '.join(hits))

    res.add('性能对比报告存在', PERF_REPORT_PATH.exists())
    if PERF_REPORT_PATH.exists():
        perf = PERF_REPORT_PATH.read_text(encoding='utf-8', errors='replace')
        res.add('性能报告含原始样本与加速比',
                '原始样本' in perf and '加速比' in perf)


def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def _wait_server(proc, timeout: float = SERVER_START_TIMEOUT) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(BASE_URL + '/api/health', timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def check_api(res: Results) -> None:
    """接口冒烟:专用端口自启后端,覆盖主要 GET/导出/AI 与旧接口 404"""
    _section('接口冒烟')
    if _port_busy(API_PORT):
        res.add('验证端口可用', False, f'{API_PORT} 已被占用,请先停止该进程')
        return

    log_file = tempfile.NamedTemporaryFile(
        mode='w+', suffix='.log', delete=False,
        encoding='utf-8', errors='replace')
    proc = subprocess.Popen(
        [PYTHON, '-m', 'uvicorn', 'main:app', '--port', str(API_PORT)],
        cwd=BASE_DIR / 'backend', stdout=log_file, stderr=subprocess.STDOUT)
    try:
        ready = _wait_server(proc)
        if not ready:
            log_file.flush()
            tail = Path(log_file.name).read_text(
                encoding='utf-8', errors='replace')[-300:]
            res.add('后端启动', False, tail or '未在超时内就绪')
            return
        res.add('后端启动', True, f'端口 {API_PORT}')

        def get(path):
            with urllib.request.urlopen(BASE_URL + path,
                                        timeout=REQUEST_TIMEOUT) as r:
                return r.status, json.loads(r.read())

        for path, (kind, expected) in API_ENDPOINTS.items():
            try:
                status, data = get(path)
                ok = status == 200
                if kind == 'dict':
                    ok = ok and isinstance(data, dict) and expected <= set(data)
                else:
                    ok = ok and isinstance(data, list) and len(data) == expected
                res.add(f'GET {path}', ok,
                        f'status={status}, items='
                        f'{len(data) if isinstance(data, list) else "obj"}')
            except Exception as exc:  # noqa: BLE001
                res.add(f'GET {path}', False, repr(exc))

        # 字段契约抽样(前端依赖字段)
        try:
            _, kpi = get('/api/kpi/overview')
            res.add('KPI 字段完整',
                    {'revenue', 'orders', 'repeat_rate'} <= set(kpi))
            _, country = get('/api/sales/by-country')
            res.add('国家分布字段完整',
                    {'country', 'country_cn', 'revenue', 'orders'} <= set(country[0]))
            _, returns = get('/api/orders/returns-monthly')
            res.add('退货字段完整',
                    {'year', 'month', 'return_amount'} <= set(returns[0]))
        except Exception as exc:  # noqa: BLE001
            res.add('字段契约抽样', False, repr(exc))

        for path in EXPORT_ENDPOINTS:
            try:
                with urllib.request.urlopen(BASE_URL + path,
                                            timeout=REQUEST_TIMEOUT) as r:
                    ctype = r.headers.get('Content-Type', '')
                    res.add(f'GET {path}', r.status == 200 and 'text/csv' in ctype,
                            ctype)
            except Exception as exc:  # noqa: BLE001
                res.add(f'GET {path}', False, repr(exc))

        try:
            request = urllib.request.Request(
                BASE_URL + '/api/ai/query',
                data=json.dumps({'question': '各国家的销售额如何?'}).encode(),
                headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(request,
                                        timeout=REQUEST_TIMEOUT) as r:
                payload = json.loads(r.read())
            res.add('POST /api/ai/query', r.status == 200
                    and len(payload.get('data', [])) == 38,
                    f"{len(payload.get('data', []))} 行")
        except Exception as exc:  # noqa: BLE001
            res.add('POST /api/ai/query', False, repr(exc))

        try:
            urllib.request.urlopen(BASE_URL + '/api/customers/repeat',
                                   timeout=REQUEST_TIMEOUT)
            res.add('旧接口 /api/customers/repeat 已删除', False)
        except urllib.error.HTTPError as exc:
            res.add('旧接口 /api/customers/repeat 已删除', exc.code == 404,
                    f'status={exc.code}')
        except Exception as exc:  # noqa: BLE001
            res.add('旧接口 /api/customers/repeat 已删除', False, repr(exc))
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        log_file.close()
        try:
            Path(log_file.name).unlink(missing_ok=True)
        except OSError:
            # Windows 下子进程句柄释放可能滞后,临时文件残留不影响验证结果
            pass


def check_frontend(res: Results) -> None:
    """前端生产构建(超时终止整棵进程树)"""
    _section('前端构建')
    npm = shutil.which('npm.cmd') or shutil.which('npm')
    if not npm:
        res.add('前端构建', False, '未找到 npm')
        return
    comspec = os.environ.get('COMSPEC', 'cmd.exe')
    proc = subprocess.Popen(
        [comspec, '/c', npm, 'run', 'build'],
        cwd=BASE_DIR / 'frontend',
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace')
    try:
        output, _ = proc.communicate(timeout=300)
        res.add('前端构建', proc.returncode == 0,
                'built' if proc.returncode == 0 else (output or '')[-200:])
    except subprocess.TimeoutExpired:
        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                       capture_output=True)
        proc.communicate()
        res.add('前端构建', False, '构建超时')


def _snapshot() -> dict:
    """幂等快照:各表行数 + meta 项数 + 关键聚合值"""
    def handler(conn):
        snapshot = {
            table: conn.execute(
                text(f'SELECT count(*) FROM {table}')).scalar()
            for table in EXPECTED_ROW_COUNTS
        }
        snapshot['meta'] = conn.execute(
            text('SELECT count(*) FROM meta.etl_quality_stats')).scalar()
        snapshot['mv_sales_day'] = tuple(conn.execute(text(
            'SELECT COUNT(*), COALESCE(ROUND(SUM(revenue), 2), 0) '
            'FROM dws.mv_sales_day')).fetchone())
        snapshot['kpi'] = tuple(conn.execute(text(
            'SELECT revenue, orders FROM ads.v_kpi_summary')).fetchone())
        return snapshot
    return _with_conn(handler)


def check_idempotency(res: Results) -> None:
    """连续执行两次完整 ETL,比较表行数与关键聚合(A1/A3/N1)"""
    _section('ETL 幂等性(--rerun-etl)')
    snapshots = []
    for attempt in (1, 2):
        try:
            result = subprocess.run(
                [PYTHON, 'main.py'], cwd=BASE_DIR / 'etl',
                capture_output=True, text=True, encoding='utf-8',
                errors='replace', timeout=1800)
        except subprocess.TimeoutExpired:
            res.add(f'第 {attempt} 次 ETL 执行', False, '超时(1800s)')
            return
        output = (result.stdout or '') + (result.stderr or '')
        ok = result.returncode == 0 and '[COPY]' in output \
            and 'ETL 总耗时' in output
        res.add(f'第 {attempt} 次 ETL 执行', ok,
                '' if ok else output[-300:])
        if not ok:
            return
        snapshots.append(_snapshot())
    res.add('两次 ETL 数据与聚合一致', snapshots[0] == snapshots[1])
    if snapshots[0] != snapshots[1]:
        diff = {key for key in snapshots[0]
                if snapshots[0].get(key) != snapshots[1].get(key)}
        res.add('幂等差异项', False, ','.join(sorted(diff)))


def main() -> None:
    parser = argparse.ArgumentParser(description='端到端验证')
    parser.add_argument('--skip-frontend', action='store_true',
                        help='跳过前端构建')
    parser.add_argument('--rerun-etl', action='store_true',
                        help='额外执行两次 ETL 验证幂等(数分钟)')
    args = parser.parse_args()

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    res = Results()
    _safe(res, '数据层检查', check_database)
    _safe(res, '报告一致性检查', check_report)
    _safe(res, '文档与报告检查', check_residue)
    _safe(res, '接口冒烟检查', check_api)
    if not args.skip_frontend:
        _safe(res, '前端构建检查', check_frontend)
    if args.rerun_etl:
        _safe(res, '幂等性检查', check_idempotency)

    passed = sum(1 for _, ok, _ in res.items if ok)
    failed = len(res.items) - passed
    print(f'\n=== 汇总:{passed} PASS / {failed} FAIL ===')
    sys.exit(0 if res.ok else 1)


if __name__ == '__main__':
    main()
