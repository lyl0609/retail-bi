# -*- coding: utf-8 -*-
"""智能问答模块(规则引擎版,无外部 API 依赖)

设计取舍:不调用大模型 API,基于关键词匹配 + 预设查询模板
解析用户问题,零成本、零网络依赖,答辩演示完全可控。
报告中可表述为"基于规则模板匹配的自然语言查询接口"。"""

# 规则库:关键词 → 受控查询参数(维度/指标/过滤均为白名单枚举)
# 具体条件规则(年份/国家/大洲)排在通用维度规则之前,避免"2011 年趋势"被趋势规则吞掉过滤条件
_RULES = [
    (('2011', '去年'), {'dimensions': ['time.month'], 'metrics': ['revenue', 'orders'],
                       'filters': ['time.year=2011'], 'answer': '2011 年月度销售情况如下。'}),
    (('2010',), {'dimensions': ['time.month'], 'metrics': ['revenue', 'orders'],
                 'filters': ['time.year=2010'], 'answer': '2010 年 12 月销售情况如下。'}),
    (('英国',), {'dimensions': ['time.year', 'time.month'], 'metrics': ['revenue', 'orders'],
                 'filters': ['customer.country=英国'], 'answer': '英国市场的月度销售情况如下。'}),
    (('欧洲',), {'dimensions': ['customer.country'], 'metrics': ['revenue'],
                 'filters': ['country.region=欧洲'], 'answer': '欧洲各国销售额分布如下。'}),
    (('国家', '各国'), {'dimensions': ['customer.country'],
                        'metrics': ['revenue', 'orders'], 'filters': [],
                        'answer': '各国家的销售额与订单量分布如下。'}),
    (('大洲',), {'dimensions': ['country.region'], 'metrics': ['revenue'],
                 'filters': [], 'answer': '各大洲的销售额分布如下。'}),
    (('商品',), {'dimensions': ['product.item'], 'metrics': ['revenue', 'qty'],
                 'filters': [], 'answer': '各商品的销售额与销量排名如下。'}),
    (('季度',), {'dimensions': ['time.year', 'time.quarter'], 'metrics': ['revenue', 'orders'],
                 'filters': [], 'answer': '各季度销售额与订单量走势如下。'}),
    (('月度', '趋势', '月份'), {'dimensions': ['time.year', 'time.month'], 'metrics': ['revenue', 'orders'],
                               'filters': [], 'answer': '月度销售额与订单量趋势如下。'}),
]

_DEFAULT_QUERY = {'dimensions': ['time.year', 'time.month'], 'metrics': ['revenue', 'orders'],
                  'filters': [], 'answer': '月度销售额与订单量趋势如下。'}


def nl_to_query(question: str) -> dict:
    """自然语言 → 受控查询参数(关键词规则匹配,命中即返回)"""
    for keywords, query in _RULES:
        if any(k in question for k in keywords):
            return query
    return _DEFAULT_QUERY


# 洞察模板(基于 KPI + 国家分布规则生成)
_INSIGHT_TEMPLATE = (
    '本数据集共 {orders} 笔订单、{qty} 件商品,总销售额 {revenue} 万英镑,'
    '平均客单价 £{avg_order_value}。'
    '销售高度集中于英国(占比 {uk_pct}%),是核心市场;'
    '荷兰、爱尔兰、德国等欧洲国家为主要海外市场,'
    '其余市场占比仅 {other_pct}%,存在开拓空间。'
    '客户复购率高达 {repeat_rate}%,属于批发型复购业务模式,'
    '建议通过客户分级运营(RFM)维持核心客户粘性并提升客单价。'
)


def generate_insight(kpi: dict, countries: list) -> str:
    """KPI + 国家分布 → 中文业务洞察(规则模板生成)"""
    if not countries or not kpi.get('revenue'):
        return '暂无销售数据,请先运行 ETL 完成数据装载。'
    total = sum(r['revenue'] for r in countries) or 1
    pct = {r['country_cn']: round(r['revenue'] / total * 100, 1) for r in countries}
    other = 100 - pct.get('英国', 0)
    return _INSIGHT_TEMPLATE.format(
        orders=int(kpi['orders']), qty=int(kpi['qty']),
        revenue=round(kpi['revenue'] / 10000, 2),
        avg_order_value=kpi['avg_order_value'],
        uk_pct=pct.get('英国', 0), other_pct=round(other, 1),
        repeat_rate=kpi.get('repeat_rate', '-'),
    )
