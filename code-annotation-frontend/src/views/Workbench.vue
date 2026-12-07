<template>
  <div class="workbench">
    <!-- ===== 顶栏 ===== -->
    <header class="topbar">
      <div class="brand">
        <div class="logo">C</div>
        <div class="title">CrossArch Analyzer</div>
        <a-tag v-if="project" color="blue">{{ project.name }}</a-tag>
      </div>
      <div class="top-actions">
        <input type="file" id="wb-upload-input" style="display:none" @change="handleUpload" />
        <a-button size="small" @click="triggerUpload"><UploadOutlined />上传项目</a-button>
        <a-button size="small" :loading="isAnalyzing" @click="analyzeProject" :disabled="!projectId"><ThunderboltOutlined />分析当前项目</a-button>
        <a-button size="small" @click="openReport" :disabled="!projectId"><FileTextOutlined />查看报告</a-button>
        <a-tooltip title="任务中心"><button class="icon-btn" @click="showTasks = true"><UnorderedListOutlined /></button></a-tooltip>
        <a-tooltip :title="theme === 'light' ? '切换暗色' : '切换亮色'">
          <button class="icon-btn" @click="toggleTheme"><BulbFilled v-if="theme === 'light'" /><BulbOutlined v-else /></button>
        </a-tooltip>
        <header-nav :current="'workbench'" />
      </div>
    </header>

    <div class="body">
      <!-- ===== 左：文件树 ===== -->
      <aside class="left" v-show="!leftCollapsed">
        <file-tree-panel
          :tree="tree"
          :selected-path="selectedPath"
          :file-stats="fileStats"
          :loading="treeLoading"
          @select="onSelectFile"
          @refresh="loadTree"
        />
      </aside>

      <!-- ===== 中：代码 ===== -->
      <main class="center">
        <template v-if="projectId">
          <code-panel
            :file-path="selectedPath"
            :lines="codeLines"
            :is-editing="isEditing"
            :busy="isAnalyzing"
            @toggle-edit="isEditing = !isEditing"
            @save-code="uploadModifiedCode"
            @search="onSearch"
            @update-lines="onUpdateLine"
          />
          <!-- 分析进行时覆盖提示 -->
          <div v-if="isAnalyzing" class="analyze-overlay">
            <a-spin /><span>分析进行中 {{ analysisProgress }}%</span>
            <a-progress :percent="analysisProgress" size="small" style="width:200px" status="active" />
          </div>
        </template>
        <div v-else class="empty-guide">
          <div class="eg-card">
            <RocketOutlined class="eg-icon" />
            <h3>打开一个项目开始工作</h3>
            <p>上传 C/C++ 项目（zip 或单文件），系统将进行静态分析 + LLM 行级架构标注。</p>
            <div class="eg-actions">
              <a-button type="primary" @click="triggerUpload"><UploadOutlined />上传项目</a-button>
              <router-link to="/"><a-button>返回总览</a-button></router-link>
            </div>
          </div>
        </div>
      </main>

      <!-- ===== 右：统计/评估/聊天 ===== -->
      <aside class="right">
        <stats-panel :lines="codeLines" />
        <porting-panel :lines="codeLines" />
        <chat-panel :busy="isAnalyzing" @ask="onAsk" />
      </aside>
    </div>

    <div class="toast" v-if="toast.visible">{{ toast.text }}</div>

    <!-- 折叠左栏按钮 -->
    <button class="collapse-toggle" @click="toggleLeft">
      <MenuUnfoldOutlined v-if="leftCollapsed" /><MenuFoldOutlined v-else />
    </button>

    <analysis-report-modal
      v-model:open="showReport"
      :arch-counts="reportArchCounts"
      :report-text="reportText"
      :loading="reportLoading"
      :project-name="project && project.name"
    />
    <tasks-modal v-model:open="showTasks" :current="currentTask" />
  </div>
</template>

<script>
import { defineComponent, ref, reactive, computed, onMounted } from 'vue'
import Prism from 'prismjs'
import { message } from 'ant-design-vue'
import {
  UploadOutlined, ThunderboltOutlined, FileTextOutlined, BulbFilled, BulbOutlined,
  MenuUnfoldOutlined, MenuFoldOutlined, UnorderedListOutlined, RocketOutlined,
} from '@ant-design/icons-vue'
import HeaderNav from '@/components/HeaderNav.vue'
import FileTreePanel from '@/components/FileTreePanel.vue'
import CodePanel from '@/components/CodePanel.vue'
import StatsPanel from '@/components/StatsPanel.vue'
import PortingPanel from '@/components/PortingPanel.vue'
import ChatPanel from '@/components/ChatPanel.vue'
import AnalysisReportModal from '@/components/AnalysisReportModal.vue'
import TasksModal from '@/components/TasksModal.vue'
import { projectApi, fileApi } from '@/api/projectApi.js'
import { store, recordTask, updateTask, commitAnalysis, recordFileStats } from '@/store.js'

const ARCH_COLORS = { arm: '#ddf4ff', riscv: '#dafbe1', common: '#f3f3f3' }

export default defineComponent({
  components: {
    HeaderNav, FileTreePanel, CodePanel, StatsPanel, PortingPanel, ChatPanel,
    AnalysisReportModal, TasksModal,
    UploadOutlined, ThunderboltOutlined, FileTextOutlined, BulbFilled, BulbOutlined,
    MenuUnfoldOutlined, MenuFoldOutlined, UnorderedListOutlined, RocketOutlined,
  },
  setup() {
    // ---------- 基本状态 ----------
    const projectId = ref(null)
    const project = ref(null) // { id, name }
    const tree = ref([])
    const treeLoading = ref(false)
    const selectedPath = ref('')
    const codeLines = ref([])
    const isEditing = ref(false)
    const leftCollapsed = ref(false)
    const theme = ref(localStorage.getItem('theme') || 'light')
    document.documentElement.setAttribute('data-theme', theme.value)

    const isAnalyzing = ref(false)
    const analysisProgress = ref(0)
    const showReport = ref(false)
    const reportLoading = ref(false)
    const reportText = ref('')
    const reportArchCounts = ref(null)
    const showTasks = ref(false)
    const currentTask = ref(null)

    const toast = reactive({ visible: false, text: '' })
    let toastTimer = null
    function showToast(text) {
      toast.text = text
      toast.visible = true
      clearTimeout(toastTimer)
      toastTimer = setTimeout(() => { toast.visible = false }, 2200)
    }

    // ---------- 工具：后端树 → 前端树（补 __path） ----------
    function decorateTree(nodes, parentPath) {
      return (nodes || []).map((n) => {
        const path = parentPath ? parentPath + '/' + n.name : n.name
        const out = { name: n.name, type: n.type, __path: path, children: [] }
        if (n.type === 'dir') out.children = decorateTree(n.children || [], path)
        return out
      })
    }
    function flattenFiles(nodes, out) {
      ;(nodes || []).forEach((n) => {
        if (n.type === 'file') out.push(n.__path)
        else if (n.children) flattenFiles(n.children, out)
      })
      return out
    }
    function findNode(nodes, path) {
      for (const n of nodes || []) {
        if (n.__path === path) return n
        if (n.children) {
          const r = findNode(n.children, path)
          if (r) return r
        }
      }
      return null
    }

    // ---------- 项目/文件加载 ----------
    async function openProjectById(pid, pname) {
      projectId.value = pid
      project.value = { id: pid, name: pname || ('项目 ' + pid) }
      selectedPath.value = ''
      codeLines.value = []
      await loadTree()
    }

    async function loadTree() {
      if (!projectId.value) return
      treeLoading.value = true
      try {
        // Project/get_tree（打开项目后即可取树；若未 open 会失败，先 open 再取）
        await projectApi.openProject(projectId.value).catch(() => {})
        const res = await projectApi.getProjectTree(projectId.value)
        if (res.state === 'success') {
          tree.value = decorateTree((res.rst && res.rst.file_tree) || [], '')
          project.value = { id: projectId.value, name: (res.rst && res.rst.project_name) || project.value.name }
          // 自动选中第一个文件
          const files = flattenFiles(tree.value, [])
          if (files.length) await onSelectFile(files[0])
        } else {
          tree.value = []
          showToast((res && res.description) || '获取文件树失败')
        }
      } catch (err) {
        tree.value = []
        showToast('获取文件树失败')
      } finally {
        treeLoading.value = false
      }
    }

    async function onSelectFile(path) {
      selectedPath.value = path
      try {
        const fr = await fileApiPromise(path)
        if (fr && fr.state === 'success') {
          applyFileData(fr.rst && fr.rst.file_data)
        } else {
          codeLines.value = []
          if (fr && fr.description) showToast(fr.description)
        }
      } catch (_) {
        codeLines.value = []
      }
    }

    function applyFileData(fd) {
      const content = (fd && fd.file_content) || ''
      const tags = (fd && fd.tag_data) || []
      // tag_data: [{start, end, arch_names}]（start/end 为 1-based 行号区间）
      const tagByLine = {}
      tags.forEach((t) => {
        for (let ln = t.start; ln <= t.end; ln++) {
          const archs = (t.arch_names || []).filter((x) => x && x !== 'irrelevant')
          if (archs.length) tagByLine[ln] = archs
        }
      })
      const texts = content.split('\n')
      codeLines.value = texts.map((text, i) => {
        const tags = tagByLine[i + 1] || []
        return {
          text,
          tags,
          customTag: '',
          tagColor: tags.length ? (ARCH_COLORS[tags[0]] || '') : '',
        }
      })
      recordStats()
    }

    function recordStats() {
      const total = codeLines.value.length
      const tagged = codeLines.value.filter((l) => (Array.isArray(l.tags) ? l.tags.length : l.tags)).length
      recordFileStats(selectedPath.value, { total, tagged })
    }

    const fileStats = computed(() => store.fileStats)

    // ---------- 上传 ----------
    function triggerUpload() {
      const el = document.getElementById('wb-upload-input')
      if (el) el.click()
    }
    async function handleUpload(e) {
      const f = e.target.files && e.target.files[0]
      if (!f) return
      e.target.value = ''
      const fd = new FormData()
      fd.append('file', f)
      const hide = message.loading('上传中…', 0)
      try {
        const res = await projectApi.uploadProject(fd)
        hide()
        if (res.state === 'success') {
          const pid = res.rst && res.rst.project_id
          message.success(`文件 ${f.name} 上传成功`)
          if (pid) await openProjectById(pid, res.rst && res.rst.project_name)
        } else {
          showToast((res && res.description) || '上传失败')
        }
      } catch (err) {
        hide()
        showToast('上传失败（网络异常）')
      }
    }

    // ---------- 分析（项目级三步流水线，语义与原 Preview.analyze 完全一致） ----------
    function tagCount() {
      const c = { arm: 0, riscv: 0, common: 0 }
      codeLines.value.forEach((l) => {
        const t = Array.isArray(l.tags) ? l.tags : (l.tags ? [l.tags] : [])
        t.forEach((x) => { if (c[x] !== undefined) c[x] += 1 })
      })
      return c
    }

    async function analyzeProject() {
      const token = window.localStorage.getItem('token')
      if (!token) { showToast('请先登录（或用游客入口）再进行分析'); return }
      if (!projectId.value) { showToast('请先上传或打开一个项目，再进行分析'); return }

      isAnalyzing.value = true
      analysisProgress.value = 0
      const taskName = (project.value && project.value.name) || '项目分析'
      const localTaskId = 'local-' + Date.now()
      currentTask.value = { name: taskName, status: 'running', progress: 0 }
      recordTask({ taskId: localTaskId, name: taskName, time: new Date().toISOString(), status: 'running', progress: 0 })

      try {
        // 1. 启动分析任务
        const start = await rawPost('/api/Analysis/analysis', { project_id: projectId.value })
        if (!start || start.state !== 'success' || !start.rst || !start.rst.task_id) {
          throw new Error((start && start.description) || '启动分析失败')
        }
        const taskId = start.rst.task_id
        // 2. 轮询进度（最长 10 分钟）
        let progress = 0, pollError = ''
        const pollStart = Date.now()
        while (progress < 100) {
          await new Promise((r) => setTimeout(r, 2000))
          const pd = await rawGet('/api/Analysis/progress?task_id=' + taskId)
          if (!pd || pd.state !== 'success') { break }
          progress = (pd.rst && pd.rst.progress) || 0
          if (progress < 0) { pollError = '分析任务执行失败（LLM/网络异常），请重试'; break }
          analysisProgress.value = Math.max(0, Math.min(95, progress))
          currentTask.value.progress = analysisProgress.value
          updateTask(localTaskId, { progress: analysisProgress.value })
          if (Date.now() - pollStart > 600000) { pollError = '分析超时（10 分钟），请稍后重试'; break }
        }
        analysisProgress.value = 100
        if (progress < 100) {
          throw new Error(pollError || '分析超时或失败，请稍后重试')
        }
        // 3. 取结果
        const data = await rawPost('/api/Analysis/fetch', {
          project_id: projectId.value,
          task_id: taskId,
          file_path: selectedPath.value || '',
        })
        if (!data || data.state !== 'success') {
          throw new Error((data && data.description) || '获取分析结果失败')
        }
        const fd2 = (data.rst && data.rst.file_data) || {}
        if (selectedPath.value && fd2 && fd2.file_content !== undefined) {
          applyFileData(fd2)
        }
        commitAnalysis(project.value && project.value.name, Object.values(tagCount()).reduce((a, b) => a + b, 0))
        // 替换 running 记录为 done
        store.tasks = store.tasks.filter((t) => t.taskId !== localTaskId)
        recordTask({ taskId: localTaskId, name: taskName, time: new Date().toISOString(), status: 'done', progress: 100 })
        currentTask.value = { name: taskName, status: 'done', progress: 100 }
        message.success('分析完成')
        // 分析完成直接拉报告
        await loadReport()
        showReport.value = true
      } catch (err) {
        currentTask.value = { name: taskName, status: 'error', error: err.message }
        store.tasks = store.tasks.filter((t) => t.taskId !== localTaskId)
        recordTask({ taskId: localTaskId, name: taskName, time: new Date().toISOString(), status: 'error', progress: 0 })
        showToast(err.message || '分析失败')
      } finally {
        isAnalyzing.value = false
        analysisProgress.value = 0
      }
    }

    // ---------- 报告（Analysis/report 下载文本，前端展示） ----------
    async function loadReport() {
      reportLoading.value = true
      reportText.value = ''
      try {
        const token = window.localStorage.getItem('token')
        const fd = new FormData()
        fd.append('project_id', projectId.value)
        const r = await fetch('/api/Analysis/report', { method: 'POST', body: fd, headers: authHeaders(token) })
        if (r.ok) {
          const text = await r.text()
          reportText.value = text
        } else {
          showToast('获取报告失败（项目可能尚未分析）')
        }
      } catch (_) {
        showToast('获取报告失败')
      } finally {
        reportArchCounts.value = tagCount()
        reportLoading.value = false
      }
    }
    function openReport() {
      if (!reportText.value) {
        loadReport().then(() => { showReport.value = true })
      } else {
        reportArchCounts.value = tagCount()
        showReport.value = true
      }
    }

    // ---------- 聊天（Analysis/ask） ----------
    async function onAsk(question, resolve) {
      try {
        const res = await rawPost('/api/Analysis/ask', { question })
        if (res && res.state === 'success' && res.rst) {
          resolve(res.rst.answer)
        } else {
          resolve(null)
          showToast((res && res.description) || '问答请求失败，请稍后重试')
        }
      } catch (_) {
        resolve(null)
        showToast('问答请求异常')
      }
    }

    // ---------- 代码行更新（编辑模式） ----------
    function onUpdateLine(patch) {
      const l = codeLines.value[patch.index]
      if (!l) return
      if (patch.text !== undefined) l.text = patch.text
      if (patch.tags !== undefined) {
        l.tags = patch.tags ? [patch.tags] : []
        l.tagColor = l.tags.length ? (ARCH_COLORS[l.tags[0]] || '') : ''
      }
    }
    function onSearch() { /* CodePanel 内部过滤 */ }

    // 上传修改后的代码重新打开
    async function uploadModifiedCode() {
      if (!selectedPath.value) return
      // 取当前编辑后的代码内容回写后端（File/save，file_data 为 JSON 字符串）
      const content = codeLines.value.map((l) => l.text).join('\n')
      const fileData = JSON.stringify({
        file_content: content,
        tag_data: codeLines.value.map((l, i) => ({
          start: i + 1,
          end: i + 1,
          arch_names: Array.isArray(l.tags) ? l.tags : (l.tags ? [l.tags] : []),
        })),
      })
      const res = await rawPost('/api/File/save', {
        file_path: selectedPath.value,
        file_data: fileData,
      })
      if (res && res.state === 'success') {
        showToast('修改已保存到后端')
      } else {
        showToast((res && res.description) || '保存失败')
      }
    }

    // ---------- 底层 fetch 封装（带 token，form-data） ----------
    function authHeaders(token) {
      return token ? { Authorization: 'Bearer ' + token } : {}
    }
    async function rawPost(url, fields) {
      const fd = new FormData()
      Object.keys(fields || {}).forEach((k) => fd.append(k, fields[k]))
      const token = window.localStorage.getItem('token')
      const r = await fetch(url, { method: 'POST', body: fd, headers: authHeaders(token) })
      if (!r.ok) {
        if (r.status === 401) { showToast('登录已过期，请重新登录'); return null }
        const data = await r.json().catch(() => null)
        return data // 仍返回后端 {state:'fail', description}
      }
      return r.json().catch(() => null)
    }
    async function rawGet(url) {
      const token = window.localStorage.getItem('token')
      const r = await fetch(url, { headers: authHeaders(token) })
      if (!r.ok) return null
      return r.json().catch(() => null)
    }

    // fileApi.open 走 api 层（保持契约）
    function fileApiPromise(path) {
      return new Promise((resolve) => {
        fileApi.open(path).then(resolve).catch(() => resolve(null))
      })
    }

    // ---------- 主题/折叠 ----------
    function toggleTheme() {
      theme.value = theme.value === 'light' ? 'dark' : 'light'
      document.documentElement.setAttribute('data-theme', theme.value)
      localStorage.setItem('theme', theme.value)
    }
    function toggleLeft() { leftCollapsed.value = !leftCollapsed.value }

    // ---------- 挂载 ----------
    onMounted(async () => {
      // URL 查询参数 ?project_id=（来自 Dashboard 跳转）、&analyze=1（自动开始分析）
      const params = new URLSearchParams(window.location.search)
      const pid = params.get('project_id')
      if (pid) {
        await openProjectById(parseInt(pid, 10))
        if (params.get('analyze') === '1') {
          // Dashboard"分析"入口：项目就绪后自动启动分析流水线
          analyzeProject()
        }
      }
      setTimeout(() => Prism.highlightAll(), 200)
    })

    return {
      projectId, project, tree, treeLoading, selectedPath, codeLines,
      isEditing, leftCollapsed, theme, isAnalyzing, analysisProgress,
      showReport, reportLoading, reportText, reportArchCounts,
      showTasks, currentTask, toast, fileStats,
      triggerUpload, handleUpload, analyzeProject, loadTree, onSelectFile,
      onAsk, onUpdateLine, onSearch, uploadModifiedCode, openReport, loadReport,
      toggleTheme, toggleLeft,
    }
  },
})
</script>

<style scoped>
.workbench { height: 100vh; display: flex; flex-direction: column; }
.topbar {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
  padding: 0 var(--sp-4); height: var(--topbar-h);
  border-bottom: 1px solid var(--border); background: var(--panel); flex-shrink: 0;
}
.brand { display: flex; align-items: center; gap: 10px; }
.logo {
  width: 30px; height: 30px; border-radius: var(--radius-s);
  background: linear-gradient(135deg, var(--primary), #6c8bff);
  color: #fff; display: flex; align-items: center; justify-content: center;
  font-weight: 700; font-size: var(--fs-s); box-shadow: var(--shadow-1);
}
.title { font-weight: 600; font-size: var(--fs-m); }
.top-actions { display: flex; align-items: center; gap: var(--sp-2); }

.body { flex: 1; display: grid; grid-template-columns: 280px 1fr 320px; min-height: 0; }
.left { border-right: 1px solid var(--border); padding: var(--sp-3); overflow: auto; background: var(--bg); }
.center { padding: var(--sp-3); display: flex; flex-direction: column; gap: var(--sp-3); min-width: 0; position: relative; }
.right { border-left: 1px solid var(--border); padding: var(--sp-3); overflow: auto; background: var(--bg); display: flex; flex-direction: column; gap: var(--sp-3); }
.right .chat { flex: 1; min-height: 240px; height: auto; }

.collapse-toggle {
  position: fixed; left: 8px; top: 64px; z-index: 50;
  width: 20px; height: 44px;
  border: 1px solid var(--border); border-left: none;
  border-radius: 0 var(--radius-s) var(--radius-s) 0;
  background: var(--panel); color: var(--muted); cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}
.collapse-toggle:hover { color: var(--primary); }

.analyze-overlay {
  position: absolute; inset: 0; z-index: 30;
  background: color-mix(in srgb, var(--bg) 78%, transparent);
  backdrop-filter: blur(1px);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--sp-3);
  color: var(--text-secondary); font-size: var(--fs-s);
}

.empty-guide { flex: 1; display: flex; align-items: center; justify-content: center; }
.eg-card {
  text-align: center; padding: var(--sp-6) var(--sp-6);
  border: 1px dashed var(--border-strong); border-radius: var(--radius-m);
  background: var(--panel); max-width: 420px;
}
.eg-icon { font-size: 40px; color: var(--primary); }
.eg-card h3 { margin: 12px 0 6px; }
.eg-card p { color: var(--muted); font-size: var(--fs-s); line-height: 1.6; margin: 0 0 16px; }
.eg-actions { display: flex; gap: var(--sp-2); justify-content: center; }

.toast {
  position: fixed; right: 16px; bottom: 16px;
  background: var(--text); color: var(--bg);
  padding: 10px 14px; border-radius: var(--radius-m);
  font-size: var(--fs-s); box-shadow: var(--shadow-3); z-index: 1100;
}
</style>
