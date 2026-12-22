<template>
  <router-view />
</template>

<style>
/* ============ 设计令牌:全站视觉事实源(清爽白大厂风) ============
 * 参照 Ant Design 5 色板;所有页面/组件一律消费这些变量,
 * 后续统一调整字体/颜色只改此处(对应 spec 4.2.1) */
:root {
  /* 颜色 */
  --color-bg: #f5f6f8;            /* 内容区背景(极浅灰,衬托白卡片) */
  --color-surface: #ffffff;       /* 卡片 / 侧边栏 */
  --color-primary: #1677ff;       /* 主色(选中 / 按钮 / 重点) */
  --color-primary-bg: #e8f1ff;    /* 主色浅底(菜单选中态背景) */
  --color-text: #1f2329;          /* 主文字 */
  --color-text-secondary: #8a919f;/* 次文字(辅助说明) */
  --color-border: #e5e6eb;        /* 边框线 */

  /* 字体阶梯(用户反馈后整体再 +1 档) */
  --font-size-body: 18px;         /* 页面正文 */
  --font-size-logo: 22px;         /* 侧边栏 Logo(Task 2 消费,复审 N1) */
  --font-size-menu: 20px;         /* 侧边栏菜单(Task 2 消费) */
  --font-size-table: 19px;        /* 表格内容(Task 3 消费) */
  --font-size-chart: 16px;        /* 图表内文字(Task 3 消费,修复 F-4) */
  --font-size-kpi: 32px;          /* KPI 卡片数值(Task 5 消费,修复 F-5) */
  --font-size-secondary: 15px;    /* 辅助说明 / 分组标签(修复 F-2) */

  /* 几何 */
  --radius-card: 8px;             /* 卡片圆角 */
  --shadow-card: 0 1px 2px rgba(0, 0, 0, 0.04); /* 轻阴影 */
  --gap-card: 16px;               /* 卡片间距(Task 5 消费,修复 F-5) */
  --gap-sm: 8px;                  /* 小间距(全局统一,Layout/QueryCenter 消费,复审 T4-N1) */
}

/* 表头底色与卡片标题字号(复审 T3 补齐:消除硬编码双事实源) */
:root {
  --color-table-header-bg: #f2f3f5;   /* 表格表头浅灰底(深于行底色,可辨识) */
  --font-size-card-title: 16px;       /* 卡片标题字号 */
}

/* Element Plus 主色切换:主色走令牌,派生色用 color-mix 表达派生关系,
 * 调整 --color-primary 时 hover/active/disabled 态自动跟随(修复 F-1)。
 * 注:--el-color-primary-rgb 为 "R, G, B" 字符串格式,color-mix 无法生成,
 * 且 EP 2.x 无任何组件消费该变量,故不覆盖。 */
:root {
  --el-color-primary: var(--color-primary);
  --el-color-primary-light-3: color-mix(in srgb, var(--color-primary) 70%, white);
  --el-color-primary-light-5: color-mix(in srgb, var(--color-primary) 50%, white);
  --el-color-primary-light-7: color-mix(in srgb, var(--color-primary) 30%, white);
  --el-color-primary-light-8: color-mix(in srgb, var(--color-primary) 20%, white);
  --el-color-primary-light-9: color-mix(in srgb, var(--color-primary) 10%, white);
  --el-color-primary-dark-2: color-mix(in srgb, var(--color-primary) 80%, black);
}

body {
  margin: 0;
  background: var(--color-bg);
  font-family: 'Microsoft YaHei', sans-serif;
  font-size: var(--font-size-body);
  color: var(--color-text);
}

/* 表格字号消费令牌(全局 19px,用户验收定案;Excel 风样式仅取数中心局部实现) */
.el-table {
  font-size: var(--font-size-table);
}
.el-table th {
  font-size: var(--font-size-table);
}
/* 卡片标题统一字号加粗(消费令牌) */
.el-card__header {
  font-size: var(--font-size-card-title);
  font-weight: 600;
}

/* 标签文字加深并加粗:小字号浅色标签在投影/截图上偏淡 */
.el-tag {
  font-size: 13px;
  font-weight: 600;
}
.el-tag--success { --el-tag-text-color: #2e7d32; }
.el-tag--warning { --el-tag-text-color: #b26a00; }
.el-tag--info { --el-tag-text-color: #4b5563; }

/* 卡片统一圆角与轻阴影(修复 F-3:子任务 1.2 遗漏的 el-card 应用)。
 * 圆角覆盖 EP 变量而非属性:避免与 EP 自身 .el-card 规则同特异性竞争
 * (胜负依赖 import 顺序,覆盖变量则无此隐患,修复复审 P2-2) */
:root {
  --el-card-border-radius: var(--radius-card);
}
.el-card {
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-card);
}
/* hover 态阴影:以 --shadow-card 为基的增强字面值(强度差 4 倍,保持视觉层级),
 * 避免与 EP 内置强阴影形成双重阴影源(复审 P2-1) */
.el-card.is-hover-shadow:hover,
.el-card.is-hover-shadow:focus {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}
</style>
