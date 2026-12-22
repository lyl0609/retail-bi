<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import MetricGlossary from '../components/MetricGlossary.vue'

const glossaryVisible = ref(false)

const route = useRoute()

// 侧边栏分组:取数中心为主入口;旧可视化页面统一收进可展开的"预设看板"组(后续再细改)
// 纯文字菜单(无 emoji 图标),清爽白风格
const groups = [
  { title: '分析', items: [
    { path: '/query', name: '取数中心' },
    { path: '/boards', name: '预设看板',
      children: [
        { path: '/dashboard', name: '仪表盘' },
        { path: '/sales', name: '销售概览' },
        { path: '/product', name: '商品概览' },
        { path: '/customer', name: '客户概览' },
        { path: '/order', name: '订单概览' },
        { path: '/geo', name: '地域分析' },
        { path: '/deep', name: '深入分析' },
      ] },
  ]},
  { title: '智能应用', items: [
    { path: '/ai', name: '查询助手' },
  ]},
]

const allItems = computed(() =>
  groups.flatMap(g => g.items.flatMap(i => i.children || [i])))
const currentMenuName = computed(() =>
  allItems.value.find(m => m.path === route.path)?.name || '')
</script>

<template>
  <el-container class="layout">
    <el-aside width="260px" class="aside">
      <div class="logo">零售销售 BI</div>
      <div class="logo-sub">多维数据模型 · UCI Online Retail</div>

      <!-- 不传 background-color:EP 默认 --el-menu-bg-color 即白色(与令牌一致),
           且该 prop 会被 EP 内部 TinyColor shade(20) 计算 hover 色,
           传 var() 字符串会解析失败生成黑色 hover 背景(复审 F1)。
           active 色不传:EP 默认链路 --el-menu-active-color →
           --el-color-primary → --color-primary 自动跟随令牌 -->
      <el-menu router :default-active="route.path" class="menu"
               :text-color="'var(--color-text)'">
        <template v-for="g in groups" :key="g.title">
          <div class="group-title">{{ g.title }}</div>
          <template v-for="m in g.items" :key="m.path">
            <!-- 预设看板组:可展开,组内为具体功能页(后续可追加) -->
            <el-sub-menu v-if="m.children" :index="m.path">
              <template #title>
                <span class="menu-name">{{ m.name }}</span>
              </template>
              <el-menu-item v-for="c in m.children" :key="c.path" :index="c.path">
                <span class="sub-name">{{ c.name }}</span>
              </el-menu-item>
            </el-sub-menu>
            <!-- 单页菜单 -->
            <el-menu-item v-else :index="m.path">
              <span class="menu-name">{{ m.name }}</span>
            </el-menu-item>
          </template>
        </template>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <el-breadcrumb separator="/">
          <el-breadcrumb-item>工作台</el-breadcrumb-item>
          <el-breadcrumb-item v-if="currentMenuName">{{ currentMenuName }}</el-breadcrumb-item>
        </el-breadcrumb>
        <div class="header-right">
          <el-tag size="small" type="success">数据:2010-12 ~ 2011-12</el-tag>
          <el-tag size="small">UCI Online Retail</el-tag>
          <el-tag size="small" type="warning">金额单位:英镑 £</el-tag>
          <el-button size="small" type="primary" plain @click="glossaryVisible = true">
            指标口径
          </el-button>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>

    <MetricGlossary v-model="glossaryVisible" />
  </el-container>
</template>

<style scoped>
.layout { height: 100vh; }

/* ---- 侧边栏(清爽白):纯文字菜单 ---- */
.aside {
  background: var(--color-surface);
  border-right: 1px solid var(--color-border);
  overflow-x: hidden;
  /* 局部布局变量:只管理布局节奏,颜色/字号一律消费全局令牌 */
  --pad-x: 12px;              /* 菜单两侧留白(一致) */
  --item-h: 48px;             /* 一级菜单高度(点击区域足够大) */
  --sub-h: 42px;              /* 子菜单高度 */
  --item-gap: 4px;            /* 组内项间距(紧) */
  --group-gap: 16px;          /* 组间间距(松,> 组内) */
}

.logo { color: var(--color-text); font-size: var(--font-size-logo);
        font-weight: 700; padding: 20px 20px 4px; }
.logo-sub { color: var(--color-text-secondary); font-size: var(--font-size-secondary);
            padding: 0 20px 14px; }

.menu { border-right: none; }

/* 分组标题:组间留白大于组内,保证分组层级一眼可辨 */
.group-title {
  padding: var(--group-gap) calc(var(--pad-x) + var(--gap-sm)) 6px;
  font-size: var(--font-size-secondary);
  color: var(--color-text-secondary);
  letter-spacing: 1px;
}

/* 一级菜单与子菜单分两段控制,便于各自独立调整点击区域 */
:deep(.el-menu-item),
:deep(.el-sub-menu__title) {
  height: var(--item-h);
  line-height: var(--item-h);
  margin: var(--item-gap) var(--pad-x);
  border-radius: var(--radius-card);
  transition: background .15s;
}
:deep(.el-menu-item:hover),
:deep(.el-sub-menu__title:hover) {
  background: var(--color-bg);
}
/* 选中态:浅蓝底 + 主色字(清爽风);显式声明 hover 组合,
 * 避免与上方 hover 规则同特异性、靠源码顺序取胜(修复 T2-F12) */
:deep(.el-menu-item.is-active) {
  background: var(--color-primary-bg);
  color: var(--color-primary);
}
:deep(.el-menu-item.is-active:hover) {
  background: var(--color-primary-bg);
}

.menu-name { font-size: var(--font-size-menu); }

/* 展开组(预设看板):组间比组内更松;子项缩进覆盖 EP 变量,
 * 避免针对属性的 !important 与 EP 高特异性规则对抗(修复 T2-F4) */
:deep(.el-sub-menu) { margin-bottom: var(--gap-sm); }
:deep(.el-sub-menu .el-menu-item) {
  --el-menu-level-padding: calc(var(--pad-x) + 10px);
  height: var(--sub-h);
  line-height: var(--sub-h);
  font-size: calc(var(--font-size-menu) - 2px);
  margin: 2px var(--pad-x);
}
.sub-name { font-size: calc(var(--font-size-menu) - 2px); }

.header { background: var(--color-surface); display: flex; align-items: center;
          justify-content: space-between; box-shadow: var(--shadow-card); }
.header-right { display: flex; gap: var(--gap-sm); }
.main { background: var(--color-bg); }
</style>
