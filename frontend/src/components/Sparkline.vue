<script setup>
import { computed } from 'vue'

const props = defineProps({
  values: { type: Array, required: true },
  color: { type: String, default: '#409EFF' },
})

// 归一化折线点(手绘 SVG,零依赖,数据量 ≤ 25 点开销可忽略)
const points = computed(() => {
  const vals = props.values
  if (!vals.length) return ''
  const max = Math.max(...vals)
  const min = Math.min(...vals)
  const range = max - min || 1
  const w = 100
  const h = 28
  const step = (vals.length - 1) || 1
  return vals.map((v, i) => {
    const x = (i / step) * w
    const y = h - ((v - min) / range) * (h - 4) - 2
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
})
</script>

<template>
  <svg viewBox="0 0 100 28" class="sparkline" preserveAspectRatio="none">
    <polyline :points="points" fill="none" :stroke="color"
              stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
  </svg>
</template>

<style scoped>
.sparkline { width: 70%; height: 38px; display: block; margin: 6px auto 0; }
</style>
