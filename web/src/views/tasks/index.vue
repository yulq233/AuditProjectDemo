<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">任务管理</h2>
      <el-button type="primary" @click="showAssignDialog = true">
        <el-icon><Plus /></el-icon>
        分派任务
      </el-button>
    </div>

    <el-card class="card-container">
      <el-table :data="tasks" style="width: 100%" v-loading="loading">
        <el-table-column prop="title" label="任务名称" min-width="200" />
        <el-table-column prop="assignee_name" label="负责人" width="120" />
        <el-table-column prop="priority" label="优先级" width="100">
          <template #default="{ row }">
            <span :class="['status-tag', row.priority === 'high' ? 'blocked' : row.priority]">
              {{ getPriorityLabel(row.priority) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="deadline" label="截止时间" width="180">
          <template #default="{ row }">
            {{ row.deadline ? formatDate(row.deadline) : '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <span :class="['status-tag', row.status]">
              {{ getTaskStatusLabel(row.status) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="120">
          <template #default="{ row }">
            <el-progress :percentage="row.progress || 0" :stroke-width="8" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="viewTask(row)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="showAssignDialog" title="分派任务" width="500px">
      <el-form :model="taskForm" label-width="100px">
        <el-form-item label="任务名称">
          <el-input v-model="taskForm.title" />
        </el-form-item>
        <el-form-item label="负责人">
          <el-select v-model="taskForm.assignee" style="width: 100%">
            <el-option label="张三" value="1" />
            <el-option label="李四" value="2" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-radio-group v-model="taskForm.priority">
            <el-radio label="high">高</el-radio>
            <el-radio label="medium">中</el-radio>
            <el-radio label="low">低</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="截止时间">
          <el-date-picker v-model="taskForm.deadline" type="datetime" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAssignDialog = false">取消</el-button>
        <el-button type="primary" @click="assignTask">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { formatDate } from '@/utils/formatters'
import { taskApi } from '@/api'

const router = useRouter()
const loading = ref(false)
const tasks = ref([])
const showAssignDialog = ref(false)
const projectId = ref(localStorage.getItem('currentProjectId') || '')

const taskForm = reactive({
  title: '',
  assignee: '',
  priority: 'medium',
  deadline: null
})

const getPriorityLabel = (p) => ({ high: '高', medium: '中', low: '低' }[p] || p)

const getTaskStatusLabel = (s) => {
  const map = {
    pending: '待处理', in_progress: '进行中', review: '待复核',
    completed: '已完成', blocked: '已阻塞'
  }
  return map[s] || s
}

const viewTask = (row) => {
  ElMessage.info(`任务: ${row.title || '无标题'}`)
}

const loadTasks = async () => {
  if (!projectId.value) return
  loading.value = true
  try {
    const res = await taskApi.getList(projectId.value)
    tasks.value = res.items || []
  } catch (e) {
    console.error('加载任务列表失败', e)
  } finally {
    loading.value = false
  }
}

const assignTask = async () => {
  if (!projectId.value) return
  try {
    await taskApi.create(projectId.value, {
      title: taskForm.title,
      assignee_id: taskForm.assignee,
      priority: taskForm.priority,
      deadline: taskForm.deadline
    })
    showAssignDialog.value = false
    taskForm.title = ''
    taskForm.assignee = ''
    taskForm.priority = 'medium'
    taskForm.deadline = null
    await loadTasks()
  } catch (e) {
    console.error('分派任务失败', e)
  }
}

onMounted(() => {
  loadTasks()
})
</script>

<style lang="scss" scoped>
@import '@/styles/variables.scss';

/* 覆盖页面容器边距，参考凭证管理页面 */
.page-container {
  padding: 24px !important;
  max-width: none !important;
  margin: 0 !important;
}

// 表格横向滚动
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
