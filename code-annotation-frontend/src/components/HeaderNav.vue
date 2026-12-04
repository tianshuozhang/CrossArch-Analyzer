<template>
  <div class="menu">
    <div class="logo" @click="toIndex">C</div>
    <div class="menu-right">
      <span class="user-chip" v-if="isVisitor"><UserOutlined class="chip-icon" />游客</span>
      <span class="user-chip" v-else><UserOutlined class="chip-icon" />{{ userId }}</span>
      <template v-if="isVisitor">
        <router-link class="nav-link" to="/login">登录</router-link>
        <router-link class="nav-link" to="/register">注册</router-link>
      </template>
      <template v-else>
        <router-link v-if="userId !== 'admin'" class="nav-link" to="/modifypw">修改密码</router-link>
        <router-link v-if="userId === 'admin'" class="nav-link" to="/admin-projects">管理面板</router-link>
        <a class="nav-link exit" @click="handleExit">退出</a>
      </template>
    </div>
  </div>
</template>

<script>
import { defineComponent, ref } from 'vue'
import { UserOutlined } from '@ant-design/icons-vue'
import { useRouter } from 'vue-router'
import { clearToken } from '@/api/index.js'
import message from 'ant-design-vue/es/message'

export default defineComponent({
  props: { current: String },
  components: { UserOutlined },
  setup(props) {
    const router = useRouter()
    const userId = window.localStorage.getItem('userId')
    const isVisitor = ref(userId === null || userId === 'demo')

    function toIndex() {
      router.push({ name: 'dashboard' })
    }

    function handleExit() {
      // 后端没有退出接口，本地清除登录状态即可
      clearToken()
      window.localStorage.removeItem('userId')
      isVisitor.value = true
      message.success('已退出登录')
      router.push({ name: 'login' })
    }

    return { userId, isVisitor, toIndex, handleExit }
  },
})
</script>

<style scoped>
.menu {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  height: 48px;
  padding: 0 4px 0 12px;
}
.logo {
  margin-right: auto;
  width: 28px;
  height: 28px;
  border-radius: var(--radius-s, 8px);
  background: linear-gradient(135deg, #2b5cff, #6c8bff);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 13px;
  cursor: pointer;
}
.menu-right { display: flex; align-items: center; gap: 4px; }
.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 10px;
  border-radius: var(--radius-pill, 999px);
  background: var(--panel-2, #f2f4f7);
  color: var(--text-secondary, #444c56);
  font-size: 13px;
}
.chip-icon { color: var(--muted, #6b7280); }
.nav-link {
  padding: 4px 10px;
  border-radius: var(--radius-s, 6px);
  font-size: 13px;
  color: var(--text-secondary, #444c56);
  cursor: pointer;
  text-decoration: none;
  transition: all 0.15s ease;
}
.nav-link:hover { background: var(--panel-2, #f2f4f7); color: var(--primary, #2b5cff); }
.nav-link.exit:hover { color: var(--danger, #e5484d); background: rgba(229, 72, 77, 0.1); }
</style>
