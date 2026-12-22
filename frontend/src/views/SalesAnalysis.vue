<script setup>
import { ref, computed, onMounted } from 'vue'
import { olapQuery, getTrendGrowth, getHours, getCountries, getRegions, downloadCsv } from '../api'
import BaseChart from '../components/BaseChart.vue'

// 数据范围:Online Retail 2010-12-01 ~ 2011-12-09
const DATA_MIN = new Date('2010-12-01')
const DATA_MAX = new Date('2011-12-09')

const quickYear = ref(0) // 快捷年份:0=全部
const dateRange = ref(null) // 自定义日期范围 [start, end]
const trend = ref([])
const regionData = ref([])
const countryData = ref([])
const hours = ref([])
const loading = ref(true)

const rangeLabel = computed(() => {
  const [s, e] = dateRange.value || []
  return s ? `${s} ~ ${e}` : '全部日期(2010-12 ~ 2011-12)'
})

const disabledDate = d => d < DATA_MIN || d > DATA_MAX

// 月度趋势(带环比标注)
const trendOption = computed(() => {
  const keys = trend.value.map(r => `${r.year}年${r.month}月`)
  const yearMarks = trend.value
    .filter(r => r.month === 1)
    .map(r => ({ xAxis: `${r.year}年1月`, name: `${r.year}年` }))
  return {
    tooltip: {
      trigger: 'axis',
      formatter: params => {
        const p = params[0]
        const row = trend.value[p.dataIndex]
        const mom = row.mom_pct != null ? `环比 ${row.mom_pct}%` : ''
        return `${p.name}<br/>销售额: ${p.value} 万元<br/>订单量: ${params[1].value}<br/>${mom}`
      },
    },
    legend: { data: ['销售额(万元)', '订单量'] },
    grid: { left: 55, right: 55, top: 40, bottom: 70 },
    xAxis: { type: 'category', data: keys, axisLabel: { fontSize: 12 } },
    dataZoom: [
      { type: 'inside', start: 0, end: 100 },
      { type: 'slider', height: 18, bottom: 6 },
    ],
    yAxis: [{ type: 'value', name: '销售额(万元)' }, { type: 'value', name: '订单量' }],
    series: [
      { name: '销售额(万元)', type: 'line', smooth: true, areaStyle: { opacity: 0.15 },
        data: trend.value.map(r => +(r.revenue / 10000).toFixed(1)),
        markLine: { silent: true, symbol: 'none',
          label: { formatter: '{b}', position: 'insideEndTop' },
          lineStyle: { color: '#909399', type: 'dashed' }, data: yearMarks } },
      { name: '订单量', type: 'line', smooth: true, yAxisIndex: 1,
        data: trend.value.map(r => r.orders) },
    ],
  }
})

const countryOption = computed(() => {
  const d = countryData.value.slice(0, 12).reverse()
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 万元` },
    grid: { left: 90, right: 40, top: 20, bottom: 30 },
    xAxis: { type: 'value', name: '销售额(万元)' },
    yAxis: { type: 'category', data: d.map(r => r['国家']) },
    series: [{ type: 'bar', barMaxWidth: 14,
      data: d.map(r => +(r['销售额'] / 10000).toFixed(1)),
      itemStyle: { color: '#E6A23C', borderRadius: [0, 4, 4, 0] } }],
  }
})

const regionOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 万元` },
  grid: { left: 60, right: 30, top: 30, bottom: 30 },
  xAxis: { type: 'category', data: regionData.value.map(r => r['大洲']) },
  yAxis: { type: 'value', name: '销售额(万元)' },
  series: [{ type: 'bar', barMaxWidth: 40,
    data: regionData.value.map(r => +(r['销售额'] / 10000).toFixed(1)),
    itemStyle: { color: '#409EFF', borderRadius: [4, 4, 0, 0] } }],
}))

const hourOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 45, right: 30, top: 30, bottom: 30 },
  xAxis: { type: 'category', name: '下单时段',
    data: hours.value.map(h => `${h.hour_of_day}时`) },
  yAxis: { type: 'value', name: '订单量' },
  series: [{ type: 'bar', data: hours.value.map(h => h.orders),
    itemStyle: { color: '#67C23A' } }],
}))

async function load() {
  loading.value = true
  try {
    const [start, end] = dateRange.value || [null, null]
    const [trendRows, regionRows, countryRows, hourRows] = await Promise.all([
      dateRange.value
        ? olapQuery(['time.year', 'time.month'], ['revenue', 'orders'], [], start, end)
        : Promise.resolve(getTrendGrowth()),
      olapQuery(['country.region'], ['revenue'], [], start, end),
      olapQuery(['customer.country'], ['revenue'], [], start, end),
      getHours(),
    ])
    // 统一趋势数据结构:通用接口返回中文列名,映射为统一字段(筛选时无环比)
    trend.value = trendRows.map(r => ({
      year: r['年份'] ?? r.year,
      month: r['月份'] ?? r.month,
      revenue: r['销售额'] ?? r.revenue,
      orders: r['订单量'] ?? r.orders,
      mom_pct: r.mom_pct ?? null,
    }))
    regionData.value = regionRows
    countryData.value = countryRows
    hours.value = hourRows
  } finally {
    loading.value = false
  }
}

function setQuick(year) {
  quickYear.value = year
  if (!year) dateRange.value = null
  else if (year === 2010) dateRange.value = ['2010-12-01', '2010-12-31']
  else dateRange.value = ['2011-01-01', '2011-12-31']
  load()
}

function onRangeChange() {
  quickYear.value = 0
  load()
}

function exportCurrent() {
  const [start, end] = dateRange.value || [null, null]
  downloadCsv('/export/olap',
    { dimensions: 'time.year,time.month', metrics: 'revenue,orders',
      filters: '', start, end, name: '销售趋势' },
    '销售趋势')
}
onMounted(load)
</script>

<template>
  <div v-loading="loading" element-loading-text="数据加载中...">
    <el-card shadow="hover" class="filter-bar">
      <span class="filter-label">🔍 切片筛选:</span>
      <el-radio-group v-model="quickYear" @change="setQuick">
        <el-radio-button :value="0">全部</el-radio-button>
        <el-radio-button :value="2010">2010 年</el-radio-button>
        <el-radio-button :value="2011">2011 年</el-radio-button>
      </el-radio-group>
      <el-date-picker
        v-model="dateRange" type="daterange"
        value-format="YYYY-MM-DD"
        start-placeholder="开始日期" end-placeholder="结束日期"
        :disabled-date="disabledDate" size="default"
        @change="onRangeChange" />
      <span class="filter-tip">当前范围:{{ rangeLabel }}(趋势 / 国家 / 大洲 随筛选联动)</span>
      <el-button size="small" style="margin-left:auto" @click="exportCurrent">⬇️ 导出当前结果</el-button>
    </el-card>

    <el-row :gutter="12" class="row">
      <el-col :span="16"><el-card shadow="hover">
        <template #header>📈 月度销售趋势(悬浮查看环比)</template>
        <BaseChart :option="trendOption" height="340px" />
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🌐 大洲销售额</template>
        <BaseChart :option="regionOption" height="340px" />
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12" class="row">
      <el-col :span="12"><el-card shadow="hover">
        <template #header>🌍 国家销售 Top 12</template>
        <BaseChart :option="countryOption" height="300px" />
      </el-card></el-col>
      <el-col :span="12"><el-card shadow="hover">
        <template #header>⏰ 下单时段分布</template>
        <BaseChart :option="hourOption" height="300px" />
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.filter-bar { margin-bottom: 12px; display: flex; align-items: center; gap: 16px; }
.filter-label { font-weight: 600; }
.filter-tip { color: #909399; font-size: 12px; }
.row { margin-bottom: 12px; }
</style>
