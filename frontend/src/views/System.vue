<template>
  <div>
    <div class="page-card">
      <div class="sys-header">
        <div>
          <h2>系统管理</h2>
          <p class="sys-sub">用户列表 · 四组量化实验记录 · 审计日志入口</p>
        </div>
        <div class="sys-toolbar">
          <el-button type="primary" @click="$router.push('/audit')">进入审计日志</el-button>
          <el-button @click="$router.push('/projects')">项目与权限矩阵</el-button>
        </div>
      </div>

      <el-alert
        type="info"
        show-icon
        :closable="false"
        title="系统管理员 admin 对所有项目操作全放行；普通账号按项目内角色（viewer < reviewer < editor < owner）校验，越权返回 403。"
      />
    </div>

    <div class="page-card">
      <div class="sys-block-head">
        <h3>用户列表</h3>
        <span class="sys-count">共 {{ users.length }} 个账号</span>
      </div>
      <el-table :data="users" v-loading="usersLoading" stripe>
        <el-table-column prop="user_id" label="用户ID" width="90" />
        <el-table-column prop="username" label="账号" width="140" />
        <el-table-column prop="display_name" label="显示名" width="140" />
        <el-table-column prop="role" label="系统角色" width="140">
          <template #default="{ row }">
            <el-tag :type="row.role === 'admin' ? 'danger' : 'info'" size="small">
              {{ row.role === 'admin' ? 'admin 管理员' : 'member 普通成员' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="240">
          <template #default="{ row }">
            {{ row.role === 'admin' ? '全放行，不受项目角色限制' : '按项目成员角色（viewer/reviewer/editor/owner）鉴权' }}
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!usersLoading && users.length === 0" description="暂无用户数据" :image-size="70" />
    </div>

    <div class="page-card">
      <div class="sys-block-head">
        <h3>四组量化实验记录</h3>
        <span class="sys-count">对应 experiments/01~04 的实跑脚本与结果记录</span>
      </div>
      <el-row :gutter="16">
        <el-col v-for="exp in experiments" :key="exp.id" :xs="24" :sm="12" :lg="12">
          <div class="sys-exp-card">
            <div class="sys-exp-head">
              <strong>{{ exp.title }}</strong>
              <el-tag :type="exp.tagType" size="small" effect="dark">{{ exp.status }}</el-tag>
            </div>
            <div class="sys-exp-purpose">{{ exp.purpose }}</div>
            <ul class="sys-exp-list">
              <li v-for="(line, idx) in exp.highlights" :key="idx">{{ line }}</li>
            </ul>
            <div class="sys-exp-path">脚本与记录：{{ exp.path }}</div>
          </div>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '../api'
import { ElMessage } from '../plugins/services'

const users = ref([])
const usersLoading = ref(false)

/**
 * 四组实验摘要（与 experiments/01~04 的「结果记录.md」保持一致，数字为实跑/记录值）。
 * 实验一待实跑项已如实标注，不渲染未实测数据。
 */
const experiments = [
  {
    id: '01',
    title: '实验一：索引性能优化',
    status: '预期参考（待实跑）',
    tagType: 'warning',
    purpose: '1w / 10w / 50w / 100w 四档规模 × 全表扫描 / 复合索引 / 覆盖索引，量化执行时间、扫描行数与执行计划。',
    highlights: [
      '方案：全表扫描（type=ALL） vs 复合索引 (version_id,status,severity) vs 覆盖索引 (label,is_valid)+Using index',
      '结果记录中 5.2「实跑结果」待有 DDL 权限账号执行 01_setup.sql / 02_benchmark.sql 后回填（当前为预期参考值）',
      '结论：复合索引把扫描范围收窄到命中区间，覆盖索引免回表（Extra=Using index），无 filesort/temporary',
    ],
    path: 'experiments/01_index_perf/',
  },
  {
    id: '02',
    title: '实验二：质量检测准确性',
    status: '四类实跑 + 八类预期',
    tagType: 'primary',
    purpose: '1000 样本注入已知异常（ground truth），量化八类规则的召回率、误报率、准确率与混淆矩阵。',
    highlights: [
      'baseline（四类）实跑：required / enum / format 召回率 1.0000、误报率 0.0000、准确率 1.0000',
      'unique 规则与 uk_sample_no 唯一约束冗余：重复样本 INSERT 阶段即被拦截，规则层无正样本（N/A）',
      'enhanced（八类，含 range / json_format / class_imbalance / referential_integrity）在 13 号脚本应用后预期召回 1.0000',
    ],
    path: 'experiments/02_quality_accuracy/',
  },
  {
    id: '03',
    title: '实验三：事务一致性与并发控制',
    status: '5 场景实跑通过',
    tagType: 'success',
    purpose: '验证并发与异常场景下的事务一致性（ACID）与数据库侧状态机保护。',
    highlights: [
      '并发发布同一版本：FOR UPDATE 行锁串行化，仅一个成功，二次发布被状态校验拦截',
      '中途异常回滚：第二次插入触发唯一约束 → 整事务 ROLLBACK，无半成品',
      '批量修复部分失败：uk_repair_issue 冲突导致整批回滚，issue 状态未部分修复',
      '发布后改原始样本：被 trg_sample_before_update SIGNAL 拦截（已发布/归档快照不可篡改）',
      '越权操作：DB 最小权限账号 + 应用层 RBAC 403（「需要 reviewer 及以上，当前为 editor」）',
    ],
    path: 'experiments/03_concurrency/',
  },
  {
    id: '04',
    title: '实验四：数据治理对 ML 效果影响',
    status: '实跑完成',
    tagType: 'success',
    purpose: 'iris（150 样本 × 4 特征 × 3 类）构造 V1.0 脏特征+错标签 / V1.1 清理特征 / V1.2 修复标签，随机森林与决策树同参同种子对比。',
    highlights: [
      'F1(macro)：RandomForest 0.6485 → 0.7569 → 0.8878（相对 V1.0 提升 +0.2393）',
      'F1(macro)：DecisionTree 0.5607 → 0.7045 → 0.9327（相对 V1.0 提升 +0.3720）',
      'Accuracy：RandomForest 0.6444 → 0.8889，DecisionTree 0.5556 → 0.9333',
      '结论：治理收益单调提升且标签修复贡献最大，训练耗时无明显增量（RF 约 132~149 ms、DT 约 1.1~1.6 ms）',
    ],
    path: 'experiments/04_ml_impact/',
  },
]

const fetchUsers = async () => {
  usersLoading.value = true
  try {
    const res = await api.get('/auth/users')
    users.value = res.data.data || []
  } catch (e) {
    users.value = []
    ElMessage.error(e.apiMessage || '加载用户列表失败')
  } finally {
    usersLoading.value = false
  }
}

onMounted(fetchUsers)
</script>

<style scoped>
.sys-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.sys-sub { color: var(--rdg-text-muted); font-size: 13px; margin: 6px 0 0; }
.sys-toolbar { display: flex; gap: 8px; }
.sys-block-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.sys-block-head h3 { margin: 0; font-size: 16px; color: var(--rdg-text); }
.sys-count { color: var(--rdg-text-muted); font-size: 13px; }
.sys-exp-card {
  background: var(--rdg-surface-muted);
  border: 1px solid var(--rdg-border);
  border-radius: var(--rdg-radius-md);
  padding: 16px 18px;
  margin-bottom: 16px;
  min-height: 176px;
}
.sys-exp-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; color: var(--rdg-text); }
.sys-exp-purpose { color: var(--rdg-text-secondary); font-size: 13px; line-height: 1.65; margin-bottom: 10px; }
.sys-exp-list { margin: 0 0 10px; padding-left: 18px; color: var(--rdg-text-secondary); font-size: 13px; line-height: 1.8; }
.sys-exp-path { color: var(--rdg-text-muted); font-size: 12px; font-family: var(--rdg-font-mono); }
</style>
