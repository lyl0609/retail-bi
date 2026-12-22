# -*- coding: utf-8 -*-
"""BI 分析 API 入口(Online Retail 分层数仓版)
启动:uvicorn main:app --reload --port 8000"""
import io
import logging
from datetime import datetime

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pandas.errors import DatabaseError as PandasDatabaseError
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import queries
from db import engine
from services import assistant

logger = logging.getLogger(__name__)

app = FastAPI(title='零售销售 BI 分析系统', version='2.0')

# 开发期放开跨域,前端 Vite 调试用
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'], allow_methods=['*'], allow_headers=['*'],
)


class Question(BaseModel):
    question: str


@app.exception_handler(PandasDatabaseError)
async def _query_error_handler(request, exc):
    """查询执行阶段失败(视图缺失/列不存在等)返回 503,并记录排障上下文。

    pandas 会把 SQLAlchemyError 包装成 pandas.errors.DatabaseError,需单独注册。"""
    logger.error('数据库查询失败 [%s]: %s', request.url.path, exc)
    return JSONResponse(
        status_code=503, content={'detail': '数据库查询失败或分析视图未就绪'})


@app.exception_handler(SQLAlchemyError)
async def _db_error_handler(request, exc):
    """数据库连接阶段失败返回 503,避免裸 500"""
    logger.error('数据库连接失败 [%s]: %s', request.url.path, exc)
    return JSONResponse(
        status_code=503, content={'detail': '数据库不可用或分析视图未就绪'})


def _merge_consecutive(ws, col_idx: int, start_row: int = 2) -> None:
    """对某一列从上到下连续相同的单元格执行合并(层级维度,如年份/季度)"""
    max_row = ws.max_row
    i = start_row
    while i <= max_row:
        value = ws.cell(row=i, column=col_idx).value
        j = i
        while j + 1 <= max_row and ws.cell(row=j + 1, column=col_idx).value == value:
            j += 1
        if j > i:
            ws.merge_cells(start_row=i, start_column=col_idx,
                           end_row=j, end_column=col_idx)
        i = j + 1


def _xlsx_response(records: list, merge_labels: list | None = None):
    """记录列表 → Excel 文件下载流(取数中心导出全量数据)

    merge_labels:需合并单元格的层级维度列名(前 N-1 个维度,最后一层维度不合并,
    指标列不合并)。如选 年份+季度+月份 → 年份、季度两列合并,月份不合并。"""
    df = pd.DataFrame(records)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='取数结果')
        ws = writer.sheets['取数结果']
        for label in (merge_labels or []):
            if label not in df.columns:
                continue
            _merge_consecutive(ws, df.columns.get_loc(label) + 1)  # openpyxl 列号从 1 起
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':
                 f'attachment; filename=export_{pd.Timestamp.now():%Y%m%d_%H%M%S}.xlsx'})


def _csv_response(records: list):
    """记录列表 → CSV 文件下载流(带 BOM,Excel 打开中文不乱码)

    文件名由前端保存时指定,响应头使用英文时间戳名(HTTP 头不支持中文)。"""
    df = pd.DataFrame(records)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    data = ('﻿' + buf.getvalue()).encode('utf-8')
    return StreamingResponse(
        io.BytesIO(data), media_type='text/csv',
        headers={'Content-Disposition':
                 f'attachment; filename=export_{pd.Timestamp.now():%Y%m%d_%H%M%S}.csv'})


def _validate_date(value: str | None, name: str) -> str | None:
    """校验 YYYY-MM-DD 是真实日期,非法时返回 400"""
    if value is None:
        return None
    try:
        datetime.strptime(value, '%Y-%m-%d')
    except ValueError:
        raise HTTPException(400, f'{name} 不是合法日期(YYYY-MM-DD)')
    return value


def _parse_olap_params(dimensions, metrics, filters, start, end):
    dims = [d.strip() for d in dimensions.split(',') if d.strip()]
    mets = [m.strip() for m in metrics.split(',') if m.strip()]
    fils = [f.strip() for f in filters.split(',') if f.strip()]
    if not dims or not mets:
        raise HTTPException(400, 'dimensions 与 metrics 不能为空')
    return dims, mets, fils, _validate_date(start, 'start'), _validate_date(end, 'end')


@app.get('/api/health')
def health():
    """存活 + 数据库可用性探测"""
    try:
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
    except SQLAlchemyError:
        logger.error('健康检查失败:数据库不可用')
        raise HTTPException(503, '数据库不可用')
    return {'status': 'ok'}


@app.get('/api/kpi/overview')
def kpi_overview():
    return queries.kpi_overview()


@app.get('/api/sales/trend')
def sales_trend(granularity: str = Query('month', pattern='^(year|quarter|month)$')):
    return queries.sales_trend(granularity)


@app.get('/api/sales/trend-growth')
def trend_growth():
    """月度趋势 + 环比/同比"""
    return queries.trend_with_growth()


@app.get('/api/sales/by-country')
def sales_by_country():
    return queries.sales_by_country()


@app.get('/api/sales/by-region')
def sales_by_region():
    return queries.sales_by_region()


@app.get('/api/sales/top-products')
def top_products(top: int = Query(10, ge=1, le=50)):
    return queries.top_products(top)


@app.get('/api/sales/by-hour')
def sales_by_hour():
    return queries.sales_by_hour()


@app.get('/api/analysis/abc')
def abc_analysis():
    """ABC 商品分类"""
    return queries.abc_analysis()


@app.get('/api/analysis/rfm')
def rfm_segments():
    return queries.rfm_segments()


@app.get('/api/meta/quality')
def quality_stats():
    """数据质量统计"""
    return queries.quality_stats()


@app.get('/api/orders/returns-monthly')
def returns_monthly():
    """月度退货分析"""
    return queries.returns_monthly()


@app.get('/api/olap/query')
def olap_query(
    dimensions: str = Query(..., description='逗号分隔,如 time.month,customer.country'),
    metrics: str = Query(..., description='逗号分隔,如 revenue,orders'),
    filters: str = Query('', description='逗号分隔,如 time.year=2011,country.region=欧洲'),
    start: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$', description='起始日期(含)'),
    end: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$', description='结束日期(含)'),
):
    """通用多维聚合:常用组合走预聚合视图,其余明细钻透(白名单防注入)"""
    try:
        dims, mets, fils, start, end = _parse_olap_params(
            dimensions, metrics, filters, start, end)
        return queries.olap_query(dims, mets, fils, start, end)
    except (KeyError, ValueError):
        raise HTTPException(400, '维度/指标/过滤条件非法')


# ---------- 导出接口(支持取数结果导出) ----------

@app.get('/api/export/olap')
def export_olap(
    dimensions: str = Query(...),
    metrics: str = Query(...),
    filters: str = Query(''),
    start: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$'),
    end: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$'),
    format: str = Query('csv', pattern='^(csv|xlsx)$'),
):
    """通用多维聚合结果导出(csv / xlsx,取数中心使用 xlsx 全量导出)"""
    try:
        dims, mets, fils, start, end = _parse_olap_params(
            dimensions, metrics, filters, start, end)
        records = queries.olap_query(dims, mets, fils, start, end)
        if format == 'xlsx':
            # 层级维度(前 N-1 个)导出时合并单元格,如 年份/季度 合并、月份不合并
            merge_labels = queries.dim_labels(dims)[:-1] if dims else []
            return _xlsx_response(records, merge_labels)
        return _csv_response(records)
    except (KeyError, ValueError):
        raise HTTPException(400, '维度/指标/过滤条件非法')


@app.get('/api/export/products')
def export_products(top: int = Query(50, ge=1, le=100)):
    """商品销售导出"""
    return _csv_response(queries.top_products(top))


@app.get('/api/export/rfm')
def export_rfm():
    """RFM 分层导出"""
    return _csv_response(queries.rfm_segments())


@app.get('/api/export/returns')
def export_returns():
    """退货月度导出"""
    return _csv_response(queries.returns_monthly())


@app.get('/api/export/quality')
def export_quality():
    """数据质量统计导出"""
    return _csv_response([queries.quality_stats()])


@app.post('/api/ai/query')
def ai_query(q: Question):
    """智能问答:自然语言 → 规则匹配 → 白名单校验 → 预聚合/明细查询(无外部 API)"""
    parsed = assistant.nl_to_query(q.question)
    try:
        data = queries.olap_query(
            parsed['dimensions'], parsed['metrics'], parsed.get('filters', []))
    except (KeyError, ValueError):
        raise HTTPException(400, '解析结果超出白名单,已拒绝执行')
    return {'question': q.question,
            'answer': parsed.get('answer', ''),
            'data': data, 'mode': 'rule'}


@app.get('/api/ai/insight')
def ai_insight():
    """智能洞察:KPI + 国家分布 → 中文业务总结(规则模板)"""
    kpi = queries.kpi_overview()
    countries = queries.sales_by_country()
    text = assistant.generate_insight(kpi, countries)
    return {'text': text, 'kpi': kpi, 'countries': countries, 'mode': 'rule'}
