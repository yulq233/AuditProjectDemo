<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">审计轨迹</h2>
      <p class="page-subtitle">完整记录所有操作历史</p>
    </div>

    <!-- 统计概览 -->
    <el-row :gutter="16" class="stats-row" v-if="stats">
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-value">{{ stats.total_count }}</div>
          <div class="stat-label">总操作数</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-value">{{ Object.keys(stats.by_action || {}).length }}</div>
          <div class="stat-label">操作类型数</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-value">{{ Object.keys(stats.by_user || {}).length }}</div>
          <div class="stat-label">操作人数</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never" class="stat-card">
          <div class="stat-value">{{ Object.keys(stats.by_date || {}).length }}</div>
          <div class="stat-label">活跃天数</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="card-container">
      <template #header>
        <div class="card-header">
          <span class="card-title">操作日志</span>
          <el-button size="small" @click="handleExport" :loading="exporting">
            导出
          </el-button>
        </div>
      </template>

      <el-form :inline="true" class="filter-form">
        <el-form-item label="操作类型">
          <el-select v-model="filters.action" placeholder="全部" clearable style="width: 160px">
            <el-option-group
              v-for="group in actionGroups"
              :key="group.category"
              :label="group.category"
            >
              <el-option
                v-for="item in group.items"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-option-group>
          </el-select>
        </el-form-item>
        <el-form-item label="时间范围">
          <el-date-picker
            v-model="filters.dateRange"
            type="daterange"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>

      <el-table :data="trails" style="width: 100%" v-loading="loading">
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }">
            {{ formatDate(row.created_at, 'YYYY-MM-DD HH:mm:ss') }}
          </template>
        </el-table-column>
        <el-table-column prop="user_name" label="操作人" width="120">
          <template #default="{ row }">
            {{ row.user_name || row.user_id || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="action" label="操作类型" width="150">
          <template #default="{ row }">
            {{ getActionLabel(row.action) }}
          </template>
        </el-table-column>
        <el-table-column prop="target_type" label="对象类型" width="120" />
        <el-table-column prop="details" label="操作详情" min-width="200">
          <template #default="{ row }">
            <el-text truncated>{{ formatDetails(row.details) }}</el-text>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" width="150">
          <template #default="{ row }">
            {{ row.reason || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="result" label="结果" width="120">
          <template #default="{ row }">
            <el-tag :type="row.result?.includes('成功') ? 'success' : 'info'" size="small">
              {{ row.result || '-' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap" v-if="total > 0">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @current-change="loadTrail"
          @size-change="loadTrail"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { formatDate } from '@/utils/formatters'
import { auditTrailApi } from '@/api'

const loading = ref(false)
const exporting = ref(false)
const trails = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const stats = ref(null)
const actionTypes = ref([])

const filters = reactive({
  action: '',
  dateRange: null
})

const projectId = ref(localStorage.getItem('currentProjectId') || '')

// 将后端返回的动作列表按 category 分组
const actionGroups = computed(() => {
  const groups = {}
  for (const item of actionTypes.value) {
    if (!groups[item.category]) {
      groups[item.category] = { category: item.category, items: [] }
    }
    groups[item.category].items.push(item)
  }
  return Object.values(groups)
})

// 构建 label 映射表 action -> label
const actionLabelMap = computed(() => {
  const map = {}
  for (const item of actionTypes.value) {
    map[item.value] = item.label
  }
  return map
})

const getActionLabel = (action) => {
  return actionLabelMap.value[action] || action
}

const formatDetails = (details) => {
  if (!details) return '-'
  if (typeof details === 'string') {
    try {
      details = JSON.parse(details)
    } catch {
      return details
    }
  }
  const parts = []
  if (details.rule_name) parts.push(`规则:${details.rule_name}`)
  if (details.voucher_id) parts.push(`凭证:${details.voucher_id}`)
  if (details.file_name) parts.push(`文件:${details.file_name}`)
  if (details.analysis_type) parts.push(`分析:${details.analysis_type}`)
  if (details.sample_count) parts.push(`样本数:${details.sample_count}`)
  if (details.alert_count !== undefined) parts.push(`预警:${details.alert_count}`)
  if (parts.length === 0) parts.push(JSON.stringify(details))
  return parts.join(' | ')
}

const loadActions = async () => {
  try {
    const res = await auditTrailApi.getActions()
    actionTypes.value = res.items || []
  } catch (e) {
    console.error('加载操作类型失败', e)
    // 加载失败时使用静态列表兜底
    actionTypes.value = [
      { value: 'sample.created', label: '样本创建', category: '抽样' },
      { value: 'sample.reviewed', label: '样本复核', category: '抽样' },
      { value: 'voucher.imported', label: '凭证导入', category: '凭证' },
      { value: 'rule.executed', label: '规则执行', category: '规则' },
      { value: 'ai.analyzed', label: 'AI分析', category: 'AI' },
    ]
  }
}

const loadTrail = async () => {
  if (!projectId.value) return
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (filters.action) params.action = filters.action
    if (filters.dateRange) {
      params.start_date = filters.dateRange[0]
      params.end_date = filters.dateRange[1]
    }
    const res = await auditTrailApi.query(projectId.value, params)
    trails.value = res.items || []
    total.value = res.total || 0
  } catch (e) {
    console.error('加载审计轨迹失败', e)
    trails.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

const loadStats = async () => {
  if (!projectId.value) return
  try {
    const params = {}
    if (filters.dateRange) {
      params.start_date = filters.dateRange[0]
      params.end_date = filters.dateRange[1]
    }
    const res = await auditTrailApi.getStatistics(projectId.value, params)
    stats.value = res
  } catch (e) {
    console.error('加载统计失败', e)
  }
}

const handleSearch = () => {
  page.value = 1
  loadTrail()
  loadStats()
}

const handleReset = () => {
  filters.action = ''
  filters.dateRange = null
  page.value = 1
  loadTrail()
  loadStats()
}

const handleExport = async () => {
  if (!projectId.value) return
  exporting.value = true
  try {
    const params = {}
    if (filters.dateRange) {
      params.start_date = filters.dateRange[0]
      params.end_date = filters.dateRange[1]
    }
    const res = await auditTrailApi.export(projectId.value, params)
    const blob = new Blob([JSON.stringify(res, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `audit-trail-${projectId.value}-${Date.now()}.json`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    console.error('导出失败', e)
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  loadActions()
  loadTrail()
  loadStats()
})
</script>

<style lang="scss" scoped>
@import '@/styles/variables.scss';

.page-container {
  padding: 24px !important;
  max-width: none !important;
  margin: 0 !important;
}

.stats-row {
  margin-bottom: 16px;
}

.stat-card {
  text-align: center;
  :deep(.el-card__body) {
    padding: 16px;
  }
}

.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: var(--el-color-primary);
  line-height: 1.2;
}

.stat-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-top: 4px;
}

.filter-form {
  margin-bottom: $spacing-md;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

:deep(.el-table) {
  .el-table__body-wrapper {
    overflow-x: auto;
  }

  .el-table__cell .cell {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
}
</style>
