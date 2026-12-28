export const groups = [
  [
    '工作空间',
    [
      ['dashboard', '工作台'],
      ['projects', '项目管理'],
      ['datasets', '数据资产'],
    ],
  ],
  [
    '治理与分析',
    [
      ['quality', '质量治理'],
      ['versions', '版本管理'],
      ['experiments', '实验管理'],
      ['lineage', '数据血缘'],
      ['reviews', '实验复核'],
      ['ai', 'AI 智能助手'],
    ],
  ],
  [
    '平台',
    [
      ['system', '系统管理'],
      ['lab', '实验中心'],
      ['audit', '审计日志'],
    ],
  ],
]
export const pages = groups.flatMap(([group, links]) =>
  links.map(([id, title]) => ({ group, title, id, path: '/' + id })),
)
export const activePage = (path) => pages.find((p) => path.split('/')[1] === p.id)
