<template>
  <auth-layout title="注册" subtitle="创建账号，开始使用代码架构标注分析">
    <a-form layout="vertical" @finish="onFinish">
      <a-form-item label="用户名" required>
        <a-input v-model:value="formState.user.name" size="large" placeholder="请输入用户名" />
      </a-form-item>
      <a-form-item label="手机号" required>
        <a-input v-model:value="formState.user.telphone" size="large" placeholder="请输入手机号" />
      </a-form-item>
      <a-form-item label="账号" required>
        <a-input v-model:value="formState.user.username" size="large" placeholder="请输入账号" />
      </a-form-item>
      <a-form-item label="密码" required>
        <a-input-password v-model:value="formState.user.password" size="large" placeholder="请输入密码" />
      </a-form-item>
      <a-form-item label="再次输入密码" required>
        <a-input-password v-model:value="formState.user.password_again" size="large" placeholder="请再次输入密码" />
      </a-form-item>
      <a-button type="primary" size="large" block :loading="loading" @click="handleRegister">注册</a-button>
    </a-form>
    <template #alt>
      <span>已有账号？</span>
      <router-link to="/login">点我登录</router-link>
    </template>
  </auth-layout>
</template>

<script>
import { defineComponent, reactive, ref } from 'vue'
import AuthLayout from '@/components/AuthLayout.vue'
import path from '@/api/path.js'
import { postData } from '@/api/webpost'
import { message } from 'ant-design-vue'
import { useRouter } from 'vue-router'

export default defineComponent({
  components: { AuthLayout },
  setup() {
    const router = useRouter()
    const loading = ref(false)
    const formState = reactive({
      user: {
        name: '',
        username: '',
        telphone: '',
        password: '',
        password_again: '',
      },
    })
    const onFinish = () => {}
    function handleRegister() {
      loading.value = true
      let params = new URLSearchParams()
      params.append('username', formState.user.username)
      params.append('telphone', formState.user.telphone)
      params.append('password', formState.user.password)
      params.append('password_again', formState.user.password_again)
      let url = path.website.register
      postData(url, params)
        .then((res) => {
          if (res.state === 'success') {
            message.success(res.description)
            router.push({ name: 'login' })
          } else {
            message.error(res.description)
          }
        })
        .finally(() => { loading.value = false })
    }
    return { formState, loading, onFinish, handleRegister }
  },
})
</script>
