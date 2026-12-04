// 轻量全局状态（reactive store）——工作台/Dashboard/任务中心共享
import { reactive } from 'vue'

const TASKS_KEY = 'crossarch_tasks'
const TAGGED_KEY = 'crossarch_tagged_total'

function loadTasks() {
  try {
    return JSON.parse(window.localStorage.getItem(TASKS_KEY) || '[]')
  } catch (_) {
    return []
  }
}

export const store = reactive({
  userId: window.localStorage.getItem('userId') || 'demo',
  // 当前打开的项目 { id, name }
  currentProject: null,
  // 各文件标注缓存：path -> { total, tagged, arm, riscv, common }
  fileStats: {},
  // 任务历史（本地 localStorage，标注"本次会话"即仅本浏览器）
  tasks: loadTasks(),
  // 最近一次成功分析 { projectId, name, time }
  lastAnalysis: JSON.parse(window.localStorage.getItem('crossarch_last_analysis') || 'null'),
  // 累计标注行数（跨会话持久）
  taggedTotal: parseInt(window.localStorage.getItem(TAGGED_KEY) || '0', 10) || 0,
})

export function recordTask(task) {
  store.tasks.unshift(task)
  store.tasks = store.tasks.slice(0, 20)
  persistTasks()
}

export function updateTask(taskId, patch) {
  const t = store.tasks.find((x) => x.taskId === taskId)
  if (t) Object.assign(t, patch)
  persistTasks()
}

function persistTasks() {
  window.localStorage.setItem(TASKS_KEY, JSON.stringify(store.tasks))
}

// 分析完成后调用：记录最近分析 + 累加标注行数
export function commitAnalysis(projectName, taggedLines) {
  store.lastAnalysis = { name: projectName, time: new Date().toISOString() }
  window.localStorage.setItem('crossarch_last_analysis', JSON.stringify(store.lastAnalysis))
  if (taggedLines > 0) {
    store.taggedTotal += taggedLines
    window.localStorage.setItem(TAGGED_KEY, String(store.taggedTotal))
  }
}

// 记录某文件的标注统计（File/open 或 Analysis/fetch 后调用）
export function recordFileStats(path, stats) {
  if (path) store.fileStats[path] = stats
}
