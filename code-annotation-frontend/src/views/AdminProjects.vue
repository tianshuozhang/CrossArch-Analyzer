<template>
  <div class="app" :style="{gridTemplateColumns: '300px 1fr 300px'}">
    <!-- ===== unified topbar ===== -->
    <header class="topbar">
      <div class="brand">
        <div class="logo">C</div>
        <div class="title">CrossArch · 管理员</div>
      </div>
      <div class="top-actions">
        <button class="icon-btn" @click="toggleTheme" :title="theme==='light'?'切换暗色':'切换亮色'">
          <BulbFilled v-if="theme==='light'" /><BulbOutlined v-else />
        </button>
        <header-nav :current="'admin-projects'"></header-nav>
      </div>
    </header>

    <aside class="left" v-show="!leftCollapsed">
      <section class="panel">
        <div class="panel-title strong">
          <span>项目管理</span>
          <div class="panel-actions">
            <button class="icon-btn small" @click="loadUserData" title="刷新用户数据"><ReloadOutlined /></button>
          </div>
        </div>
      </section>
      <section class="panel">
        <div class="panel-title">管理员功能</div>
        <div class="panel-body">
          <a-button block size="small" @click="showAdminPanel = true"><TeamOutlined />查看用户项目</a-button>
        </div>
      </section>
    </aside>

    <main class="center">
      <section class="code" v-show="!codeCollapsed">
        <div class="code-toolbar">
          <div class="path">管理员控制台</div>
          <div class="tools">
            <button class="icon-btn" @click="toggleCode" title="收起面板"><RightOutlined /></button>
          </div>
        </div>
        <div class="code-view" style="padding: 24px; overflow-y: auto;">
          <h2 class="page-title">管理员控制台</h2>
          <p class="page-desc">欢迎使用管理员功能。您可以查看所有用户及其项目信息。</p>

          <div class="admin-stats panel" v-if="users.length > 0">
            <div class="panel-title strong"><span>系统统计</span></div>
            <div class="stat-grid">
              <div class="stat-item"><div class="stat-num">{{ users.length }}</div><div class="stat-label">总用户数</div></div>
              <div class="stat-item"><div class="stat-num">{{ totalProjects }}</div><div class="stat-label">总项目数</div></div>
            </div>
          </div>

          <div class="user-list" v-if="users.length > 0">
            <h3 class="section-heading">用户列表</h3>
            <div v-for="user in users" :key="user.username" class="panel user-card">
              <div class="user-header" @click="toggleUserDetails(user.username)">
                <span class="user-name"><UserOutlined class="user-icon" />{{ user.username }}</span>
                <span class="toggle-icon">
                  <DownOutlined v-if="expandedUsers[user.username]" /><RightOutlined v-else />
                </span>
              </div>

              <div v-if="expandedUsers[user.username]" class="user-details">
                <div class="user-info">
                  <p>手机号: {{ user.telphone }}</p>
                  <p>代码文件数: {{ user.numFile }}</p>
                  <p>标签数: {{ user.numTag }}</p>
                  <p>标注关系数: {{ user.numRelation }}</p>
                </div>

                <div class="user-projects" v-if="user.projects && user.projects.length > 0">
                  <h5>项目列表</h5>
                  <div v-for="project in user.projects" :key="project.id" class="project-item">
                    <div class="project-info">
                      <span>{{ project.name }}</span>
                      <small class="project-path">路径: {{ project.path }}</small>
                    </div>
                    <div class="project-actions">
                      <a-button danger size="small" @click="deleteProject(user.username, project.id)">删除</a-button>
                    </div>
                  </div>
                </div>
                <div v-else class="no-projects">
                  <p>该用户暂无项目</p>
                </div>
              </div>
            </div>
          </div>

          <div v-else class="no-users">
            <p>暂无用户数据</p>
          </div>
        </div>
      </section>
    </main>

    <aside class="right" v-show="chatOnly || !codeCollapsed">
      <section class="panel">
        <div class="panel-title strong">
          <span>系统日志</span>
        </div>
        <div class="log-content">
          <div v-for="log in logs" :key="log.id" class="log-item">{{ log.message }}</div>
        </div>
      </section>
    </aside>

    <!-- 管理员功能弹窗 -->
    <a-modal v-model:open="showAdminPanel" title="管理员控制面板" :footer="null" width="560px" @cancel="closeAdminPanel">
      <h4 class="modal-sub">用户项目管理</h4>
      <div v-if="users.length > 0" class="admin-user-list">
        <div v-for="user in users" :key="user.username" class="admin-user-item">
          <div class="admin-user-head">
            <span>{{ user.username }} (项目数: {{ user.projects?.length || 0 }})</span>
            <a-button danger size="small" @click="removeUser(user.username)">删除用户</a-button>
          </div>
        </div>
      </div>
      <div v-else>
        <p>暂无用户数据</p>
      </div>
      <div class="modal-footer-row">
        <a-button @click="closeAdminPanel">关闭</a-button>
      </div>
    </a-modal>

    <!-- 删除项目确认弹窗 -->
    <a-modal v-model:open="showDeleteConfirm" title="确认删除项目" ok-text="确认删除" ok-type="danger" @ok="confirmDeleteProject">
      <p>确定要删除用户 "{{ deleteUser }}" 的项目 "{{ deleteProjectName }}" 吗？</p>
    </a-modal>
  </div>
</template>

<script>
import { defineComponent, ref, reactive, computed } from "vue";
import HeaderNav from "@/components/HeaderNav.vue";
import {
  BulbFilled, BulbOutlined, ReloadOutlined, TeamOutlined, RightOutlined,
  DownOutlined, UserOutlined
} from "@ant-design/icons-vue";
import message from "ant-design-vue/es/message";
import { Modal } from "ant-design-vue";

export default defineComponent({
  components: { HeaderNav, BulbFilled, BulbOutlined, ReloadOutlined, TeamOutlined, RightOutlined, DownOutlined, UserOutlined },
  setup() {
    // 模拟用户数据
    const users = ref([
      {
        username: "admin",
        telphone: "13800138000",
        numFile: 5,
        numTag: 10,
        numRelation: 3,
        projects: [
          { id: 1, name: "管理系统项目", path: "/projects/admin_system" },
          { id: 2, name: "数据分析项目", path: "/projects/data_analysis" }
        ]
      },
      {
        username: "user1",
        telphone: "13800138001",
        numFile: 3,
        numTag: 5,
        numRelation: 2,
        projects: [
          { id: 3, name: "前端项目", path: "/projects/frontend_dev" }
        ]
      },
      {
        username: "user2",
        telphone: "13800138002",
        numFile: 7,
        numTag: 15,
        numRelation: 8,
        projects: [
          { id: 4, name: "后端项目", path: "/projects/backend_dev" },
          { id: 5, name: "API项目", path: "/projects/api_project" },
          { id: 6, name: "测试项目", path: "/projects/test_project" }
        ]
      }
    ]);

    const expandedUsers = reactive({});
    const showAdminPanel = ref(false);
    const showDeleteConfirm = ref(false);
    const deleteUser = ref('');
    const deleteProjectId = ref('');
    const deleteProjectName = ref('');
    const logs = ref([
      { id: 1, message: "系统启动" },
      { id: 2, message: "加载用户数据" },
      { id: 3, message: "管理员登录" }
    ]);

    // UI 控制
    const leftCollapsed = ref(false);
    const codeCollapsed = ref(false);
    const chatOnly = ref(false);
    const theme = ref(localStorage.getItem('theme') || 'light');

    // 计算总项目数
    const totalProjects = computed(() => {
      return users.value.reduce((total, user) => total + (user.projects?.length || 0), 0);
    });

    // 切换用户详情显示/隐藏
    function toggleUserDetails(username) {
      expandedUsers[username] = !expandedUsers[username];
    }

    // 加载用户数据
    function loadUserData() {
      // 模拟加载数据
      message.info('刷新用户数据...');
      // 实际应用中这里会调用API
    }

    // 删除项目
    function deleteProject(username, projectId) {
      deleteUser.value = username;
      deleteProjectId.value = projectId;
      // 查找项目名称
      const user = users.value.find(u => u.username === username);
      if (user) {
        const project = user.projects.find(p => p.id === projectId);
        if (project) {
          deleteProjectName.value = project.name;
        }
      }
      showDeleteConfirm.value = true;
    }

    // 确认删除项目
    function confirmDeleteProject() {
      // 从用户项目列表中移除项目
      const user = users.value.find(u => u.username === deleteUser.value);
      if (user && user.projects) {
        user.projects = user.projects.filter(p => p.id !== deleteProjectId.value);
        message.success(`项目 "${deleteProjectName.value}" 已删除`);
        logs.value.unshift({ id: Date.now(), message: `删除了用户 ${deleteUser.value} 的项目 ${deleteProjectName.value}` });
      }

      hideDeleteConfirm();
    }

    // 隐藏删除确认弹窗
    function hideDeleteConfirm() {
      showDeleteConfirm.value = false;
      deleteUser.value = '';
      deleteProjectId.value = '';
      deleteProjectName.value = '';
    }

    // 删除用户（原生 confirm 替换为 Modal.confirm）
    function removeUser(username) {
      Modal.confirm({
        title: '删除用户',
        content: `确定要删除用户 "${username}" 吗？此操作不可逆。`,
        okText: '删除',
        okType: 'danger',
        onOk: () => {
          const index = users.value.findIndex(u => u.username === username);
          if (index !== -1) {
            users.value.splice(index, 1);
            message.success(`用户 "${username}" 已删除`);
            logs.value.unshift({ id: Date.now(), message: `删除了用户 ${username}` });
          }
        }
      });
    }

    // 关闭管理员面板
    function closeAdminPanel() {
      showAdminPanel.value = false;
    }

    // UI 控制函数
    function toggleLeft() {
      leftCollapsed.value = !leftCollapsed.value;
    }

    function toggleCode() {
      codeCollapsed.value = !codeCollapsed.value;
    }

    function toggleChatOnly() {
      chatOnly.value = !chatOnly.value;
    }

    function toggleTheme() {
      theme.value = theme.value === 'light' ? 'dark' : 'light';
      document.documentElement.setAttribute('data-theme', theme.value);
      localStorage.setItem('theme', theme.value);
    }

    return {
      users,
      expandedUsers,
      showAdminPanel,
      showDeleteConfirm,
      deleteUser,
      deleteProjectId,
      deleteProjectName,
      logs,
      leftCollapsed,
      codeCollapsed,
      chatOnly,
      theme,
      totalProjects,
      toggleUserDetails,
      loadUserData,
      deleteProject,
      confirmDeleteProject,
      hideDeleteConfirm,
      removeUser,
      closeAdminPanel,
      toggleLeft,
      toggleCode,
      toggleChatOnly,
      toggleTheme
    };
  },
});
</script>

<style scoped>
.panel-body { padding: 12px; display: flex; flex-direction: column; gap: 8px; }

.page-title { margin: 0 0 6px; font-size: 20px; font-weight: 700; color: var(--text); }
.page-desc { color: var(--muted); margin: 0 0 20px; }
.section-heading { font-size: 15px; color: var(--text); margin: 20px 0 10px; }
.user-icon { color: var(--muted); margin-right: 8px; }

.stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; padding: 16px; }
.stat-item { text-align: center; }
.stat-num { font-size: 26px; font-weight: 700; color: var(--primary); }
.stat-label { font-size: 12px; color: var(--muted); margin-top: 2px; }

.user-card { margin-bottom: 12px; }
.user-header {
  padding: 12px 16px;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  align-items: center;
  transition: background 0.15s ease;
}
.user-header:hover { background: var(--panel-2); }
.user-name { font-size: 14px; font-weight: 600; color: var(--text); display: inline-flex; align-items: center; }
.toggle-icon { color: var(--muted); font-size: 12px; }

.user-details { padding: 0 16px 16px; }
.user-info { margin-bottom: 16px; padding: 12px; background: var(--panel-2); border-radius: var(--radius-s); }
.user-info p { margin: 4px 0; font-size: 13px; color: var(--text-secondary); }

.user-projects h5 { margin: 0 0 10px 0; font-size: 13px; color: var(--muted); }
.project-item {
  display: flex; justify-content: space-between; align-items: center;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-s);
  margin-bottom: 6px;
  background: var(--panel);
}
.project-info { flex: 1; display: flex; flex-direction: column; }
.project-path { color: var(--faint); margin-top: 2px; }
.project-actions { display: flex; gap: 6px; }

.no-projects, .no-users { padding: 16px; text-align: center; color: var(--faint); }

.log-content { max-height: 300px; overflow-y: auto; padding: 12px; }
.log-item { padding: 5px 0; border-bottom: 1px solid var(--border); font-size: 12px; color: var(--muted); }

.modal-sub { margin: 4px 0 12px; font-size: 14px; color: var(--text); }
.modal-footer-row { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.admin-user-list { display: flex; flex-direction: column; gap: 8px; }
.admin-user-item { margin-bottom: 6px; }
.admin-user-head {
  display: flex; justify-content: space-between; align-items: center;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-s);
  color: var(--text-secondary);
}

.icon-btn :deep(.anticon) { font-size: 13px; }
</style>
