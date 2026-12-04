<template>
  <auth-layout title="登录" subtitle="使用您的账号登录 CrossArch Analyzer">
    <a-form layout="vertical" @finish="onFinish" @finishFailed="onFinishFailed">
      <a-form-item label="用户名" required>
        <a-input v-model:value="formState.username" size="large" placeholder="请输入用户名" @pressEnter="handleLogin" />
      </a-form-item>
      <a-form-item label="密码" required>
        <a-input-password v-model:value="formState.password" size="large" placeholder="请输入密码" @pressEnter="handleLogin" />
      </a-form-item>
      <a-button type="primary" size="large" block :loading="loading" @click="handleLogin">登录</a-button>
      <a-button size="large" block style="margin-top: 12px;" @click="enterAsGuest">游客进入</a-button>
    </a-form>
    <template #alt>
      <span>还没有账号？</span>
      <router-link to="/register">立即注册</router-link>
      <span style="margin: 0 6px;">·</span>
      <router-link to="/modifypw">修改密码</router-link>
    </template>
  </auth-layout>
</template>

<script>
import { defineComponent, reactive, ref } from 'vue'
import AuthLayout from '@/components/AuthLayout.vue'
import path from '@/api/path.js'
import { postData } from '@/api/webpost'
import { setToken } from '@/api/index.js'
import message from 'ant-design-vue/es/message'
import { useRouter } from 'vue-router'

export default defineComponent({
  components: { AuthLayout },
  setup() {
    const router = useRouter()
    const loading = ref(false)
    const formState = reactive({ username: '', password: '' })
    const onFinish = () => {}
    const onFinishFailed = () => {}
    function handleLogin() {
      if (!formState.username || !formState.password) {
        message.warning('请输入用户名和密码')
        return
      }
      loading.value = true
      let params = new URLSearchParams()
      params.append('username', formState.username)
      params.append('password', formState.password)
      let url = path.website.login
      postData(url, params)
        .then((res) => {
          if (res.state === 'success') {
            message.success(res.description)
            // 保存 token（后续所有受保护接口需要 Bearer 头）
            if (res.rst && res.rst.token) {
              setToken(res.rst.token)
            }
            // 存储用户名而不是硬编码'demo'
            window.localStorage.setItem('userId', formState.username)
            if (formState.username === 'admin') {
              router.push({ name: 'admin-projects' })
            } else {
              router.push({ name: 'dashboard' })
            }
          } else {
            message.error(res.description)
          }
        })
        .catch((err) => {
          // 后端 4xx 时 err 为 {state, description}
          const desc = (err && err.description) || ''
          console.error('登录失败:', err)
          message.error(desc || '登录失败（服务异常），请稍后重试')
        })
        .finally(() => { loading.value = false })
    }
    function enterAsGuest() {
      // 游客模式：自动注册/登录一个游客账号，使受保护接口可用
      loading.value = true
      const guestName = 'guest_' + Math.random().toString(36).slice(2, 8)
      const regParams = new URLSearchParams()
      regParams.append('username', guestName)
      regParams.append('password', 'guest123456')
      // 注册（已存在则忽略失败，继续登录）
      postData(path.website.register, regParams).catch(() => {}).finally(() => {
        const loginParams = new URLSearchParams()
        loginParams.append('username', guestName)
        loginParams.append('password', 'guest123456')
        postData(path.website.login, loginParams)
          .then((res) => {
            if (res.state === 'success' && res.rst && res.rst.token) {
              setToken(res.rst.token)
              window.localStorage.setItem('userId', guestName)
              message.success('游客模式已进入（自动创建临时账号）')
              router.push({ name: 'dashboard' })
            } else {
              message.error('游客进入失败：' + (res.description || '请重试'))
            }
          })
          .catch((err) => {
            // err 为后端返回的 {state, description} 或网络错误
            const desc = (err && err.description) || (err && err.message) || ''
            console.error('游客登录失败:', err)
            message.error(desc ? `游客登录失败：${desc}` : '游客进入失败（网络异常）')
          })
          .finally(() => { loading.value = false })
      })
    }
    return { formState, loading, onFinish, onFinishFailed, handleLogin, enterAsGuest }
  },
})
</script>
