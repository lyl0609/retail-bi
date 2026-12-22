<script setup>
import { ref, computed, onMounted } from 'vue'
import { getTopProducts, getAbc, downloadCsv } from '../api'
import BaseChart from '../components/BaseChart.vue'

const products = ref([])
const abc = ref([])
const loading = ref(true)

const short = s => (s && s.length > 28 ? s.slice(0, 28) + '…' : s)

const abcOption = computed(() => ({
  tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 个商品` },
  grid: { left: 50, right: 30, top: 30, bottom: 30 },
  xAxis: { type: 'category', data: abc.value.map(a => a.abc_class + ' 类') },
  yAxis: { type: 'value', name: '商品数' },
  series: [{
    type: 'bar', barMaxWidth: 44,
    data: abc.value.map(a => a.products),
    itemStyle: { color: params => ['#0b3d91', '#409EFF', '#b8d4f0'][params.dataIndex],
                 borderRadius: [4, 4, 0, 0] },
  }],
}))

const topOption = computed(() => {
  const d = products.value.slice(0, 15).reverse()
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 万元` },
    grid: { left: 210, right: 40, top: 20, bottom: 30 },
    xAxis: { type: 'value', name: '销售额(万元)' },
    yAxis: { type: 'category', data: d.map(r => short(r.description)) },
    series: [{ type: 'bar', barMaxWidth: 12,
      data: d.map(r => +(r.revenue / 10000).toFixed(1)),
      itemStyle: { color: '#409EFF', borderRadius: [0, 4, 4, 0] } }],
  }
})

onMounted(async () => {
  try {
    ;[products.value, abc.value] = await Promise.all([getTopProducts(20), getAbc()])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" element-loading-text="数据加载中...">
    <el-row :gutter="12" class="row">
      <el-col :span="8"><el-card shadow="hover">
        <template #header>🏷️ 商品 ABC 分类
          <span class="sub">A 类贡献 80% 销售额(帕累托)</span>
        </template>
        <BaseChart :option="abcOption" height="400px" />
      </el-card></el-col>
      <el-col :span="16"><el-card shadow="hover">
        <template #header>📦 商品销售额 Top 15
          <span class="sub">商品描述为源数据英文原文(脱敏数据集无中文名)</span>
        </template>
        <BaseChart :option="topOption" height="400px" />
      </el-card></el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col :span="24"><el-card shadow="hover">
        <template #header>🏅 单品销售额 Top 10
          <el-button size="small" style="float:right"
                     @click="downloadCsv('/export/products', { top: 50 }, '商品销售')">⬇️ 导出</el-button>
        </template>
        <el-table :data="products.slice(0, 10)" size="small" stripe max-height="360">
          <el-table-column type="index" label="#" width="45" />
          <el-table-column prop="stock_code" label="商品编码" width="110" />
          <el-table-column prop="description" label="商品描述" min-width="300" />
          <el-table-column label="销售额(£)" width="120" align="right">
            <template #default="{ row }">{{ row.revenue.toFixed(0) }}</template>
          </el-table-column>
          <el-table-column prop="qty" label="销量" width="90" align="right" />
        </el-table>
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.row { margin-bottom: 12px; }
.sub { color: #909399; font-size: 12px; font-weight: normal; margin-left: 8px; }
</style>
