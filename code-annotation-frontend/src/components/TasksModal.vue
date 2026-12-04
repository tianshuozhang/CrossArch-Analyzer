<template>
  <a-modal :open="open" title="任务中心" :footer="null" width="560px" @cancel="$emit('update:open', false)">
    <h4 class="sub">当前任务</h4>
    <div v-if="current" class="current-task">
      <div class="ct-head">
        <span class="ct-name">{{ current.name || '项目分析' }}</span>
        <a-tag :color="current.status === 'done' ? 'success' : current.status === 'error' ? 'error' : 'processing'">
          {{ statusText(current.status) }}
        </a-tag>
      </div>
      <a-progress
        v-if="current.status === 'running'"
        :percent="current.progress"
        size="small"
        status="active"
      />
      <div v-if="current.error" class="ct-error">{{ current.error }}</div>
    </div>
    <p v-else class="status-idle">当前无运行中任务</p>

    <h4 class="sub">历史任务 <span class="note">（本次会话记录，存储于浏览器本地）</span></h4>
    <div v-if="tasks.length === 0" class="empty">暂无历史任务</div>
    <div v-else class="task-list">
      <div class="task-item" v-for="t in tasks" :key="t.taskId">
        <div class="task-main">
          <span class="task-name">{{ t.name }}</span>
          <span class="task-time">{{ formatTime(t.time) }}</span>
        </div>
        <a-tag :color="t.status === 'done' ? 'success' : t.status === 'error' ? 'error' : 'default'">
          {{ statusText(t.status) }}
        </a-tag>
      </div>
    </div>
    <div class="footer-row">
      <a-button @click="clearHistory">清空历史</a-button>
      <a-button type="primary" @click="$emit('update:open', false)">关闭</a-button>
    </div>
  </a-modal>
</template>

<script>
import { defineComponent, computed } from 'vue'
import { Modal as AModal, Button as AButton, Tag as ATag, Progress as AProgress } from 'ant-design-vue'
import { store } from '@/store.js'

export default defineComponent({
  components: { AModal, AButton, ATag, AProgress },
  props: {
    open: { type: Boolean, default: false },
    // { name, status: 'running'|'done'|'error', progress, error }
    current: { type: Object, default: null },
  },
  emits: ['update:open'],
  setup(props, { emit }) {
    const tasks = computed(() => store.tasks)
    function statusText(s) {
      return { running: '进行中', done: '已完成', error: '失败' }[s] || s
    }
    function formatTime(iso) {
      try { return new Date(iso).toLocaleString('zh-CN', { hour12: false }) } catch (_) { return iso }
    }
    function clearHistory() {
      store.tasks = []
      window.localStorage.setItem('crossarch_tasks', '[]')
    }
    return { tasks, statusText, formatTime, clearHistory }
  },
})
</script>

<style scoped>
.sub { margin: 16px 0 8px; font-size: 14px; color: var(--text); }
.note { font-weight: 400; font-size: 12px; color: var(--faint); }
.status-idle { color: var(--muted); margin: 8px 0; }
.current-task { border: 1px solid var(--border); border-radius: var(--radius-s); padding: var(--sp-3); }
.ct-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.ct-name { font-weight: 600; }
.ct-error { color: var(--danger); font-size: 12px; margin-top: 6px; }
.task-list { display: flex; flex-direction: column; gap: 6px; max-height: 240px; overflow: auto; }
.task-item { display: flex; justify-content: space-between; align-items: center; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-s); }
.task-main { display: flex; gap: 12px; align-items: baseline; min-width: 0; }
.task-name { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.task-time { font-size: 12px; color: var(--faint); flex-shrink: 0; }
.footer-row { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
</style>
