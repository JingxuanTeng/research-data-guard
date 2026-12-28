export const groups = [
  [
    '核心工作区',
    [
      ['projects', '项目与数据'],
      ['reviews', '实验复核'],
      ['ai', 'AI 助手'],
    ],
  ],
  [
    '平台与实验',
    [
      ['lab', '实验中心'],
      ['platform', '平台管理'],
    ],
  ],
]

export const pages = groups.flatMap(([group, links]) =>
  links.map(([id, title]) => ({ group, title, id, path: '/' + id })),
)

/** 将主路由及所有保留旧路由归并到 主导航的对应项 */
const ROUTE_TO_NAV = {
  projects: 'projects',
  datasets: 'projects',
  quality: 'projects',
  versions: 'projects',
  experiments: 'projects',
  lineage: 'projects',
  ai: 'ai',
  lab: 'lab',
  platform: 'platform',
  system: 'platform',
  audit: 'platform',
  dashboard: 'platform',
}

export const activePage = (path) => {
  const seg = (path || '').split('/')[1]
  const navId = ROUTE_TO_NAV[seg] || seg
  return pages.find((p) => p.id === navId)
}
