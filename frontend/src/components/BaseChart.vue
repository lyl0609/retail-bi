<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '300px' },
})
const el = ref(null)
let chart = null
const onResize = () => chart && chart.resize()

onMounted(() => {
  chart = echarts.init(el.value)
  // 默认放大图表字体,页面 option 可覆盖
  chart.setOption({ textStyle: { fontSize: 13, color: '#333' }, ...props.option })
  window.addEventListener('resize', onResize)
})
watch(() => props.option, o => { o && chart && chart.setOption(o) }, { deep: true })
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>

<template>
  <div ref="el" :style="{ height }"></div>
</template>
