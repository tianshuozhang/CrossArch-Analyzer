<template>
  <auth-layout title="修改密码" subtitle="验证手机号与旧密码后设置新密码">
    <a-form layout="vertical" @finish="onFinish">
      <a-form-item label="手机号" required>
        <a-input v-model:value="formState.user.telphone" size="large" placeholder="请输入手机号" />
      </a-form-item>
      <a-form-item label="旧密码" required>
        <a-input-password v-model:value="formState.user.old_password" size="large" placeholder="请输入旧密码" />
      </a-form-item>
      <a-form-item label="新密码" required>
        <a-input-password v-model:value="formState.user.new_password" size="large" placeholder="请输入新密码" />
      </a-form-item>
      <a-form-item label="再次输入密码" required>
        <a-input-password v-model:value="formState.user.new_password_again" size="large" placeholder="请再次输入新密码" />
      </a-form-item>
      <a-button type="primary" size="large" block :loading="loading" @click="handleModifyPW()">修改密码</a-button>
    </a-form>
    <template #alt>
      <span>想起来了？</span>
      <router-link to="/login">返回登录</router-link>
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
        telphone: '',
        old_password: '',
        new_password: '',
        new_password_again: '',
      },
    })
    const onFinish = () => {}
    function handleModifyPW() {
      loading.value = true
      let params = new URLSearchParams()
      params.append('telphone', formState.user.telphone)
      params.append('old_password', formState.user.old_password)
      params.append('new_password', formState.user.new_password)
      params.append('new_password_again', formState.user.new_password_again)
      let url = path.website.modifyPW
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
    return { formState, loading, onFinish, handleModifyPW }
  },
})
</script>
