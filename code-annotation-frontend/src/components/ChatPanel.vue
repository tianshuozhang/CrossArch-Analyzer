<template>
  <section class="chat">
    <div class="section-title">AI 问答</div>
    <div class="chat-history" ref="historyBox">
      <div v-if="messages.length === 0" class="chat-empty">
        <RobotOutlined class="chat-empty-icon" />
        <p>向 AI 助手提问，例如：</p>
        <p class="chat-hint">"帮我分析当前项目中 RISC-V 相关的函数有哪些"</p>
      </div>
      <div class="msg" v-for="m in messages" :key="m.id" :class="m.role">
        <div class="avatar"><UserOutlined v-if="m.role === 'user'" /><RobotOutlined v-else /></div>
        <div class="bubble">{{ m.text }}</div>
      </div>
    </div>
    <div class="chat-input">
      <textarea
        v-model="inputText"
        class="textarea"
        rows="1"
        :placeholder="busy ? '分析中…' : '请输入问题（Enter 发送，Shift+Enter 换行）'"
        :disabled="busy"
        @keydown="onEnter"
      ></textarea>
      <button class="btn primary" :disabled="busy" @click="send"><SendOutlined /></button>
    </div>
  </section>
</template>

<script>
import { defineComponent, ref, nextTick, watch } from 'vue'
import { UserOutlined, RobotOutlined, SendOutlined } from '@ant-design/icons-vue'

export default defineComponent({
  components: { UserOutlined, RobotOutlined, SendOutlined },
  props: {
    busy: { type: Boolean, default: false },
  },
  emits: ['ask'],
  setup(props, { emit }) {
    const inputText = ref('')
    const messages = ref([])
    const historyBox = ref(null)
    let seq = 0

    function onEnter(e) {
      if (e.shiftKey) return
      e.preventDefault()
      send()
    }
    async function send() {
      const q = (inputText.value || '').trim()
      if (!q || props.busy) return
      inputText.value = ''
      const loadingId = 'm' + (seq++)
      messages.value.push({ id: loadingId, role: 'user', text: q })
      messages.value.push({ id: loadingId + '-loading', role: 'system', text: '分析中…' })
      const reply = await new Promise((resolve) => emit('ask', q, resolve))
      const idx = messages.value.findIndex((m) => m.id === loadingId + '-loading')
      if (idx >= 0) {
        messages.value.splice(idx, 1, {
          id: loadingId + '-done',
          role: 'system',
          text: reply || '请求失败，请稍后重试',
        })
      }
      scrollToBottom()
    }
    function scrollToBottom() {
      nextTick(() => { if (historyBox.value) historyBox.value.scrollTop = historyBox.value.scrollHeight })
    }
    watch(() => messages.value.length, scrollToBottom)

    return { inputText, messages, historyBox, send, onEnter }
  },
})
</script>

<style scoped>
.chat-empty { text-align: center; color: var(--faint); font-size: var(--fs-s); padding: var(--sp-6) var(--sp-3); }
.chat-empty-icon { font-size: 32px; color: var(--border-strong); }
.chat-hint { color: var(--muted); font-style: italic; }
</style>
