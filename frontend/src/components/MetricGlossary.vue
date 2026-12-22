<script setup>
import { ref } from 'vue'

const visible = defineModel({ type: Boolean, default: false })

// 指标字典(与 docs/指标字典.md 保持一致)
const metrics = [
  { name: '销售额', formula: 'SUM(明细行 数量 × 单价)', scope: 'DWS 日聚合 → 任意维度聚合',
    note: '有效销售口径(排除取消单/退货行/异常价格行)' },
  { name: '订单量', formula: 'COUNT(有效发票)', scope: 'DWS / ADS 发票粒度',
    note: '19,960 张 = 原始 25,900 − 取消 3,836 − 非取消无有效行 2,104' },
  { name: '销量', formula: 'SUM(有效行数量)', scope: 'DWS 日聚合', note: '有效销售口径商品件数(5,572,420)' },
  { name: '客单价', formula: '销售额 ÷ 订单量', scope: 'ADS KPI 视图', note: '平均每笔订单金额(£533.17)' },
  { name: '平均单价', formula: '销售额 ÷ 销量', scope: 'ADS KPI 视图', note: '平均每件商品金额(£1.91)' },
  { name: '复购率', formula: '有效发票数 ≥2 的客户数 ÷ 有效客户数', scope: 'ADS 客户 KPI 视图',
    note: '65.6%;有效客户 = 有有效发票的客户(4,338),有 CustomerID 的客户共 4,372' },
  { name: '客户数', formula: 'COUNT(DISTINCT 有效发票客户)', scope: 'ADS 客户 KPI 视图', note: '4,338' },
  { name: '商品 ABC 类别', formula: '单品销售额降序累计:A≤80% < B≤95% < C', scope: 'ADS ABC 视图',
    note: '帕累托分析:A 类 802 个商品贡献 80% 销售额' },
  { name: 'RFM 得分/分层', formula: 'R=最近下单距截止日天数 / F=有效发票数 / M=累计销售额,分档 1~5 并组合为 8 层', scope: 'ADS RFM 视图',
    note: '重要价值客户 463 名贡献近半销售额' },
  { name: '环比增长率', formula: '(本期销售额 − 上期) ÷ 上期', scope: 'ADS ROLLUP 月度行 + LAG(1)', note: '衡量逐月波动' },
  { name: '同比增长率', formula: '(本期 − 去年同期) ÷ 去年同期', scope: 'ADS ROLLUP 月度行 + LAG(12)',
    note: '数据仅 13 个月,仅 2011-12 可算' },
  { name: '退货金额', formula: 'SUM(ABS(负数量行金额))', scope: 'ADS 月度退货视图',
    note: '£893,979.73;全部负数量行(含取消发票),与质量报告同口径' },
  { name: '退货行数', formula: 'COUNT(负数量行)', scope: 'DWD 标记列', note: '10,587 行(1.95%)' },
  { name: '取消率 / 异常价格率 / 缺失客户率 / 缺失描述率',
    formula: '各问题行数 ÷ 原始行数(541,909)', scope: 'ADS 质量视图',
    note: '1.71% / 0.46% / 24.92% / 0.27%(退货行数占比见上一行)' },
]
</script>

<template>
  <el-dialog v-model="visible" title="📖 指标口径说明(指标字典)" width="880px">
    <p class="tip">所有销售类指标统一采用「有效销售口径」:排除取消订单、退货行、异常价格行。完整字典见 docs/指标字典.md。</p>
    <el-table :data="metrics" size="small" border stripe max-height="500">
      <el-table-column prop="name" label="指标" width="190" />
      <el-table-column prop="formula" label="计算逻辑" width="260" />
      <el-table-column prop="scope" label="数据来源层" width="180" />
      <el-table-column prop="note" label="口径说明" min-width="240" />
    </el-table>
  </el-dialog>
</template>

<style scoped>
.tip { color: #909399; font-size: 13px; margin: 0 0 8px; }
</style>
