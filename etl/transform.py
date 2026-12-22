# -*- coding: utf-8 -*-
"""Online Retail 数据清洗与分层建模:原始数据 → ODS 落地 + DWD 明细

DWD 采用星型模型:日期/商品/客户/国家 4 张维度表,
fact_sales(发票行粒度)与 fact_invoice(发票粒度)两张事实表。
取消单/退货/异常价格行不删除,以标记列保留,分析时按"有效销售口径"过滤。
"""
from pathlib import Path

import pandas as pd

from extract import read_raw

# 与 dwd.dim_product.description VARCHAR(200) 对齐
_DESCRIPTION_MAX_LEN = 200

# ---- 国家中文映射(Online Retail 全部国家/地区)----
_COUNTRY_CN = {
    'United Kingdom': '英国', 'France': '法国', 'Germany': '德国', 'EIRE': '爱尔兰',
    'Netherlands': '荷兰', 'Belgium': '比利时', 'Spain': '西班牙', 'Portugal': '葡萄牙',
    'Italy': '意大利', 'Switzerland': '瑞士', 'Norway': '挪威', 'Sweden': '瑞典',
    'Finland': '芬兰', 'Denmark': '丹麦', 'Poland': '波兰', 'Austria': '奥地利',
    'Greece': '希腊', 'Cyprus': '塞浦路斯', 'Malta': '马耳他', 'Iceland': '冰岛',
    'Lithuania': '立陶宛', 'Czech Republic': '捷克', 'Channel Islands': '海峡群岛',
    'Israel': '以色列', 'United Arab Emirates': '阿联酋', 'Bahrain': '巴林',
    'Saudi Arabia': '沙特阿拉伯', 'Lebanon': '黎巴嫩', 'Singapore': '新加坡',
    'Hong Kong': '中国香港', 'Japan': '日本', 'Australia': '澳大利亚',
    'USA': '美国', 'Canada': '加拿大', 'Brazil': '巴西', 'South Africa': '南非',
    'Nigeria': '尼日利亚', 'RSA': '南非', 'Unspecified': '未指明',
    'European Community': '欧共体',
}

# ---- 大洲分组 ----
_ASIA = {'Israel', 'United Arab Emirates', 'Bahrain', 'Saudi Arabia', 'Lebanon',
         'Singapore', 'Hong Kong', 'Japan'}
_AMERICA = {'USA', 'Canada', 'Brazil'}
_AFRICA = {'South Africa', 'Nigeria', 'RSA'}
_OCEANIA = {'Australia'}
_EUROPE = {'United Kingdom', 'France', 'Germany', 'EIRE', 'Netherlands', 'Belgium',
           'Spain', 'Portugal', 'Italy', 'Switzerland', 'Norway', 'Sweden',
           'Finland', 'Denmark', 'Poland', 'Austria', 'Greece', 'Cyprus', 'Malta',
           'Iceland', 'Lithuania', 'Czech Republic', 'Channel Islands',
           'European Community'}


def _country_region(country: str) -> str:
    """国家 → 大洲(未知国家归入'其他')"""
    if country in _ASIA:
        return '亚洲'
    if country in _AMERICA:
        return '美洲'
    if country in _AFRICA:
        return '非洲'
    if country in _OCEANIA:
        return '大洋洲'
    if country in _EUROPE:
        return '欧洲'
    return '其他'


def _normalize_text(value) -> str:
    """商品描述规范化:去控制字符与首尾空白,压缩连续空白"""
    if not isinstance(value, str):
        return ''
    text = ''.join(ch for ch in value if ch.isprintable())
    return ' '.join(text.split())


def _normalize_descriptions(series: pd.Series) -> pd.Series:
    """按唯一值批量规范化描述(54 万行中重复描述占绝大多数)"""
    mapping = {value: _normalize_text(value) for value in series.dropna().unique()}
    return series.map(mapping).where(series.notna(), '')


def _stat(key: str, name: str, layer: str, count: int, total,
          note: str | None = None) -> dict:
    """构造一条质量统计(pct 以原始行数为分母,维度行数等非比例项传 total=None)"""
    count = int(count)
    return {
        'check_key': key,
        'check_name': name,
        'layer': layer,
        'row_count': count,
        'pct': round(count / total * 100, 2) if total else None,
        'note': note,
    }


def clean(df: pd.DataFrame):
    """清洗 + 数据质量统计。返回 (清洗后明细, stats 列表)

    去重与缺失主键行删除在此完成;取消/退货/异常价格只打标记不删除。
    """
    raw_rows = len(df)
    stats = [_stat('raw_rows', '原始数据行数', 'ODS', raw_rows, raw_rows,
                   'Online Retail 原始记录')]

    work = df.copy()

    # 1. 全行重复
    duplicated = work.duplicated()
    stats.append(_stat('dedup_rows', '重复行数', 'ODS', duplicated.sum(), raw_rows,
                       '全行重复,已删除'))
    work = work[~duplicated].reset_index(drop=True)

    # 2. 缺失发票号/商品编码:无法构建事实表,删除并记录
    missing_invoice = int(work['InvoiceNo'].isna().sum())
    missing_stock = int(work['StockCode'].isna().sum())
    stats.append(_stat('missing_invoice_rows', '缺失发票号行数', 'DWD',
                       missing_invoice, raw_rows, '无法归属发票,已删除'))
    stats.append(_stat('missing_stock_code_rows', '缺失商品编码行数', 'DWD',
                       missing_stock, raw_rows, '无法关联商品维,已删除'))
    work = work[work['InvoiceNo'].notna() & work['StockCode'].notna()]
    work = work.reset_index(drop=True)

    # 3. 数值转换:无法解析或非整数的数量/单价行无法参与销售口径,删除并记录
    quantity = pd.to_numeric(work['Quantity'], errors='coerce')
    unit_price = pd.to_numeric(work['UnitPrice'], errors='coerce')
    is_non_integer = quantity.notna() & (quantity % 1 != 0)
    stats.append(_stat('non_numeric_quantity_rows', '非数值数量行数', 'DWD',
                       quantity.isna().sum(), raw_rows, '数量无法解析为数值,已删除'))
    stats.append(_stat('non_numeric_price_rows', '非数值单价行数', 'DWD',
                       unit_price.isna().sum(), raw_rows, '单价无法解析为数值,已删除'))
    stats.append(_stat('non_integer_quantity_rows', '非整数数量行数', 'DWD',
                       is_non_integer.sum(), raw_rows, '数量不是整数,已删除'))

    keep = quantity.notna() & unit_price.notna() & ~is_non_integer
    work = work[keep].reset_index(drop=True)
    quantity = quantity[keep].reset_index(drop=True)
    unit_price = unit_price[keep].reset_index(drop=True)

    # 4. 脏数据标记(只标记,不删除)
    work['is_cancelled'] = work['InvoiceNo'].str.upper().str.startswith('C')
    work['is_return'] = quantity < 0
    work['is_bad_price'] = unit_price <= 0
    stats.append(_stat('cancelled_rows', '取消订单行数', 'DWD',
                       work['is_cancelled'].sum(), raw_rows, '发票号以 C 开头'))
    stats.append(_stat('return_rows', '负数量(退货)行数', 'DWD',
                       work['is_return'].sum(), raw_rows, 'Quantity < 0'))
    stats.append(_stat('bad_price_rows', '异常价格行数', 'DWD',
                       work['is_bad_price'].sum(), raw_rows, 'UnitPrice <= 0'))
    stats.append(_stat('missing_customer_rows', '缺失 CustomerID 行数', 'DWD',
                       work['CustomerID'].isna().sum(), raw_rows,
                       '保留行,customer_id 置空,不参与客户分析'))
    stats.append(_stat('missing_description_rows', '缺失商品描述行数', 'DWD',
                       work['Description'].isna().sum(), raw_rows,
                       '同编码最高频描述回填,无描述编码填"未知商品"'))

    # 5. 描述规范化、金额计算、时间派生
    work['Description'] = _normalize_descriptions(work['Description'])
    work['Quantity'] = quantity.astype('Int64')
    work['UnitPrice'] = unit_price
    work['total_amount'] = (work['Quantity'] * work['UnitPrice']).round(2)

    invoice_ts = pd.to_datetime(work['InvoiceDate'], errors='coerce')
    stats.append(_stat('invalid_time_rows', '无效时间行数', 'DWD',
                       invoice_ts.isna().sum(), raw_rows, '无法解析 InvoiceDate,已删除'))
    work['invoice_ts'] = invoice_ts
    work['date_key'] = invoice_ts.dt.date
    work['hour_of_day'] = invoice_ts.dt.hour
    work = work[invoice_ts.notna()].reset_index(drop=True)

    work['Country'] = work['Country'].fillna('Unspecified')
    work['hour_of_day'] = work['hour_of_day'].astype('Int64')

    stats.append(_stat('dwd_rows', 'DWD 明细行数', 'DWD', len(work), raw_rows,
                       '去重后保留行数(脏数据以标记列保留)'))
    return work, stats


# ---- DWD 各表构建 ----

def build_dim_date(df: pd.DataFrame) -> pd.DataFrame:
    """日期维:覆盖数据实际日期范围,层次为年 → 季 → 月 → 日"""
    dates = pd.date_range(df['date_key'].min(), df['date_key'].max(), freq='D')
    return pd.DataFrame({
        'date_key': dates.date,
        'year': dates.year.astype('int16'),
        'quarter': dates.quarter.astype('int16'),
        'month': dates.month.astype('int16'),
        'month_cn': [f'{m}月' for m in dates.month],
        'day': dates.day.astype('int16'),
        'weekday': (dates.dayofweek + 1).astype('int16'),
        'is_weekend': dates.dayofweek >= 5,
    })


def build_dim_product(df: pd.DataFrame) -> pd.DataFrame:
    """商品维:StockCode 去重

    在真实描述中取出现次数最多的值;仅当该编码没有任何描述时填"未知商品"。
    """
    valid = df[['StockCode', 'Description']].dropna(subset=['StockCode'])
    if valid.empty:
        return pd.DataFrame(columns=['stock_code', 'description'])
    described = valid[valid['Description'] != '']
    counts = (described.groupby(['StockCode', 'Description']).size()
              .reset_index(name='n'))
    counts = counts.sort_values(['StockCode', 'n', 'Description'],
                                ascending=[True, False, True])
    best = counts.drop_duplicates('StockCode')[['StockCode', 'Description']]

    missing_codes = sorted(set(valid['StockCode'].unique()) - set(best['StockCode']))
    if missing_codes:
        fallback = pd.DataFrame({'StockCode': missing_codes,
                                 'Description': '未知商品'})
        best = pd.concat([best, fallback], ignore_index=True)

    best = best.sort_values('StockCode').reset_index(drop=True)
    return pd.DataFrame({
        'stock_code': best['StockCode'],
        'description': best['Description'].str.slice(0, _DESCRIPTION_MAX_LEN),
    })


def build_dim_customer(df: pd.DataFrame) -> pd.DataFrame:
    """客户维:有 CustomerID 的客户 + 常住国家 + 首单日期(RFM 的 R/F 计算用)"""
    valid = df[df['CustomerID'].notna()].sort_values('invoice_ts')
    return (valid.groupby('CustomerID', as_index=False)
            .agg(country=('Country', 'first'),
                 first_order_date=('date_key', 'first'))
            .rename(columns={'CustomerID': 'customer_id'}))


def build_dim_country(df: pd.DataFrame) -> pd.DataFrame:
    """国家维:中文名 + 大洲分组(支撑国家/大洲两级下钻)"""
    countries = sorted(df['Country'].dropna().unique())
    if not countries:
        return pd.DataFrame(columns=['country', 'country_cn', 'region_cn'])
    return pd.DataFrame([{
        'country': country,
        'country_cn': _COUNTRY_CN.get(country, country),
        'region_cn': _country_region(country),
    } for country in countries])


def build_fact_sales(df: pd.DataFrame) -> pd.DataFrame:
    """销售事实表(发票行粒度):保留脏数据标记列,分析时按口径过滤"""
    fact = df[['InvoiceNo', 'StockCode', 'CustomerID', 'Country', 'date_key',
               'hour_of_day', 'Quantity', 'UnitPrice', 'total_amount',
               'is_cancelled', 'is_return', 'is_bad_price']].rename(columns={
        'InvoiceNo': 'invoice_no', 'StockCode': 'stock_code',
        'CustomerID': 'customer_id', 'Country': 'country',
        'Quantity': 'quantity', 'UnitPrice': 'unit_price',
    })
    fact['customer_id'] = fact['customer_id'].where(fact['customer_id'].notna(), None)
    fact['quantity'] = fact['quantity'].astype('Int64')
    return fact


def build_fact_invoice(df: pd.DataFrame) -> pd.DataFrame:
    """发票事实表(发票粒度):有效行金额/数量、退货金额、取消行数汇总

    发票时间取该发票最早一行(跨午夜发票归入起始日期),保证 date_key 与
    hour_of_day 来自同一行。
    """
    work = df.copy()
    work['is_valid_row'] = ~(work['is_cancelled'] | work['is_return']
                             | work['is_bad_price'])
    work['valid_amount'] = work['total_amount'].where(work['is_valid_row'], 0.0)
    work['valid_qty'] = work['Quantity'].where(work['is_valid_row'], 0)
    work['return_abs_amount'] = work['total_amount'].abs().where(work['is_return'], 0.0)

    # 每张发票最早一行的时间/日期
    head_index = work.groupby('InvoiceNo')['invoice_ts'].idxmin()
    heads = (work.loc[head_index, ['InvoiceNo', 'date_key', 'hour_of_day']]
             .set_index('InvoiceNo'))

    invoice = work.groupby('InvoiceNo').agg(
        customer_id=('CustomerID', 'first'),
        country=('Country', 'first'),
        item_rows=('InvoiceNo', 'size'),
        valid_rows=('is_valid_row', 'sum'),
        qty=('valid_qty', 'sum'),
        revenue=('valid_amount', 'sum'),
        return_amount=('return_abs_amount', 'sum'),
        cancelled_rows=('is_cancelled', 'sum'),
    ).join(heads).reset_index()

    invoice['has_valid_sales'] = invoice['valid_rows'] > 0
    invoice['is_cancelled'] = invoice['InvoiceNo'].str.upper().str.startswith('C')
    invoice['revenue'] = invoice['revenue'].round(2)
    invoice['return_amount'] = invoice['return_amount'].round(2)
    invoice['qty'] = invoice['qty'].astype('Int64')
    invoice['hour_of_day'] = invoice['hour_of_day'].astype('Int64')
    invoice['customer_id'] = invoice['customer_id'].where(
        invoice['customer_id'].notna(), None)

    return invoice.rename(columns={'InvoiceNo': 'invoice_no'})[
        ['invoice_no', 'customer_id', 'country', 'date_key', 'hour_of_day',
         'item_rows', 'valid_rows', 'qty', 'revenue', 'return_amount',
         'cancelled_rows', 'has_valid_sales', 'is_cancelled']]


def build_ods(raw: pd.DataFrame) -> pd.DataFrame:
    """ODS 层:原始数据原样落地(只规范列名,不做类型转换与清洗)

    数值/时间字段在 DWD 清洗阶段统一解析,保证脏值也能进入 ODS。
    """
    return raw[['InvoiceNo', 'StockCode', 'Description', 'Quantity',
                'InvoiceDate', 'UnitPrice', 'CustomerID', 'Country']].rename(columns={
        'InvoiceNo': 'invoice_no', 'StockCode': 'stock_code',
        'Description': 'description', 'Quantity': 'quantity',
        'InvoiceDate': 'invoice_date', 'UnitPrice': 'unit_price',
        'CustomerID': 'customer_id', 'Country': 'country',
    })


def build_all(raw_path: Path):
    """入口:返回 ({表名: DataFrame}, stats 列表)"""
    raw = read_raw(raw_path)
    df, stats = clean(raw)
    if df.empty:
        raise ValueError(
            '清洗后无有效数据,请检查原始文件(详见 invalid_time_rows 等质量统计)')

    tables = {
        'ods.retail_raw': build_ods(raw),
        'dwd.dim_date': build_dim_date(df),
        'dwd.dim_product': build_dim_product(df),
        'dwd.dim_customer': build_dim_customer(df),
        'dwd.dim_country': build_dim_country(df),
        'dwd.fact_sales': build_fact_sales(df),
        'dwd.fact_invoice': build_fact_invoice(df),
    }

    # 维度/事实行数(非比例项,pct 记为 None)
    stats.extend([
        _stat('date_dim_rows', '日期维行数', 'DWD', len(tables['dwd.dim_date']), None,
              '覆盖数据时间范围'),
        _stat('product_dim_rows', '商品维行数', 'DWD', len(tables['dwd.dim_product']), None,
              '唯一 StockCode'),
        _stat('customer_dim_rows', '客户维行数', 'DWD', len(tables['dwd.dim_customer']), None,
              '有 CustomerID 的唯一客户'),
        _stat('country_dim_rows', '国家维行数', 'DWD', len(tables['dwd.dim_country']), None,
              '中文名 + 大洲分组'),
        _stat('invoice_rows', '发票事实行数', 'DWD', len(tables['dwd.fact_invoice']), None,
              '唯一发票数(发票粒度事实表)'),
    ])

    # orders 指标按分组 DISTINCT 计数,发票跨日期/国家会破坏跨组求和一致性;
    # 记录这两类发票数量,便于在数据质量报告中观察口径风险(当前应为 0)
    stats.extend([
        _stat('cross_date_invoices', '跨日期发票数', 'DWD',
              (df.groupby('InvoiceNo')['date_key'].nunique() > 1).sum(), None,
              '发票跨午夜,fact_invoice 归入最早日期'),
        _stat('cross_country_invoices', '跨国家发票数', 'DWD',
              (df.groupby('InvoiceNo')['Country'].nunique() > 1).sum(), None,
              '同一发票涉及多个国家'),
    ])
    return tables, stats
