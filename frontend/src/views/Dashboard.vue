<script setup>
import { ref, computed, onMounted } from 'vue'
import { getKpi, getInsight, getTrend, getCountries, getAbc, getRegions } from '../api'
import BaseChart from '../components/BaseChart.vue'
import Sparkline from '../components/Sparkline.vue'

const kpi = ref(null)
const insight = ref(null)
const granularity = ref('month')
const trendData = ref([])
const countries = ref([])
const abc = ref([])
const regions = ref([])
const loading = ref(true)

// KPI 卡片配置(computed 缓存格式化结果,避免每次渲染重分配,性能复审 P2-1)
// spark:迷你趋势折线(月度序列);ring:单值指标的环形占比
const kpiCards = computed(() => {
  const k = kpi.value
  const t = trendData.value
  return [
    { label: '总销售额', value: (k.revenue / 10000).toFixed(1) + ' 万 £', color: '#409EFF',
      spark: t.map(r => r.revenue) },
    { label: '订单量', value: k.orders.toLocaleString(), color: '#67C23A',
      spark: t.map(r => r.orders) },
    { label: '销量(件)', value: k.qty.toLocaleString(), color: '#E6A23C',
      spark: t.map(r => r.qty) },
    { label: '客单价', value: k.avg_order_value + ' £', color: '#F56C6C',
      spark: t.map(r => r.orders ? +(r.revenue / r.orders).toFixed(0) : 0) },
    { label: '复购率', value: k.repeat_rate + '%', color: '#909399',
      ring: k.repeat_rate },
  ]
})

const trendOption = computed(() => {
  const keyOf = row => {
    if (granularity.value === 'year') return `${row.year}年`
    if (granularity.value === 'quarter') return `${row.year}年第${row.quarter}季度`
    return `${row.year}年${row.month}月`
  }
  // 月粒度时:每年 1 月画年份分隔虚线
  const yearMarks = granularity.value === 'month'
    ? trendData.value.filter(r => r.month === 1)
        .map(r => ({ xAxis: keyOf(r), name: `${r.year}年` }))
    : []
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['销售额(万元)', '订单量'] },
    grid: { left: 55, right: 55, top: 40, bottom: 70 },
    xAxis: { type: 'category', data: trendData.value.map(keyOf),
      axisLabel: { fontSize: 12 } },
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      { type: 'slider', height: 18, bottom: 6 },
    ],
    yAxis: [
      { type: 'value', name: '销售额(万元)' },
      { type: 'value', name: '订单量' },
    ],
    series: [
      { name: '销售额(万元)', type: 'line', smooth: true, areaStyle: { opacity: 0.15 },
        data: trendData.value.map(r => +(r.revenue / 10000).toFixed(1)),
        markLine: { silent: true, symbol: 'none',
          label: { formatter: '{b}', position: 'insideEndTop' },
          lineStyle: { color: '#909399', type: 'dashed' }, data: yearMarks } },
      { name: '订单量', type: 'line', smooth: true, yAxisIndex: 1,
        data: trendData.value.map(r => r.orders) },
    ],
  }
})

const countryOption = computed(() => {
  const d = countries.value.slice(0, 10).reverse()
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 万元` },
    grid: { left: 100, right: 40, top: 20, bottom: 30 },
    xAxis: { type: 'value', name: '销售额(万元)' },
    yAxis: { type: 'category', data: d.map(r => r.country_cn) },
    series: [{ type: 'bar', barMaxWidth: 14,
      data: d.map(r => +(r.revenue / 10000).toFixed(1)),
      itemStyle: { color: '#67C23A', borderRadius: [0, 4, 4, 0] } }],
  }
})

const abcOption = computed(() => {
  const order = ['A', 'B', 'C']
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name} 类商品: ${p[0].value} 个` },
    grid: { left: 50, right: 30, top: 30, bottom: 30 },
    xAxis: { type: 'category', data: abc.value.map(a => a.abc_class + ' 类') },
    yAxis: { type: 'value', name: '商品数' },
    series: [{ type: 'bar', barMaxWidth: 40,
      data: abc.value.map(a => a.products),
      itemStyle: { color: '#409EFF', borderRadius: [4, 4, 0, 0] } }],
  }
})

const regionOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 万元 ({d}%)' },
  legend: { bottom: 0 },
  series: [{ name: '大洲', type: 'pie', radius: ['35%', '62%'],
    data: regions.value.map(r => ({ name: r.region_cn, value: +(r.revenue / 10000).toFixed(1) })),
    label: { formatter: '{b}\n{d}%' } }],
}))

async function load() {
  loading.value = true
  try {
    ;[kpi.value, insight.value, trendData.value, countries.value,
      abc.value, regions.value] = await Promise.all([
      getKpi(), getInsight(), getTrend(granularity.value), getCountries(),
      getAbc(), getRegions(),
    ])
  } finally {
    loading.value = false
  }
}
function switchG(g) { granularity.value = g; getTrend(g).then(d => trendData.value = d) }
onMounted(load)
</script>

<template>
  <div v-loading="loading" element-loading-text="数据加载中...">
    <el-card v-if="insight" class="insight" shadow="hover">
      <template #header>🤖 智能洞察
        <el-tag size="small" type="info">规则引擎 · 无外部依赖</el-tag>
      </template>
      <p class="insight-text">{{ insight.text }}</p>
    </el-card>

    <!-- KPI 行用 flex 五等分:el-col 不支持 4.8 小数栅格(EP 无对应样式,曾致卡片左挤) -->
    <div v-if="kpi" class="kpi-row">
      <el-card v-for="c in kpiCards" :key="c.label" shadow="hover" class="kpi">
        <div class="kpi-label">{{ c.label }}</div>
        <div class="kpi-value" :style="{ color: c.color }">{{ c.value }}</div>
        <!-- 迷你趋势折线;单值指标(复购率)用迷你环形 -->
        <Sparkline v-if="c.spark" :values="c.spark" :color="c.color" />
        <el-progress v-else type="circle" :percentage="c.ring" :width="52"
                     :stroke-width="6" :color="c.color" class="kpi-ring" />
      </el-card>
    </div>

    <el-row :gutter="12" class="row">
      <el-col :span="24"><el-card shadow="hover">
        <template #header>📈 销售趋势(时间维下钻)
          <el-radio-group v-model="granularity" size="small" style="float:right" @change="switchG">
            <el-radio-button value="year">年</el-radio-button>
            <el-radio-button value="quarter">季</el-radio-button>
            <el-radio-button value="month">月</el-radio-button>
          </el-radio-group>
        </template>
        <BaseChart :option="trendOption" height="300px" />
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🌍 国家销售 Top 10</template>
        <BaseChart :option="countryOption" height="290px" />
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🏷️ 商品 ABC 分类(帕累托)</template>
        <BaseChart :option="abcOption" height="290px" />
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🌐 大洲销售占比</template>
        <BaseChart :option="regionOption" height="290px" />
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.insight { margin-bottom: var(--gap-card); }
.insight-text { margin: 0; line-height: 1.8; }
.row { margin-bottom: var(--gap-card); }
/* KPI 行:flex 五等分,间距消费令牌(修复 el-col 4.8 无效导致的左挤) */
.kpi-row {
  display: flex;
  gap: var(--gap-card);
  margin-bottom: var(--gap-card);
}
/* KPI 卡片:1:1 正方形、内容垂直居中、细边框(消费设计令牌,Task 5) */
.kpi {
  flex: 1;
  min-width: 0;
  aspect-ratio: 1 / 1;
  border: 1px solid var(--color-border);
}
/* 内容居中必须作用在卡片 body(根元素 flex 管不到内部) */
.kpi :deep(.el-card__body) {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
}
.kpi-label { color: var(--color-text-secondary); font-size: 14px; }
.kpi-value { font-size: var(--font-size-kpi); font-weight: 600; margin-top: var(--gap-sm); }
.kpi-ring { margin: 6px auto 0; display: flex; justify-content: center; }
</style>
