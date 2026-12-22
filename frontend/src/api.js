import axios from 'axios'

export const api = axios.create({ baseURL: '/api' })

export const getKpi = () => api.get('/kpi/overview').then(r => r.data)
export const getTrend = granularity => api.get('/sales/trend', { params: { granularity } }).then(r => r.data)
export const getTrendGrowth = () => api.get('/sales/trend-growth').then(r => r.data)
export const getCountries = () => api.get('/sales/by-country').then(r => r.data)
export const getRegions = () => api.get('/sales/by-region').then(r => r.data)
export const getTopProducts = top => api.get('/sales/top-products', { params: { top } }).then(r => r.data)
export const getHours = () => api.get('/sales/by-hour').then(r => r.data)
export const getAbc = () => api.get('/analysis/abc').then(r => r.data)
export const getRfm = () => api.get('/analysis/rfm').then(r => r.data)
export const getQuality = () => api.get('/meta/quality').then(r => r.data)
export const getInsight = () => api.get('/ai/insight').then(r => r.data)
export const askAi = question => api.post('/ai/query', { question }).then(r => r.data)

// 通用多维聚合:dimensions=['time.month'], metrics=['revenue'],
// filters=['time.year=2011'], start/end 为可选日期范围 'YYYY-MM-DD'
export const olapQuery = (dimensions, metrics, filters = [], start = null, end = null) =>
  api.get('/olap/query', {
    params: {
      dimensions: dimensions.join(','), metrics: metrics.join(','),
      filters: filters.join(','), start, end,
    },
  }).then(r => r.data)

// 通用 CSV 下载(触发浏览器保存)
export const downloadCsv = async (path, params = {}, name = '导出数据') => {
  const r = await api.get(path, { params, responseType: 'blob' })
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = `${name}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

// Excel 下载(取数中心全量导出)
export const downloadXlsx = async (path, params = {}, name = '取数结果') => {
  const r = await api.get(path, { params: { ...params, format: 'xlsx' }, responseType: 'blob' })
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = `${name}.xlsx`
  a.click()
  URL.revokeObjectURL(url)
}
