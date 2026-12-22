<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getTrendGrowth, getAbc, getRfm, olapQuery } from '../api'
import BaseChart from '../components/BaseChart.vue'

const growth = ref([])
const abc = ref([])
const rfm = ref([])
const aov = ref([])
const loading = ref(true)

// 环比走势
const growthOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: 环比 ${p[0].value ?? '—'}%` },
  grid: { left: 55, right: 40, top: 30, bottom: 55 },
  xAxis: { type: 'category',
    data: growth.value.map(r => `${r.year}年${r.month}月`), axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', name: '环比(%)' },
  series: [{ type: 'line', smooth: true,
    data: growth.value.map(r => r.mom_pct),
    markPoint: { data: [{ type: 'max', name: '最高' }, { type: 'min', name: '最低' }] },
    itemStyle: { color: '#F56C6C' } }],
}))

const abcOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 个商品` },
  grid: { left: 50, right: 30, top: 30, bottom: 30 },
  xAxis: { type: 'category', data: abc.value.map(a => a.abc_class + ' 类') },
  yAxis: { type: 'value', name: '商品数' },
  series: [{ type: 'bar', barMaxWidth: 44,
    data: abc.value.map(a => a.products),
    itemStyle: { color: params => ['#0b3d91', '#409EFF', '#b8d4f0'][params.dataIndex],
                 borderRadius: [4, 4, 0, 0] } }],
}))

const rfmOption = computed(() => {
  const d = [...rfm.value].reverse()
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 名客户` },
    grid: { left: 120, right: 50, top: 20, bottom: 30 },
    xAxis: { type: 'value', name: '客户数' },
    yAxis: { type: 'category', data: d.map(r => r.segment) },
    series: [{ type: 'bar', barMaxWidth: 18,
      data: d.map(r => r.customers),
      itemStyle: { color: '#409EFF', borderRadius: [0, 4, 4, 0] } }],
  }
})

// 客单价月度趋势
const aovOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 英镑` },
  grid: { left: 55, right: 40, top: 30, bottom: 55 },
  xAxis: { type: 'category',
    data: aov.value.map(r => `${r['年份']}年${r['月份']}月`), axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', name: '客单价(£)' },
  series: [{ type: 'line', smooth: true, areaStyle: { opacity: 0.15 },
    data: aov.value.map(r => r['客单价']),
    itemStyle: { color: '#67C23A' } }],
}))

onMounted(async () => {
  try {
    const results = await Promise.allSettled([
      getTrendGrowth(), getAbc(), getRfm(),
      olapQuery(['time.year', 'time.month'], ['avg_order_value']),
    ])
    // 任一接口失败时保留其余成功结果,避免整页空白
    const [growthRes, abcRes, rfmRes, aovRes] = results
    growth.value = growthRes.status === 'fulfilled' ? growthRes.value : []
    abc.value = abcRes.status === 'fulfilled' ? abcRes.value : []
    rfm.value = rfmRes.status === 'fulfilled' ? rfmRes.value : []
    aov.value = aovRes.status === 'fulfilled' ? aovRes.value : []
    if (results.some(r => r.status === 'rejected')) {
      ElMessage.error('部分分析数据加载失败,已展示其余结果')
    }
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" element-loading-text="归因分析计算中...">
    <el-row :gutter="12" class="row">
      <el-col :span="16"><el-card shadow="hover">
        <template #header>📉 月度环比走势(归因)
          <span class="sub">2011 年初环比连续为负,对应圣诞季后回落</span>
        </template>
        <BaseChart :option="growthOption" height="300px" />
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🏷️ ABC 商品分类
          <span class="sub">A 类 802 个商品贡献 80% 销售额</span>
        </template>
        <BaseChart :option="abcOption" height="300px" />
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col :span="12"><el-card shadow="hover">
        <template #header>💎 RFM 客户分层(归因)
          <span class="sub">重要价值客户 463 名贡献近半销售额</span>
        </template>
        <BaseChart :option="rfmOption" height="320px" />
      </el-card></el-col>
      <el-col :span="12"><el-card shadow="hover">
        <template #header>💷 客单价月度趋势</template>
        <BaseChart :option="aovOption" height="320px" />
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.row { margin-bottom: 12px; }
.sub { color: #909399; font-size: 12px; font-weight: normal; margin-left: 8px; }
</style>
