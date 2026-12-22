<script setup>
import { ref, computed, onMounted } from 'vue'
import * as echarts from 'echarts'
import { getCountries, getRegions, downloadCsv } from '../api'
import BaseChart from '../components/BaseChart.vue'

const countries = ref([])
const regions = ref([])
const loading = ref(true)
const error = ref('')
// 地图实际存在的 hc-key 集合(注册地图时填充,用于过滤无区域的市场如香港)
const geoKeys = ref(new Set())

// 国家英文名 → 世界地图 hc-key(ISO2 小写)
const _ISO = {
  'United Kingdom': 'gb', 'France': 'fr', 'Germany': 'de', 'EIRE': 'ie',
  'Netherlands': 'nl', 'Belgium': 'be', 'Spain': 'es', 'Portugal': 'pt',
  'Italy': 'it', 'Switzerland': 'ch', 'Norway': 'no', 'Sweden': 'se',
  'Finland': 'fi', 'Denmark': 'dk', 'Poland': 'pl', 'Austria': 'at',
  'Greece': 'gr', 'Cyprus': 'cy', 'Malta': 'mt', 'Iceland': 'is',
  'Lithuania': 'lt', 'Czech Republic': 'cz', 'Israel': 'il',
  'United Arab Emirates': 'ae', 'Bahrain': 'bh', 'Saudi Arabia': 'sa',
  'Lebanon': 'lb', 'Singapore': 'sg', 'Hong Kong': 'hk', 'Japan': 'jp',
  'Australia': 'au', 'USA': 'us', 'Canada': 'ca', 'Brazil': 'br',
  'South Africa': 'za', 'Nigeria': 'ng', 'RSA': 'za',
}

// iso 键 → {订单量, 中文名} 查表(仅保留地图实际存在的区域,
// 世界地图无香港等独立 feature,防止"已标记 N 国"标签虚报,复审 T6-P2)
const byKey = computed(() => {
  const m = {}
  countries.value.forEach(c => {
    const iso = _ISO[c.country]
    if (iso && !geoKeys.value.has(iso)) return
    if (iso) m[iso] = { orders: c.orders, cn: c.country_cn, revenue: c.revenue }
  })
  return m
})

const maxOrders = computed(() => {
  const vals = countries.value.map(c => c.orders)
  return vals.length ? Math.max(...vals) : 1
})

function lerpColor(c1, c2, t) {
  const p = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16))
  const [r1, g1, b1] = p(c1), [r2, g2, b2] = p(c2)
  const c = v => Math.round(v).toString(16).padStart(2, '0')
  return `#${c(r1 + (r2 - r1) * t)}${c(g1 + (g2 - g1) * t)}${c(b1 + (b2 - b1) * t)}`
}
function heatColor(v) {
  const t = Math.min((v || 0) / maxOrders.value, 1)
  return t < 0.5
    ? lerpColor('#d9ecff', '#6cb2f5', t * 2)
    : lerpColor('#6cb2f5', '#0b3d91', (t - 0.5) * 2)
}

// 世界地图:标准 ECharts 热力路线(data + visualMap)
// 区域名已改写为 hc-key,与数据键一致;无 data 区域由 series 级 areaColor 浅灰兜底
const mapOption = computed(() => {
  const data = Object.keys(byKey.value).map(iso => ({
    name: iso, value: byKey.value[iso].orders,
  }))
  return {
    tooltip: {
      formatter: p => {
        const info = byKey.value[p.name]
        return info ? `${info.cn}: ${info.orders} 笔订单 / ${(info.revenue / 10000).toFixed(1)} 万元`
                    : `${p.name}: 无销售`
      },
    },
    visualMap: {
      min: 0, max: maxOrders.value || 1,
      orient: 'horizontal', left: 'center', bottom: 0,
      inRange: { color: ['#d9ecff', '#6cb2f5', '#0b3d91'] },
      text: ['订单多', '订单少'],
    },
    series: [{
      type: 'map', map: 'world',
      layoutCenter: ['50%', '52%'],
      layoutSize: '110%',
      label: { show: false },
      itemStyle: { borderColor: '#fff', borderWidth: 0.5, areaColor: '#e8eef5' },
      emphasis: {
        label: { show: true, fontSize: 12, fontWeight: 'bold', color: '#333',
          formatter: p => byKey.value[p.name]?.cn || p.name },
        itemStyle: { shadowBlur: 8, shadowColor: 'rgba(0,0,0,.25)' },
      },
      data,
    }],
  }
})

const regionOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 万元 ({d}%)' },
  legend: { bottom: 0 },
  series: [{ type: 'pie', radius: ['35%', '62%'],
    data: regions.value.map(r => ({ name: r.region_cn, value: +(r.revenue / 10000).toFixed(1) })),
    label: { formatter: '{b}\n{d}%' } }],
}))

const topCountryOption = computed(() => {
  const d = countries.value.slice(0, 10).reverse()
  return {
    tooltip: { trigger: 'axis', formatter: p => `${p[0].name}: ${p[0].value} 笔订单` },
    grid: { left: 90, right: 40, top: 20, bottom: 30 },
    xAxis: { type: 'value', name: '订单量' },
    yAxis: { type: 'category', data: d.map(r => r.country_cn) },
    series: [{ type: 'bar', barMaxWidth: 14,
      data: d.map(r => r.orders),
      itemStyle: { color: '#409EFF', borderRadius: [0, 4, 4, 0] } }],
  }
})

onMounted(async () => {
  try {
    const resp = await fetch('/geo/world.json')
    if (!resp.ok) throw new Error('世界地图文件加载失败')
    const geo = await resp.json()
    // 区域名统一改写为 hc-key,与数据名保持一致
    geo.features.forEach(f => {
      if (f.properties['hc-key']) {
        f.properties.name = f.properties['hc-key']
        geoKeys.value.add(f.properties['hc-key'])
      }
    })
    echarts.registerMap('world', geo)
    ;[countries.value, regions.value] = await Promise.all([getCountries(), getRegions()])
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" element-loading-text="正在加载世界地图与销售数据...">
    <el-alert v-if="error" type="error" :title="'加载失败:' + error"
              description="请刷新重试" show-icon :closable="false" style="margin-bottom:12px" />

    <el-card shadow="hover" class="row">
      <template #header>🗺️ 国家订单量热力地图
        <span class="sub">颜色越深订单越多 · 已标记国家为有销售市场(其余为无销售)</span>
        <el-tag v-if="!loading && !error" size="small" type="success" style="float:right">
          已标记 {{ Object.keys(byKey).length }} 国
        </el-tag>
      </template>
      <div class="map-scroll">
        <BaseChart v-if="!loading && !error" :option="mapOption" height="560px" />
        <el-skeleton v-else :rows="10" animated />
      </div>
      <div v-if="!loading && !error" class="legend-bar">
        <span>订单少</span>
        <div class="gradient"></div>
        <span>订单多</span>
        <span class="legend-note">订单最多:英国 {{ byKey['gb']?.orders ?? 0 }} 单</span>
      </div>
    </el-card>

    <el-row :gutter="12">
      <el-col :span="12"><el-card shadow="hover">
        <template #header>📍 国家订单量 Top 10
          <el-button size="small" style="float:right"
                     @click="downloadCsv('/export/olap',
                       { dimensions: 'customer.country', metrics: 'revenue,orders,qty', filters: '' },
                       '国家销售')">⬇️ 导出</el-button>
        </template>
        <BaseChart v-if="!loading" :option="topCountryOption" height="330px" />
      </el-card></el-col>
      <el-col :span="12"><el-card shadow="hover">
        <template #header>🌐 大洲销售额占比</template>
        <BaseChart v-if="!loading" :option="regionOption" height="330px" />
      </el-card></el-col>
    </el-row>
  </div>
</template>

<style scoped>
.row { margin-bottom: 12px; }
.sub { color: #909399; font-size: 12px; font-weight: normal; margin-left: 8px; }
.legend-bar { display: flex; align-items: center; gap: 8px;
              justify-content: center; padding-top: 4px; color: #606266; font-size: 12px;
              flex-wrap: wrap; }
.gradient { width: 220px; height: 10px; border-radius: 5px;
            background: linear-gradient(90deg, #d9ecff, #6cb2f5, #0b3d91); }
.legend-note { margin-left: 12px; color: #909399; }
.map-scroll { max-height: 580px; overflow-y: auto; }
</style>
