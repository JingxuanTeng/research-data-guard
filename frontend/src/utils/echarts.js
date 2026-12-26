/**
 * ECharts 按需引入模块与统一科研视觉色板。
 */
import * as echarts from 'echarts/core'
import { BarChart, LineChart, GraphChart, RadarChart, PieChart, GaugeChart } from 'echarts/charts'
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
  AxisPointerComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { currentTheme } from './theme'

echarts.use([
  BarChart,
  LineChart,
  GraphChart,
  RadarChart,
  PieChart,
  GaugeChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
  AxisPointerComponent,
  CanvasRenderer,
])

export function getChartTokens() {
  const isDark = currentTheme.value === 'dark'
  return {
    isDark,
    text: isDark ? '#e2e8f0' : '#0f172a',
    muted: isDark ? '#94a3b8' : '#5b6d84',
    axisLine: isDark ? '#334155' : '#cbd5e1',
    splitLine: isDark ? 'rgba(148, 163, 184, 0.14)' : 'rgba(15, 23, 42, 0.08)',
    trackBg: isDark ? '#1e293b' : '#e2e8f0',
    radarSplit: isDark ? ['#16243d', '#111c30'] : ['#f4f8fc', '#ffffff'],
    tooltipBg: isDark ? '#0f172a' : '#0f172a',
    tooltipBorder: isDark ? '#334155' : '#1e293b',
    tooltipText: '#f8fafc',
    primary: isDark ? '#2dd4bf' : '#0f766e',
    primaryArea: isDark ? 'rgba(45, 212, 191, 0.18)' : 'rgba(15, 118, 110, 0.14)',
    cobalt: isDark ? '#60a5fa' : '#2563eb',
    amber: isDark ? '#fbbf24' : '#d97706',
    danger: isDark ? '#fb7185' : '#dc2626',
    success: isDark ? '#34d399' : '#059669',
    palette: isDark
      ? ['#2dd4bf', '#60a5fa', '#fbbf24', '#fb7185', '#a78bfa', '#34d399']
      : ['#0f766e', '#2563eb', '#d97706', '#e11d48', '#4f46e5', '#059669'],
  }
}

export default echarts
