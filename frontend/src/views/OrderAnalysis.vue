<script setup>
import { ref, computed, onMounted } from 'vue'
import { getQuality, getHours, downloadCsv } from '../api'
import axios from 'axios'
import BaseChart from '../components/BaseChart.vue'

const api = axios.create({ baseURL: '/api' })
const quality = ref(null)
const hours = ref([])
const returns = ref([])
const loading = ref(true)

const qualityCards = computed(() => {
  const q = quality.value || {}
  const missingPct = q.missing_customer_pct ?? 0
  return [
    { label: '明细行数', value: (q.total_rows || 0).toLocaleString(),
      note: 'DWD 清洗后全量', pct: 100 },
    { label: '取消订单行', value: (q.cancelled_rows || 0).toLocaleString(),
      note: `占比 ${q.cancelled_pct ?? 0}%`, pct: q.cancelled_pct ?? 0 },
    { label: '退货行(负数量)', value: (q.return_rows || 0).toLocaleString(),
      note: `占比 ${q.return_pct ?? 0}%`, pct: q.return_pct ?? 0 },
    { label: '异常价格行', value: (q.bad_price_rows || 0).toLocaleString(),
      note: `占比 ${q.bad_price_pct ?? 0}%`, pct: q.bad_price_pct ?? 0 },
    { label: '缺失客户ID行', value: (q.missing_customer_rows || 0).toLocaleString(),
      note: `占比 ${missingPct.toFixed(2)}%`, pct: missingPct },
  ]
})

const returnsOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 万元` },
  grid: { left: 55, right: 30, top: 30, bottom: 60 },
  xAxis: { type: 'category',
    data: returns.value.map(r => `${r.year}年${r.month}月`),
    axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', name: '退货金额(万元)' },
  series: [{ type: 'bar', barMaxWidth: 24,
    data: returns.value.map(r => +(r.return_amount / 10000).toFixed(1)),
    itemStyle: { color: '#F56C6C', borderRadius: [4, 4, 0, 0] } }],
}))

const hourOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 45, right: 30, top: 30, bottom: 30 },
  xAxis: { type: 'category', name: '下单时段',
    data: hours.value.map(h => `${h.hour_of_day}时`) },
  yAxis: { type: 'value', name: '订单量' },
  series: [{ type: 'line', smooth: true, areaStyle: { opacity: 0.15 },
    data: hours.value.map(h => h.orders), itemStyle: { color: '#409EFF' } }],
}))

onMounted(async () => {
  try {
    ;[quality.value, hours.value, returns.value] = await Promise.all([
      getQuality(), getHours(), api.get('/orders/returns-monthly').then(r => r.data),
    ])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" element-loading-text="数据加载中...">
    <!-- 质量卡行用 flex 五等分:el-col 不支持 4.8 小数栅格(EP 无对应样式) -->
    <div class="kpi-row">
      <el-card v-for="c in qualityCards" :key="c.label" shadow="hover" class="kpi-card">
        <div class="kpi-label">{{ c.label }}</div>
        <div class="kpi-value">{{ c.value }}</div>
        <!-- 迷你环形:占比可视化,居中放置 -->
        <el-progress type="circle" :percentage="c.pct" :width="56"
                     :stroke-width="6" color="#1677ff" class="kpi-progress" />
        <div class="kpi-note">{{ c.note }}</div>
      </el-card>
    </div>

    <el-row :gutter="12" class="row">
      <el-col :span="12"><el-card shadow="hover">
        <template #header>↩️ 月度退货金额(数据质量业务延伸)
          <el-button size="small" style="float:right"
                     @click="downloadCsv('/export/returns', {}, '月度退货')">⬇️ 导出</el-button>
        </template>
        <BaseChart :option="returnsOption" height="320px" />
      </el-card></el-col>
      <el-col :span="12"><el-card shadow="hover">
        <template #header>⏰ 下单时段分布</template>
        <BaseChart :option="hourOption" height="320px" />
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col :span="24"><el-card shadow="hover">
        <template #header>📋 数据质量说明
          <span class="sub">完整报告见 docs/数据质量报告.md(ETL 自动生成)</span>
          <el-button size="small" style="float:right"
                     @click="downloadCsv('/export/quality', {}, '数据质量统计')">⬇️ 导出统计</el-button>
        </template>
        <p class="desc">
          本数据集为 UCI Online Retail 公开零售数据,存在以下典型质量问题,已在 ETL 清洗环节处理:
          ① InvoiceNo 以 C 开头的取消订单;② Quantity 为负的退货记录;③ UnitPrice ≤ 0 的异常价格;
          ④ CustomerID 缺失的匿名交易;⑤ 重复记录与商品描述缺失。
          DWD 层保留脏数据标记列(is_cancelled / is_return / is_bad_price),
          分析查询统一采用"有效销售口径"过滤,保证指标口径一致、过程可追溯。
        </p>
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.row { margin-bottom: var(--gap-card); }
/* 质量卡行:flex 五等分(与 KPI 行同规格,修复 el-col 4.8 无效) */
.kpi-row {
  display: flex;
  gap: var(--gap-card);
  margin-bottom: var(--gap-card);
}
/* 质量卡片与 KPI 卡同规格(类名统一 kpi-* 前缀):1:1 正方形 + 内容垂直居中,
 * 用 aspect-ratio 而非固定高度,保证不同分辨率下等分后仍为正方形 */
.kpi-card {
  flex: 1;
  min-width: 0;
  aspect-ratio: 1 / 1;
  border: 1px solid var(--color-border);
}
/* 内容居中必须作用在卡片 body(根元素 flex 管不到内部) */
.kpi-card :deep(.el-card__body) {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
}
.kpi-label { color: var(--color-text-secondary); font-size: 14px; }
.kpi-value { font-size: var(--font-size-kpi); font-weight: 600; margin-top: var(--gap-sm); color: var(--color-text); }
.kpi-progress { margin: 8px auto 0; display: flex; justify-content: center; }
.kpi-note { color: var(--color-text-secondary); font-size: var(--font-size-secondary); margin-top: 6px; }
.sub { color: var(--color-text-secondary); font-size: var(--font-size-secondary);
       font-weight: normal; margin-left: var(--gap-sm); }
.desc { margin: 0; line-height: 2; color: var(--color-text); }
</style>
