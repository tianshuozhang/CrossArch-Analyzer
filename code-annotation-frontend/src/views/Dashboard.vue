<template>
  <div class="dash">
    <header class="topbar">
      <div class="brand">
        <div class="logo">C</div>
        <div class="title">CrossArch Analyzer</div>
      </div>
      <div class="top-actions">
        <input type="file" id="dash-upload-input" style="display:none" @change="handleUpload" />
        <a-button size="small" @click="triggerUpload"><UploadOutlined />新建项目</a-button>
        <a-tooltip :title="theme === 'light' ? '切换暗色' : '切换亮色'">
          <button class="icon-btn" @click="toggleTheme"><BulbFilled v-if="theme === 'light'" /><BulbOutlined v-else /></button>
        </a-tooltip>
        <header-nav :current="'dashboard'" />
      </div>
    </header>

    <div class="dash-body">
      <!-- 顶部统计条 -->
      <div class="stat-bar">
        <div class="stat-chip">
          <div class="sc-label"><AppstoreOutlined /> 项目总数</div>
          <div class="sc-value">{{ projects.length }}</div>
        </div>
        <div class="stat-chip">
          <div class="sc-label"><ThunderboltOutlined /> 最近分析</div>
          <div class="sc-value sc-text">{{ lastAnalysisText }}</div>
        </div>
        <div class="stat-chip">
          <div class="sc-label"><TagOutlined /> 累计标注行数</div>
          <div class="sc-value">{{ store.taggedTotal }}</div>
        </div>
      </div>

      <!-- 项目卡片网格 -->
      <a-spin :spinning="loading" wrapper-class-name="grid-spin">
        <div v-if="!loading && projects.length === 0" class="empty-guide">
          <div class="eg-card">
            <RocketOutlined class="eg-icon" />
            <h3>还没有项目</h3>
            <p>上传一个 C/C++ 项目（zip 或单文件），系统将进行静态分析 + LLM 行级架构标注，并在工作台中可视化展示。</p>
            <a-button type="primary" @click="triggerUpload"><UploadOutlined />上传第一个项目</a-button>
          </div>
        </div>
        <div v-else class="card-grid">
          <div class="p-card" v-for="p in projects" :key="p.id">
            <div class="p-card-head">
              <span class="p-name" :title="p.name">{{ p.name }}</span>
              <span class="p-time">{{ formatTime(p.modified_time) }}</span>
            </div>
            <!-- 架构分布微型条形图（statistics 接口或本地占位） -->
            <div class="mini-bars">
              <div class="mini-row">
                <span class="mini-label">ARM</span>
                <div class="mini-track"><div class="mini-bar arm" :style="{ width: archOf(p, 'arm') + '%' }"></div></div>
              </div>
              <div class="mini-row">
                <span class="mini-label">RISC-V</span>
                <div class="mini-track"><div class="mini-bar riscv" :style="{ width: archOf(p, 'riscv') + '%' }"></div></div>
              </div>
              <div class="mini-row">
                <span class="mini-label">通用</span>
                <div class="mini-track"><div class="mini-bar common" :style="{ width: archOf(p, 'common') + '%' }"></div></div>
              </div>
            </div>
            <div class="p-card-actions">
              <a-button size="small" type="primary" @click="openProject(p)"><FolderOpenOutlined />打开</a-button>
              <a-tooltip title="进入工作台后点击分析"><a-button size="small" @click="openAndAnalyze(p)"><ThunderboltOutlined />分析</a-button></a-tooltip>
              <a-button size="small" danger @click="deleteProject(p)"><DeleteOutlined />删除</a-button>
            </div>
          </div>
          <!-- 新建项目引导卡 -->
          <div class="p-card new-card" @click="triggerUpload">
            <PlusOutlined class="new-icon" />
            <div class="new-text">上传新项目</div>
            <div class="new-hint">支持 .zip 或单文件</div>
          </div>
        </div>
      </a-spin>
    </div>

    <div class="toast" v-if="toast.visible">{{ toast.text }}</div>
  </div>
</template>

<script>
import { defineComponent, ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { message, Modal as AModal, Spin as ASpin, Button as AButton, Tooltip as ATooltip } from 'ant-design-vue'
import {
  UploadOutlined, BulbFilled, BulbOutlined, AppstoreOutlined, ThunderboltOutlined,
  TagOutlined, FolderOpenOutlined, DeleteOutlined, RocketOutlined, PlusOutlined,
} from '@ant-design/icons-vue'
import HeaderNav from '@/components/HeaderNav.vue'
import { projectApi } from '@/api/projectApi.js'
import { store } from '@/store.js'

export default defineComponent({
  components: {
    HeaderNav, ASpin, AButton, ATooltip,
    UploadOutlined, BulbFilled, BulbOutlined, AppstoreOutlined, ThunderboltOutlined,
    TagOutlined, FolderOpenOutlined, DeleteOutlined, RocketOutlined, PlusOutlined,
  },
  setup() {
    const router = useRouter()
    const projects = ref([])
    const loading = ref(true)
    // 项目统计缓存：id -> {arm, riscv, common}（后端 statistics 或本地占位 null）
    const statsMap = ref({})
    const theme = ref(localStorage.getItem('theme') || 'light')
    document.documentElement.setAttribute('data-theme', theme.value)

    const toast = reactive({ visible: false, text: '' })
    let toastTimer = null
    function showToast(text) {
      toast.text = text
      toast.visible = true
      clearTimeout(toastTimer)
      toastTimer = setTimeout(() => { toast.visible = false }, 2200)
    }

    const lastAnalysisText = computed(() => {
      const la = store.lastAnalysis
      if (!la) return '—'
      const t = new Date(la.time)
      const today = new Date()
      const sameDay = t.toDateString() === today.toDateString()
      return sameDay ? `${la.name}（今天）` : `${la.name}`
    })

    async function loadProjects() {
      loading.value = true
      try {
        const res = await projectApi.getProjectList()
        if (res.state === 'success') {
          projects.value = (res.rst && res.rst.list) || []
          loadStats()
        } else {
          projects.value = []
          showToast((res && res.description) || '获取项目列表失败')
        }
      } catch (_) {
        projects.value = []
        showToast('获取项目列表失败')
      } finally {
        loading.value = false
      }
    }

    async function loadStats() {
      // 逐项目调 Analysis/statistics（POST）取 arch_lines；fail 则本地占位（null → 均分展示为 0）
      for (const p of projects.value.slice(0, 12)) {
        try {
          const res = await projectApi.statistics(p.id)
          if (res && res.state === 'success' && res.rst) {
            const al = res.rst.arch_lines || {}
            // 其余架构列（loong/mips/powerpc/x86）并入 other 视角
            const other = (al.loong || 0) + (al.mips || 0) + (al.powerpc || 0) + (al.x86 || 0)
            statsMap.value[p.id] = {
              arm: al.arm || 0,
              riscv: al.riscv || 0,
              common: other,
            }
          } else {
            statsMap.value[p.id] = null
          }
        } catch (_) {
          statsMap.value[p.id] = null
        }
      }
      // 触发响应式更新
      statsMap.value = { ...statsMap.value }
    }

    function archOf(p, arch) {
      const s = statsMap.value[p.id]
      if (!s) return 0
      const sum = Math.max(1, s.arm + s.riscv + s.common)
      return Math.round((s[arch] / sum) * 100)
    }

    function formatTime(t) {
      if (!t) return ''
      try { return new Date(t).toLocaleString('zh-CN', { hour12: false }) } catch (_) { return t }
    }

    // ---------- 操作 ----------
    function triggerUpload() {
      const el = document.getElementById('dash-upload-input')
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
          message.success(`项目 ${f.name} 上传成功`)
          await loadProjects()
        } else {
          showToast((res && res.description) || '上传失败')
        }
      } catch (_) {
        hide()
        showToast('上传失败（网络异常）')
      }
    }

    async function openProject(p) {
      try {
        const res = await projectApi.openProject(p.id)
        if (res.state === 'success') {
          router.push({ path: '/workbench', query: { project_id: p.id } })
        } else {
          showToast((res && res.description) || '打开项目失败')
        }
      } catch (_) {
        showToast('打开项目失败')
      }
    }
    function openAndAnalyze(p) {
      router.push({ path: '/workbench', query: { project_id: p.id, analyze: '1' } })
    }

    function deleteProject(p) {
      AModal.confirm({
        title: '删除项目',
        content: `确定要删除项目「${p.name}」吗？此操作不可恢复。`,
        okText: '删除',
        okType: 'danger',
        onOk: async () => {
          try {
            const res = await projectApi.deleteProject(p.id)
            if (res.state === 'success') {
              message.success(`项目 ${p.name} 已删除`)
              await loadProjects()
            } else {
              showToast((res && res.description) || '删除项目失败')
            }
          } catch (_) {
            showToast('删除项目失败')
          }
        },
      })
    }

    function toggleTheme() {
      theme.value = theme.value === 'light' ? 'dark' : 'light'
      document.documentElement.setAttribute('data-theme', theme.value)
      localStorage.setItem('theme', theme.value)
    }

    onMounted(loadProjects)

    return {
      store, projects, loading, theme, toast, lastAnalysisText,
      archOf, formatTime, triggerUpload, handleUpload,
      openProject, openAndAnalyze, deleteProject, toggleTheme,
    }
  },
})
</script>

<style scoped>
.dash { height: 100vh; display: flex; flex-direction: column; }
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

.dash-body { flex: 1; overflow: auto; padding: var(--sp-4); background: var(--bg); }

.stat-bar { display: flex; gap: var(--sp-3); margin-bottom: var(--sp-4); flex-wrap: wrap; }
.stat-chip {
  flex: 1; min-width: 180px;
  background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius-m);
  padding: var(--sp-3) var(--sp-4); box-shadow: var(--shadow-1);
}
.sc-label { color: var(--muted); font-size: var(--fs-xs); display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
.sc-value { font-size: var(--fs-l); font-weight: 700; font-variant-numeric: tabular-nums; }
.sc-text { font-size: var(--fs-s); font-weight: 500; }

.grid-spin { display: block; }
.card-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: var(--sp-3);
}
.p-card {
  background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius-m);
  padding: var(--sp-3) var(--sp-4); box-shadow: var(--shadow-1);
  display: flex; flex-direction: column; gap: var(--sp-2);
  transition: box-shadow 0.15s ease, border-color 0.15s ease;
}
.p-card:hover { box-shadow: var(--shadow-2); border-color: var(--border-strong); }
.p-card-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--sp-2); }
.p-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.p-time { font-size: var(--fs-xs); color: var(--faint); flex-shrink: 0; }

.mini-bars { display: flex; flex-direction: column; gap: 4px; }
.mini-row { display: grid; grid-template-columns: 48px 1fr; align-items: center; gap: var(--sp-2); }
.mini-label { font-size: 10px; color: var(--faint); }
.mini-track { height: 6px; background: var(--panel-2); border-radius: var(--radius-pill); overflow: hidden; }
.mini-bar { height: 100%; border-radius: var(--radius-pill); }
.mini-bar.arm { background: var(--arm); }
.mini-bar.riscv { background: var(--riscv); }
.mini-bar.common { background: #b0b0b0; }

.p-card-actions { display: flex; gap: var(--sp-1); margin-top: auto; }

.new-card {
  border: 1px dashed var(--border-strong); align-items: center; justify-content: center;
  cursor: pointer; text-align: center; color: var(--muted); min-height: 150px;
}
.new-card:hover { border-color: var(--primary); color: var(--primary); }
.new-icon { font-size: 26px; }
.new-text { font-weight: 600; }
.new-hint { font-size: var(--fs-xs); color: var(--faint); }

.empty-guide { display: flex; align-items: center; justify-content: center; padding: var(--sp-6) 0; }
.eg-card {
  text-align: center; padding: var(--sp-6);
  border: 1px dashed var(--border-strong); border-radius: var(--radius-m);
  background: var(--panel); max-width: 420px;
}
.eg-icon { font-size: 40px; color: var(--primary); }
.eg-card h3 { margin: 12px 0 6px; }
.eg-card p { color: var(--muted); font-size: var(--fs-s); line-height: 1.6; margin: 0 0 16px; }

.toast {
  position: fixed; right: 16px; bottom: 16px;
  background: var(--text); color: var(--bg);
  padding: 10px 14px; border-radius: var(--radius-m);
  font-size: var(--fs-s); box-shadow: var(--shadow-3); z-index: 1100;
}
</style>
