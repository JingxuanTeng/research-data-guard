import { computed, inject, onScopeDispose, provide, ref } from 'vue'

export const modules = [
  ['a', '视图', '视图的创建与更新', '修改视图中的一条记录，观察基表是否同步变化。', '查询 → 试写 → 验证并回滚'],
  ['b', '索引', '索引与查询效率', '比较同一次等值查询使用和跳过 HASH 索引时的执行计划。', '重新采样并比较两组查询'],
  [
    'c',
    '完整性',
    '数据完整性约束',
    '选择预设或手动输入数据，观察主键、唯一键和外键如何约束写入。所有试插都会回滚。',
    '依次运行三个实验表用例并回滚',
  ],
  [
    'd',
    '过程与触发器',
    '函数、过程与触发器',
    '查询质量分、对比版本，或验证触发器能否阻止修改已发布版本。',
    '调用只读函数、过程并验证触发器',
  ],
  [
    'e',
    '备份与恢复',
    '备份与恢复',
    '先创建备份，再选择恢复点。恢复会覆盖整库，必须手动确认。',
    '只检查备份文件与调度，不执行恢复',
  ],
  [
    'f',
    '存取控制',
    '权限的授予与回收',
    '先探测访问权限，再手动授权、回收，观察演示账号能否读取实验表。',
    '核对演示账号和 AI 账号的读取权限，不改授权',
  ],
  [
    'g',
    '并发控制',
    '并发事务与行锁',
    '观察两笔事务如何等待、重试，以及行锁如何避免丢失更新。',
    '运行三个场景，结束后复位实验表',
  ],
  [
    'h',
    '创新点',
    'AI 分析与账号保护',
    '试用示例问题，检查 AI 的读取范围和账号的口令存储方式。',
    '核验只读限制与口令统计，不发送 AI 请求',
  ],
].map(([id, name, title, goal, demo], i) => ({ id, name, title, goal, demo, no: String(i + 1).padStart(2, '0') }))

const key = Symbol('lab-book')

// 只保存操作摘要和参数化 SQL，不记录表数据、口令或用户填写的描述。
export function provideBook(userId) {
  const storageKey = 'rdg.lab.v1.' + userId
  const ephemeral = ref(false)
  const history = ref([])
  function sync() {
    if (ephemeral.value) return
    try {
      const rows = JSON.parse(localStorage.getItem(storageKey) || '[]')
      if (Array.isArray(rows)) history.value = rows.filter((r) => modules.some((m) => m.id === r?.id))
    } catch {
      ephemeral.value = true
    }
  }
  function onStorage(event) {
    if (event.key === storageKey) sync()
  }
  sync()
  window.addEventListener('storage', onStorage)
  onScopeDispose(() => window.removeEventListener('storage', onStorage))
  const stages = computed(() =>
    modules.map((m) => {
      const rows = history.value.filter((r) => r.id === m.id)
      return { ...m, rows, done: rows.some((r) => r.pass === true) }
    }),
  )
  const completed = computed(() => stages.value.filter((m) => m.done).length)
  function save(rows) {
    history.value = rows
    try {
      localStorage.setItem(storageKey, JSON.stringify(rows))
    } catch {
      ephemeral.value = true
    }
  }
  function record(id, label, summary, pass, data = {}) {
    const entry = {
      id,
      label,
      summary,
      pass,
      time: new Date().toLocaleString('zh-CN', { hour12: false }),
      sql: data.sql,
      duration: data.duration_ms,
    }
    // 每个模块独立保留最近 30 项，保留最近一次通过记录。
    sync()
    const earlier = history.value.filter((r) => r.id === id)
    const success = [entry, ...earlier].find((r) => r.pass === true)
    const items = [entry, ...earlier].slice(0, 30)
    if (success && !items.includes(success)) items[29] = success
    save([...items, ...history.value.filter((r) => r.id !== id)])
  }
  const running = ref(false)
  const action = ref('')
  provide(key, { record, running, action })
  return { history, stages, completed, ephemeral, running, action, clear: () => save([]) }
}

export function useLab(id) {
  const { record, running, action } = inject(key)
  let disposed = false
  onScopeDispose(() => {
    disposed = true
  })
  const log = (...args) => {
    if (!disposed) record(id, ...args)
  }
  // 每一步都等待真实响应；若失败或页面已离开，不再执行后续动作。
  async function play(steps) {
    if (running.value) return
    running.value = true
    try {
      for (const [i, [name, fn]] of steps.entries()) {
        if (disposed) break
        action.value = `${i + 1} / ${steps.length}　${name}`
        if (!(await fn())) break
        if (i + 1 < steps.length) await new Promise((resolve) => setTimeout(resolve, 650))
      }
    } finally {
      running.value = false
      action.value = ''
    }
  }
  return { log, play }
}

export function formatReport(stages, user) {
  const md = [
    '# 研数盾 · 数据库实验报告',
    '',
    `实验账号　${user}　｜　导出时间　${new Date().toLocaleString('zh-CN')}`,
    '',
    `已完成 ${stages.filter((m) => m.done).length} / ${stages.length} 项。每项至少一次验证通过即记为完成。`,
  ]
  for (const m of stages) {
    md.push('', `## ${m.no}　${m.title} · ${m.done ? '已完成' : m.rows.length ? '进行中' : '未开始'}`, '', m.goal)
    for (const r of [...m.rows].reverse()) {
      md.push(
        '',
        `### ${r.label} · ${r.pass === true ? '验证通过' : r.pass === false ? '未通过' : '操作记录'}`,
        '',
        r.time + (r.duration != null ? ` · ${r.duration} ms` : ''),
        '',
        r.summary,
      )
      if (r.sql) md.push('', '~~~sql', r.sql, '~~~')
    }
  }
  return md.join('\n')
}

export function exportReport(stages, user) {
  const url = URL.createObjectURL(new Blob(['\ufeff', formatReport(stages, user)], { type: 'text/markdown;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = '数据库实验报告-' + new Date().toISOString().slice(0, 10) + '.md'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
