<script setup>
import { ref, computed, onMounted } from 'vue'
import { getKpi, getRfm, getRegions, downloadCsv } from '../api'
import BaseChart from '../components/BaseChart.vue'

const kpi = ref(null)
const rfm = ref([])
const regions = ref([])
const loading = ref(true)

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

const regionOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 万元 ({d}%)' },
  legend: { bottom: 0 },
  series: [{ type: 'pie', radius: ['35%', '62%'],
    data: regions.value.map(r => ({ name: r.region_cn, value: +(r.revenue / 10000).toFixed(1) })),
    label: { formatter: '{b}\n{d}%' } }],
}))

onMounted(async () => {
  try {
    ;[kpi.value, rfm.value, regions.value] = await Promise.all([
      getKpi(), getRfm(), getRegions(),
    ])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" element-loading-text="数据加载中...">
    <el-row v-if="kpi" :gutter="12" class="row">
      <el-col :span="8"><el-card shadow="hover" class="stat">
        <div class="label">客户总数</div>
        <div class="value" style="color:#409EFF">{{ kpi.customers.toLocaleString() }}</div>
        <div class="note">有客户 ID 的有效客户</div>
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover" class="stat">
        <div class="label">复购客户数</div>
        <div class="value" style="color:#67C23A">{{ kpi.repeat_customers.toLocaleString() }}</div>
        <div class="note">下单超过 1 次的客户</div>
      </el-card></el-col>
      <el-col :span="8"><el-card shadow="hover" class="stat">
        <div class="label">复购率</div>
        <div class="value" style="color:#E6A23C">{{ kpi.repeat_rate }}%</div>
        <div class="note">批发型业务,复购是核心特征</div>
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12" class="row">
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🌐 客户大洲分布</template>
        <BaseChart :option="regionOption" height="330px" />
      </el-card></el-col>
      <el-col :span="16"><el-card shadow="hover">
        <template #header>💎 客户价值分层(RFM 模型)
          <span class="sub">R=最近购买 F=购买频次 M=消费金额</span>
          <el-button size="small" style="float:right"
                     @click="downloadCsv('/export/rfm', {}, 'RFM客户分层')">⬇️ 导出</el-button>
        </template>
        <BaseChart :option="rfmOption" height="330px" />
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.row { margin-bottom: 12px; }
.stat { text-align: center; }
.label { color: #909399; font-size: 14px; }
.value { font-size: 28px; font-weight: 700; margin-top: 6px; }
.note { color: #c0c4cc; font-size: 12px; margin-top: 4px; }
.sub { color: #909399; font-size: 12px; font-weight: normal; margin-left: 8px; }
</style>
