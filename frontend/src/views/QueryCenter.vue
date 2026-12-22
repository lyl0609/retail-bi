<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { olapQuery, getCountries, downloadXlsx } from '../api'

// ---------- 可选字段清单(梳理自数仓全部可查询字段)----------
const DIM_FIELDS = [
  { key: 'time.year', label: '年份' },
  { key: 'time.quarter', label: '季度' },
  { key: 'time.month', label: '月份' },
  { key: 'customer.country', label: '国家' },
  { key: 'country.region', label: '大洲' },
  { key: 'product.item', label: '商品' },
]
const METRIC_FIELDS = [
  { key: 'revenue', label: '销售额(£)' },
  { key: 'orders', label: '订单量' },
  { key: 'qty', label: '销量(件)' },
  { key: 'avg_order_value', label: '客单价(£)' },
  { key: 'avg_unit_price', label: '件均价(£)' },
]

// ---------- 筛选条件 ----------
const DATA_MIN = new Date('2010-12-01')
const DATA_MAX = new Date('2011-12-09')
const quickYear = ref(0)
const dateRange = ref(null)
const countryFilter = ref('') // '' = 全部国家
const countryOptions = ref([])

// ---------- 字段选择与结果 ----------
const dims = ref(['time.month'])
const mets = ref(['revenue'])
const rows = ref([])
const loading = ref(false)
const queried = ref(false)

const disabledDate = d => d < DATA_MIN || d > DATA_MAX

const total = computed(() => rows.value.length)
const preview = computed(() => rows.value.slice(0, 20))

// 表格合并单元格:与导出 Excel 规则一致(前 N-1 个维度列合并连续相同值)
function spanMethod({ rowIndex, columnIndex }) {
  const dimCount = dims.value.length
  if (dimCount <= 1 || columnIndex >= dimCount - 1) return [1, 1]
  const data = preview.value
  const colKey = Object.keys(data[rowIndex] || {})[columnIndex]
  const val = data[rowIndex][colKey]
  let start = rowIndex
  while (start > 0 && data[start - 1][colKey] === val) start--
  let count = 1
  while (start + count < data.length && data[start + count][colKey] === val) count++
  if (rowIndex === start) return [count, 1]
  return [0, 0]
}

// 导出文件名:按时间范围自动生成
const fileName = computed(() => {
  const [s, e] = dateRange.value || []
  if (!s) return '2010-2011年数据'
  const [sy, sm] = s.split('-').map(Number)
  const [ey, em] = e.split('-').map(Number)
  if (sy === ey) return sm === em ? `${sy}年${sm}月数据` : `${sy}年${sm}-${em}月数据`
  return `${sy}-${ey}年数据`
})

function setQuick(year) {
  quickYear.value = year
  if (!year) dateRange.value = null
  else if (year === 2010) dateRange.value = ['2010-12-01', '2010-12-31']
  else dateRange.value = ['2011-01-01', '2011-12-09']
}
function onRangeChange() { quickYear.value = 0 }

async function doQuery() {
  if (!mets.value.length) {
    ElMessage.warning('请至少选择一个指标')
    return
  }
  loading.value = true
  try {
    const [start, end] = dateRange.value || [null, null]
    const filters = countryFilter.value ? [`customer.country=${countryFilter.value}`] : []
    rows.value = await olapQuery(dims.value, mets.value, filters, start, end)
    queried.value = true
    ElMessage.success(`查询到 ${rows.value.length} 条记录`)
  } catch (e) {
    ElMessage.error('查询失败:' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

function doExport() {
  const [start, end] = dateRange.value || [null, null]
  const filters = countryFilter.value ? [`customer.country=${countryFilter.value}`] : []
  downloadXlsx('/export/olap', {
    dimensions: dims.value.join(','), metrics: mets.value.join(','),
    filters: filters.join(','), start, end,
  }, fileName.value)
}

// ---------- 条件保存(localStorage)----------
const savedQueries = ref([])
const SAVE_KEY = 'query-center-saved'

function loadSaved() {
  try { savedQueries.value = JSON.parse(localStorage.getItem(SAVE_KEY) || '[]') }
  catch { savedQueries.value = [] }
}
function saveQuery() {
  ElMessageBox.prompt('给这次取数条件起个名字', '保存条件', {
    confirmButtonText: '保存', cancelButtonText: '取消',
  }).then(({ value }) => {
    const name = (value || '').trim()
    if (!name) return
    const snapshot = {
      name, dims: [...dims.value], mets: [...mets.value],
      countryFilter: countryFilter.value,
      quickYear: quickYear.value, dateRange: dateRange.value ? [...dateRange.value] : null,
    }
    savedQueries.value = savedQueries.value.filter(s => s.name !== name)
    savedQueries.value.unshift(snapshot)
    localStorage.setItem(SAVE_KEY, JSON.stringify(savedQueries.value))
    ElMessage.success('已保存')
  }).catch(() => {})
}
function applySaved(s) {
  dims.value = [...s.dims]
  mets.value = [...s.mets]
  countryFilter.value = s.countryFilter
  quickYear.value = s.quickYear
  dateRange.value = s.dateRange ? [...s.dateRange] : null
  ElMessage.success(`已恢复「${s.name}」`)
}
function removeSaved(s) {
  savedQueries.value = savedQueries.value.filter(x => x.name !== s.name)
  localStorage.setItem(SAVE_KEY, JSON.stringify(savedQueries.value))
}

onMounted(async () => {
  loadSaved()
  try { countryOptions.value = await getCountries() } catch { /* 国家列表失败不阻塞 */ }
})
</script>

<template>
  <div class="query-center">
    <!-- 筛选条件区 -->
    <el-card shadow="hover" class="block">
      <template #header>🔍 筛选条件</template>
      <div class="filters">
        <span class="flabel">时间:</span>
        <el-radio-group v-model="quickYear" @change="setQuick">
          <el-radio-button :value="0">全部</el-radio-button>
          <el-radio-button :value="2010">2010 年</el-radio-button>
          <el-radio-button :value="2011">2011 年</el-radio-button>
        </el-radio-group>
        <el-date-picker v-model="dateRange" type="daterange"
          value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期"
          :disabled-date="disabledDate" @change="onRangeChange" />
        <span class="flabel">国家:</span>
        <el-select v-model="countryFilter" clearable placeholder="全部国家" style="width:160px">
          <el-option v-for="c in countryOptions" :key="c.country"
            :label="c.country_cn" :value="c.country_cn" />
        </el-select>
      </div>
    </el-card>

    <!-- 选列区 -->
    <el-card shadow="hover" class="block">
      <template #header>📐 选择列(点击勾选)
        <div style="float:right">
          <el-button size="small" @click="saveQuery">💾 保存条件</el-button>
          <el-dropdown style="margin-left: var(--gap-sm)" trigger="click">
            <el-button size="small">📂 我的取数 ▾</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-for="s in savedQueries" :key="s.name" @click="applySaved(s)">
                  {{ s.name }}
                  <el-icon style="float:right;margin-left: var(--gap-sm)" @click.stop="removeSaved(s)">✕</el-icon>
                </el-dropdown-item>
                <el-dropdown-item v-if="!savedQueries.length" disabled>暂无保存</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </template>
      <div class="field-panel">
        <div class="field-group">
          <div class="field-title">维度(怎么分组)</div>
          <el-checkbox-group v-model="dims">
            <el-checkbox v-for="f in DIM_FIELDS" :key="f.key" :value="f.key">{{ f.label }}</el-checkbox>
          </el-checkbox-group>
        </div>
        <div class="field-group">
          <div class="field-title">指标(看什么数值)</div>
          <el-checkbox-group v-model="mets">
            <el-checkbox v-for="f in METRIC_FIELDS" :key="f.key" :value="f.key">{{ f.label }}</el-checkbox>
          </el-checkbox-group>
        </div>
        <div class="query-actions">
          <el-button type="primary" :loading="loading" @click="doQuery">🔎 查询</el-button>
          <el-button type="success" :disabled="!queried || !total" @click="doExport">
            ⬇ 导出 Excel
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- 结果预览区 -->
    <el-card shadow="hover" class="block">
      <template #header>📋 结果预览
        <span v-if="queried" class="tip">共 {{ total.toLocaleString() }} 条记录,预览前 20 条;导出可获完整数据</span>
        <span v-else class="tip">勾选字段后点击「查询」</span>
      </template>
      <el-table :data="preview" size="small" stripe border max-height="420"
                :span-method="spanMethod" empty-text="暂无数据">
        <el-table-column v-for="col in Object.keys(preview[0] || {})" :key="col"
          :prop="col" :label="col" min-width="120" show-overflow-tooltip />
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
/* 取数中心整体字号加大:覆盖 EP 组件基准字号(默认 14px),
 * 年份按钮/复选框/日期选择/下拉/查询按钮等全部跟随(用户 2026-12-16 验收要求) */
.query-center {
  --el-font-size-base: 17px;
}
/* Excel 风表格(仅取数中心):细线全格线+浅灰表头+文字居中,
 * 通过 EP 变量覆盖实现,与设计令牌保持一致 */
:deep(.el-table) {
  --el-table-border-color: var(--color-border);
  --el-table-header-bg-color: var(--color-table-header-bg);
  --el-table-header-text-color: var(--color-text);
}
:deep(.el-table th.el-table__cell) {
  font-weight: 600;
  text-align: center;
}
:deep(.el-table td.el-table__cell) {
  text-align: center;
}
.block { margin-bottom: 12px; }
.filters { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.flabel { font-weight: 600; color: var(--color-text); }
/* 选列面板:维度 | 指标 | 按钮 三段居中,段间以竖分割线分隔(F3)。
 * 段间距 24px = 1.5× 卡片间距——1366 宽度下三段不换行的最大安全取值(复审 T4);
 * 组拉伸等高,保证分割线贯穿整行(而非随内容高度的短线段) */
.field-panel {
  --panel-gap: calc(var(--gap-card) * 1.5);
  display: flex;
  gap: var(--panel-gap);
  align-items: stretch;
  /* 三段均匀占满整行(两端与段间留白相等),消除居中时两侧大片空白 */
  justify-content: space-evenly;
  /* wrap 为孤线的结构防线:其阈值(~979px 视口)恒低于降级断点 1120,
   * 横向模式下永不触发;若未来增宽按钮区,需同步复核此不变量(复审 T4) */
  flex-wrap: wrap;
}
.field-group {
  min-width: 200px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.field-group + .field-group {
  border-left: 1px solid var(--color-border);
  padding-left: var(--panel-gap);
}
.field-title {
  font-weight: 600;
  margin-bottom: var(--gap-sm);
  color: var(--color-text);
  text-align: center; /* 标题在组内居中 */
}
/* 选项从左到右均匀排满组宽 */
:deep(.el-checkbox-group) {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-evenly;
  width: 100%;
}
.query-actions {
  display: flex;
  /* flex:none 令收缩全部由两个勾选组承担,按钮区在任何宽度下不折行(复审 T4-健壮性 F1) */
  flex: none;
  gap: var(--gap-sm);
  align-items: center;
  justify-content: center; /* 按钮在组内居中 */
  border-left: 1px solid var(--color-border);
  padding-left: var(--panel-gap);
}
/* 窄屏降级(1024 投影/浏览器缩放):改纵向排列并去掉段间竖线,
 * 避免换行项左缘出现无分隔对象的"孤线"(复审 T4-F1)。
 * 断点按内容区推算:视口 1120 ≈ 侧栏 260 + 主区/卡片留白 80 + 三段最小宽 780,
 * 保证 1366 主窗口下横向三段布局生效(复审 T4 性能维度) */
@media (max-width: 1120px) {
  .field-panel { flex-direction: column; gap: var(--gap-card); }
  .field-group + .field-group,
  .query-actions { border-left: none; padding-left: 0; }
}
.tip { color: var(--color-text-secondary); font-size: var(--font-size-secondary);
       font-weight: normal; margin-left: var(--gap-sm); }
</style>
