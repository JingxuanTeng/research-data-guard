/**
 * ECharts 按需引入模块。
 *
 * 只注册项目实际用到的图表与组件，避免 `import * as echarts from 'echarts'`
 * 把全部图表类型（map/gl/graph3D 等）打进产物：
 * - 图表：柱状图（质检看板、实验对比、质量报告版本对比）、折线图（指标趋势/工作台总分趋势）、
 *   关系图（版本血缘追踪）、雷达图（质量体检八类规则）、饼图（占比/环形总分）、
 *   仪表盘（质量体检总分 gauge）
 * - 组件：标题、提示框、图例、直角坐标系网格、坐标轴指示器（tooltip 的 axisPointer）
 * - 渲染器：Canvas
 *
 * 若后续新增图表能力（如 `markLine` 之外的 `dataZoom`、`toolbox`），
 * 必须把对应模块补进下方 `echarts.use([...])`，否则运行时会报
 * "Component xxx is used but not imported"。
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

export default echarts
