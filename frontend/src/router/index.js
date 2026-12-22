import { createRouter, createWebHistory } from 'vue-router'
import Layout from '../layout/Layout.vue'

const routes = [
  {
    path: '/',
    component: Layout,
    redirect: '/query',
    children: [
      { path: 'dashboard', name: '仪表盘', meta: { icon: '🏠' }, component: () => import('../views/Dashboard.vue') },
      { path: 'query', name: '取数中心', meta: { icon: '📥' }, component: () => import('../views/QueryCenter.vue') },
      { path: 'sales', name: '销售分析', meta: { icon: '📈' }, component: () => import('../views/SalesAnalysis.vue') },
      { path: 'product', name: '商品分析', meta: { icon: '📦' }, component: () => import('../views/ProductAnalysis.vue') },
      { path: 'customer', name: '客户分析', meta: { icon: '👥' }, component: () => import('../views/CustomerAnalysis.vue') },
      { path: 'order', name: '订单分析', meta: { icon: '🧾' }, component: () => import('../views/OrderAnalysis.vue') },
      { path: 'geo', name: '地域分析', meta: { icon: '🗺️' }, component: () => import('../views/GeoAnalysis.vue') },
      { path: 'deep', name: '深入分析', meta: { icon: '🔬' }, component: () => import('../views/DeepAnalysis.vue') },
      { path: 'ai', name: '查询助手', meta: { icon: '🤖' }, component: () => import('../views/AiAssistant.vue') },
    ],
  },
  // 未匹配路径统一回到仪表盘,避免空白页
  { path: '/:pathMatch(.*)*', redirect: '/query' },
]

export default createRouter({ history: createWebHistory(), routes })
