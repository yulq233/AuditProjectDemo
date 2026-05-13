<template>
  <div class="layout-container">
    <!-- 侧边栏 -->
    <div class="sidebar" :class="{ collapsed }">
      <div class="logo" @click="collapsed = !collapsed">
        <el-icon class="logo-icon"><DocumentChecked /></el-icon>
        <span v-show="!collapsed" class="logo-text">AI审计抽凭</span>
      </div>
      <el-menu
        :default-active="activeMenu"
        :collapse="collapsed"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409eff"
        router
      >
        <el-menu-item index="/dashboard">
          <el-icon><HomeFilled /></el-icon>
          <template #title>工作台</template>
        </el-menu-item>

        <el-menu-item index="/projects">
          <el-icon><Folder /></el-icon>
          <template #title>项目管理</template>
        </el-menu-item>

        <el-menu-item index="/vouchers">
          <el-icon><Document /></el-icon>
          <template #title>凭证管理</template>
        </el-menu-item>

        <el-sub-menu index="/sampling">
          <template #title>
            <el-icon><DataAnalysis /></el-icon>
            <span>智能抽样</span>
          </template>
          <el-menu-item index="/sampling/wizard">抽样向导</el-menu-item>
          <el-menu-item index="/sampling/risk-profile">风险画像</el-menu-item>
          <el-menu-item index="/sampling/strategy">抽样策略</el-menu-item>
          <el-menu-item index="/sampling/execute">执行抽样</el-menu-item>
          <el-menu-item index="/sampling/results">抽样结果</el-menu-item>
          <el-menu-item index="/sampling/test">样本测试</el-menu-item>
          <el-menu-item index="/sampling/inference">统计推断</el-menu-item>
        </el-sub-menu>

        <el-menu-item index="/matching">
          <el-icon><Connection /></el-icon>
          <template #title>三单匹配</template>
        </el-menu-item>

        <el-menu-item index="/compliance">
          <el-icon><Warning /></el-icon>
          <template #title>合规检查</template>
        </el-menu-item>

        <el-menu-item index="/tasks">
          <el-icon><List /></el-icon>
          <template #title>任务管理</template>
        </el-menu-item>

        <el-menu-item index="/papers">
          <el-icon><Notebook /></el-icon>
          <template #title>工作底稿</template>
        </el-menu-item>

        <el-menu-item index="/audit-trail">
          <el-icon><Clock /></el-icon>
          <template #title>审计轨迹</template>
        </el-menu-item>

        <el-menu-item index="/ai">
          <el-icon><MagicStick /></el-icon>
          <template #title>AI服务</template>
        </el-menu-item>

        <el-menu-item index="/crawler">
          <el-icon><Download /></el-icon>
          <template #title>数据爬取</template>
        </el-menu-item>
      </el-menu>
    </div>

    <!-- 主内容区 -->
    <div class="main-container">
      <!-- 顶部导航 -->
      <div class="header">
        <div class="header-left">
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="currentRoute.meta?.title">
              {{ currentRoute.meta.title }}
            </el-breadcrumb-item>
          </el-breadcrumb>
        </div>

        <div class="header-right">
          <el-dropdown @command="handleCommand">
            <div class="user-info">
              <el-avatar :size="32" icon="UserFilled" />
              <span class="username">{{ username }}</span>
            </div>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item command="settings">设置</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </div>

      <!-- 内容区 -->
      <div class="content">
        <router-view />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download } from '@element-plus/icons-vue'
import { riskApi } from '@/api'

const route = useRoute()
const router = useRouter()

const collapsed = ref(false)
const activeMenu = computed(() => route.path)
const currentRoute = computed(() => route)
const username = computed(() => localStorage.getItem('username') || '用户')

const SESSION_KEY = 'risk_analysis_session_ts'
const STALE_THRESHOLD_MS = 5 * 60 * 1000 // 5分钟无心跳视为新会话

let heartbeatTimer = null

function updateSessionTimestamp() {
  localStorage.setItem(SESSION_KEY, String(Date.now()))
}

async function checkAndClearRiskCache() {
  const lastTs = parseInt(localStorage.getItem(SESSION_KEY) || '0', 10)
  const isStale = Date.now() - lastTs > STALE_THRESHOLD_MS
  // 首次访问或浏览器关闭后重开
  if (isStale) {
    const projectId = localStorage.getItem('currentProjectId')
    if (projectId) {
      try {
        await riskApi.clearRiskCache(projectId)
        console.log('[RiskCache] 检测到新浏览器会话，已清除风险分析缓存')
      } catch (e) {
        console.warn('[RiskCache] 清除缓存失败:', e)
      }
    }
  }
  // 更新会话时间戳
  updateSessionTimestamp()
  // 启动心跳：每60秒更新一次，让同一浏览器其他标签页知道本会话仍活跃
  heartbeatTimer = setInterval(updateSessionTimestamp, 60000)
}

onMounted(() => {
  checkAndClearRiskCache()
})

onUnmounted(() => {
  if (heartbeatTimer) clearInterval(heartbeatTimer)
})

const handleCommand = (command) => {
  switch (command) {
    case 'logout':
      localStorage.removeItem('token')
      localStorage.removeItem('username')
      router.push('/login')
      break
    case 'profile':
      ElMessage.info('个人中心功能开发中')
      break
    case 'settings':
      ElMessage.info('设置功能开发中')
      break
  }
}
</script>

<style lang="scss" scoped>
@import '@/styles/variables.scss';

.layout-container {
  display: flex;
  height: 100vh;
}

.sidebar {
  width: 220px;
  background: #304156;
  height: 100%;
  overflow-y: auto;
  transition: width 0.3s ease;
  flex-shrink: 0;

  &.collapsed {
    width: 64px;
    overflow-y: visible;
  }

  .logo {
    height: 60px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    font-size: 16px;
    font-weight: bold;
    background: #263445;
    cursor: pointer;
    gap: 8px;
    white-space: nowrap;
    overflow: hidden;

    .logo-icon {
      font-size: 20px;
      flex-shrink: 0;
    }

    .logo-text {
      transition: opacity 0.2s;
    }
  }

  :deep(.el-menu) {
    border-right: none;
    background: transparent;
  }

  &.collapsed {
    :deep(.el-menu) {
      .el-menu-item,
      .el-sub-menu__title {
        padding: 0 !important;
        justify-content: center !important;
      }

      .el-menu-item [class^=el-icon],
      .el-sub-menu__title [class^=el-icon] {
        margin-right: 0 !important;
      }

      .el-menu-tooltip__trigger {
        padding: 0 !important;
        justify-content: center !important;
      }
    }
  }
}

.main-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-width: 0;
}

.header {
  height: 60px;
  background: #fff;
  border-bottom: 1px solid #dcdfe6;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;

  .user-info {
    display: flex;
    align-items: center;
    cursor: pointer;

    .username {
      margin-left: 8px;
      color: #606266;
    }
  }
}

.content {
  flex: 1;
  overflow-y: auto;
  background: #f5f7fa;
}
</style>
