<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { askAi, getInsight } from '../api'
import BaseChart from '../components/BaseChart.vue'

const insight = ref(null)
const insightError = ref(false)
const input = ref('')
const loading = ref(false)
const messages = ref([])

const examples = ['各国家的销售额如何?', '2011 年销售趋势', '各大洲的销售额', '各季度销售走势', '英国市场表现如何']

// 将 AI 返回的数据渲染成图表配置(支持多级维度,如 年份+月份)
const METRIC_NAMES = ['销售额', '订单量', '销量', '客单价']
function chartOptionOf(m) {
  const row = m.data[0] || {}
  const dimKeys = Object.keys(row).filter(k => !METRIC_NAMES.includes(k))
  const metricKey = Object.keys(row).find(k => METRIC_NAMES.includes(k))
  const d = m.data.slice(0, 15)
  const labelOf = r => dimKeys.map(k => r[k]).join(' ')
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 110, right: 40, top: 20, bottom: 30 },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', inverse: true, data: d.map(labelOf) },
    series: [{ type: 'bar', barMaxWidth: 14,
      data: d.map(r => r[metricKey]),
      itemStyle: { color: '#409EFF', borderRadius: [0, 4, 4, 0] } }],
  }
}

async function refreshInsight() {
  try {
    insight.value = await getInsight()
    insightError.value = false
  } catch {
    insightError.value = true
    ElMessage.error('洞察加载失败,请检查后端服务')
  }
}

async function send(text) {
  const q = (text ?? input.value).trim()
  if (!q || loading.value) return
  input.value = ''
  loading.value = true
  try {
    const r = await askAi(q)
    messages.value.push({ role: 'ai', text: r.answer, data: r.data, mode: r.mode })
  } catch {
    messages.value.push({ role: 'ai', text: '查询失败,请稍后重试', data: [] })
  } finally {
    loading.value = false
  }
}

onMounted(refreshInsight)
</script>

<template>
  <div>
    <el-card v-if="insight || insightError" shadow="hover" class="insight">
      <template #header>🤖 智能洞察
        <el-tag size="small" type="info">规则引擎 · 无外部依赖</el-tag>
        <el-button size="small" style="float:right" @click="refreshInsight">重新生成</el-button>
      </template>
      <p v-if="insight" class="insight-text">{{ insight.text }}</p>
      <el-empty v-else description="洞察加载失败,点击重新生成重试" :image-size="60" />
    </el-card>

    <el-card shadow="hover">
      <template #header>💬 自然语言问数
        <span class="tip">关键词规则匹配 → 受控查询参数 → 白名单校验 → 多维聚合</span>
      </template>

      <div class="chat-box">
        <div v-if="!messages.length" class="hint">
          <div>👋 试试问我:</div>
          <el-tag v-for="e in examples" :key="e" class="example-tag"
                  style="cursor:pointer" @click="send(e)">{{ e }}</el-tag>
        </div>

        <div v-for="(m, i) in messages" :key="i" class="msg">
          <div class="msg-head">
            <span>🤖 规则引擎解析</span>
          </div>
          <div class="msg-text">{{ m.text }}</div>
          <BaseChart v-if="m.data && m.data.length" :option="chartOptionOf(m)" height="260px" />
        </div>
      </div>

      <div class="input-row">
        <el-input v-model="input" size="large" placeholder="如:各国家的销售额如何"
                  @keyup.enter="send()" />
        <el-button type="primary" size="large" :loading="loading" @click="send()">提问</el-button>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.insight { margin-bottom: 12px; }
.insight-text { margin: 0; line-height: 1.8; }
.tip { color: #909399; font-size: 12px; font-weight: normal; margin-left: 8px; }
.chat-box { min-height: 320px; }
.hint { color: #909399; line-height: 2.2; }
.example-tag { margin: 4px 8px 0 0; }
.msg { background: #f4f7fb; border-radius: 8px; padding: 12px; margin: 10px 0; }
.msg-head { color: #606266; font-size: 13px; margin-bottom: 6px; }
.msg-text { margin-bottom: 8px; }
.input-row { display: flex; gap: 10px; margin-top: 12px; }
</style>
