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
              router.push({ name: 'code' })
            }
          } else {
            message.error(res.description)
          }
        })
        .finally(() => { loading.value = false })
    }
    function enterAsGuest() {
      window.localStorage.setItem('userId', 'demo')
      router.push({ name: 'code' })
    }
    return { formState, loading, onFinish, onFinishFailed, handleLogin, enterAsGuest }
  },
})
</script>
