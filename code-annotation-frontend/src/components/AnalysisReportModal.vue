<template>
  <a-modal
    :open="open"
    title="分析报告"
    width="760px"
    :footer="null"
    @cancel="$emit('update:open', false)"
  >
    <a-spin :spinning="loading">
      <div v-if="!loading">
        <!-- 架构分布图 -->
        <h4 class="sub">架构分布</h4>
        <div class="bar-chart" v-if="archRows.length">
          <div class="bar-row" v-for="b in archRows" :key="b.key">
            <div class="bar-label">{{ b.label }}</div>
            <div class="bar-track"><div class="bar" :style="{ width: b.percent + '%', background: b.color }"></div></div>
            <div class="bar-count">{{ b.count }}</div>
          </div>
        </div>
        <div v-else class="empty">暂无标注数据（该项目可能没有架构绑定代码）</div>

        <!-- LLM 文字报告（Markdown 渲染） -->
        <h4 class="sub">文字分析报告</h4>
        <div v-if="reportText" class="md-body" v-html="renderedMd"></div>
        <div v-else class="empty">暂无文字报告</div>
      </div>
    </a-spin>
    <div class="footer-row">
      <a-button @click="downloadText" :disabled="!reportText">下载报告文本</a-button>
      <a-button type="primary" @click="$emit('update:open', false)">关闭</a-button>
    </div>
  </a-modal>
</template>

<script>
import { defineComponent, ref, computed, watch } from 'vue'
import { Spin as ASpin, Button as AButton, Modal as AModal } from 'ant-design-vue'

// 极简 Markdown → HTML（标题/粗体/行内代码/列表/段落），无需引第三方库
function renderMarkdown(text) {
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const lines = String(text).split('\n')
  const out = []
  let inList = false
  const closeList = () => { if (inList) { out.push('</ul>'); inList = false } }
  for (let raw of lines) {
    const line = esc(raw)
    if (/^\s*#{1,6}\s+/.test(line)) {
      closeList()
      const m = line.match(/^\s*(#{1,6})\s+(.*)$/)
      const level = Math.min(m[1].length + 2, 6)
      out.push(`<h${level}>${m[2]}</h${level}>`)
    } else if (/^\s*[-*]\s+/.test(line)) {
      if (!inList) { out.push('<ul>'); inList = true }
      out.push('<li>' + line.replace(/^\s*[-*]\s+/, '') + '</li>')
    } else if (/^\s*$/.test(line)) {
      closeList()
    } else {
      closeList()
      out.push('<p>' + line + '</p>')
    }
  }
  closeList()
  // 行内格式（在已转义文本上做安全的替换）
  return out
    .join('')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
}

export default defineComponent({
  components: { ASpin, AButton, AModal },
  props: {
    open: { type: Boolean, default: false },
    // 架构行计数 { arm, riscv, common }
    archCounts: { type: Object, default: null },
    // LLM 报告文本
    reportText: { type: String, default: '' },
    loading: { type: Boolean, default: false },
    projectName: { type: String, default: '' },
  },
  emits: ['update:open'],
  setup(props) {
    const archRows = computed(() => {
      const c = props.archCounts || {}
      const arm = c.arm || 0, riscv = c.riscv || 0, common = c.common || 0
      const sum = Math.max(1, arm + riscv + common)
      if (arm + riscv + common === 0) return []
      return [
        { key: 'arm', label: 'ARM', count: arm, percent: Math.round((arm / sum) * 100), color: 'var(--arm)' },
        { key: 'riscv', label: 'RISC-V', count: riscv, percent: Math.round((riscv / sum) * 100), color: 'var(--riscv)' },
        { key: 'common', label: '通用', count: common, percent: Math.round((common / sum) * 100), color: '#b0b0b0' },
      ]
    })
    const renderedMd = computed(() => (props.reportText ? renderMarkdown(props.reportText) : ''))
    function downloadText() {
      const blob = new Blob([props.reportText], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = (props.projectName || 'report') + '.report.txt'
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    }
    return { archRows, renderedMd, downloadText }
  },
})
</script>

<style scoped>
.sub { margin: 16px 0 8px; font-size: 14px; color: var(--text); }
.footer-row { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.md-body { border: 1px solid var(--border); border-radius: var(--radius-s); padding: var(--sp-3) var(--sp-4); max-height: 300px; overflow: auto; font-size: var(--fs-s); line-height: 1.7; color: var(--text-secondary); }
.md-body :deep(h3), .md-body :deep(h4), .md-body :deep(h5) { color: var(--text); margin: 10px 0 4px; }
.md-body :deep(ul) { padding-left: 20px; margin: 4px 0; }
.md-body :deep(code) { background: var(--panel-2); border-radius: 3px; padding: 1px 4px; font-family: var(--font-code); font-size: 12px; }
</style>
