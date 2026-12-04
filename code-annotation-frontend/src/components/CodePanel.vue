<template>
  <section class="code panel">
    <div class="code-toolbar">
      <div class="path">{{ filePath || '未选择文件' }}</div>
      <div class="arch-chips">
        <button
          v-for="c in archChips"
          :key="c.value"
          class="chip"
          :class="[c.value, { active: archFilter === c.value }]"
          @click="archFilter = c.value"
        >{{ c.label }}<span class="chip-count">{{ countFor(c.value) }}</span></button>
      </div>
      <div class="tools">
        <a-input
          v-model:value="searchRaw"
          size="small"
          class="search"
          style="width:170px"
          placeholder="搜索代码关键字"
          @keyup.enter="$emit('search', searchRaw)"
        ><template #suffix><SearchOutlined class="muted" /></template></a-input>
        <button class="icon-btn" @click="fontDown" title="缩小字号"><FontSizeOutlined /></button>
        <button class="icon-btn" @click="fontUp" title="放大字号"><FontSizeOutlined style="transform:scale(1.25)" /></button>
        <button class="icon-btn" @click="copyCode" title="复制代码"><CopyOutlined /></button>
        <button class="icon-btn" :class="{ active: isEditing }" @click="$emit('toggle-edit')" title="编辑"><EditOutlined /></button>
        <button v-if="isEditing" class="icon-btn primary-btn" :disabled="busy" @click="$emit('save-code')" title="上传修改"><CloudUploadOutlined /></button>
      </div>
    </div>
    <div class="code-view" :style="{ fontSize: fontSize + 'px' }">
      <div class="code-lines">
        <div v-for="(line, i) in visibleLines" :key="line.no" class="code-line" :class="lineClass(line)">
          <div class="label" :class="labelClass(line)" :style="{ backgroundColor: line.tagColor || '' }">
            <span v-if="!isEditing">{{ lineLabel(line) }}</span>
            <select v-else :value="tagOf(line)" @change="changeTags(line.__i, $event.target.value)" class="tag-select">
              <option value="">无标签</option>
              <option value="arm">arm</option>
              <option value="riscv">riscv</option>
              <option value="common">通用</option>
              <option value="custom">自定义</option>
            </select>
            <input v-if="isEditing && tagOf(line) === 'custom'" v-model="line.customTag" placeholder="自定义标签" class="custom-tag-input" />
          </div>
          <div class="gutter">{{ line.no }}</div>
          <div v-if="isEditing" class="code-editable" contenteditable="true" @input="updateLine(line.__i, $event.target.textContent)">{{ line.text }}</div>
          <pre v-else class="content"><code>{{ line.text }}</code></pre>
        </div>
        <div v-if="lines.length === 0" class="empty">{{ filePath ? '未匹配到结果' : '在左侧选择一个文件查看代码' }}</div>
      </div>
    </div>
  </section>
</template>

<script>
import { defineComponent, ref, computed, watch } from 'vue'
import Prism from 'prismjs'
import {
  SearchOutlined, FontSizeOutlined, CopyOutlined, EditOutlined, CloudUploadOutlined,
} from '@ant-design/icons-vue'
import { Input as AInput } from 'ant-design-vue'
import { message } from 'ant-design-vue'

const ARCHS = ['arm', 'riscv', 'common']

export default defineComponent({
  components: { SearchOutlined, FontSizeOutlined, CopyOutlined, EditOutlined, CloudUploadOutlined, AInput },
  props: {
    filePath: { type: String, default: '' },
    // [{ text, tags: []|'', customTag, tagColor, type, fn }]
    lines: { type: Array, default: () => [] },
    isEditing: { type: Boolean, default: false },
    busy: { type: Boolean, default: false },
  },
  emits: ['toggle-edit', 'save-code', 'search', 'update-lines'],
  setup(props, { emit }) {
    const fontSize = ref(14)
    const searchRaw = ref('')
    const search = ref('')
    const archFilter = ref('all')

    watch(searchRaw, (v) => { search.value = v })

    const archChips = [
      { value: 'all', label: '全部' },
      { value: 'arm', label: 'ARM' },
      { value: 'riscv', label: 'RISC-V' },
      { value: 'common', label: '通用' },
    ]

    function tagList(line) {
      if (Array.isArray(line.tags)) return line.tags
      if (typeof line.tags === 'string') return line.tags ? [line.tags] : []
      return []
    }
    function tagOf(line) {
      return tagList(line)[0] || ''
    }
    function countFor(arch) {
      if (arch === 'all') return props.lines.filter((l) => tagList(l).length).length
      return props.lines.filter((l) => tagList(l).includes(arch)).length
    }

    const visibleLines = computed(() => {
      let out = props.lines.map((l, i) => ({ ...l, no: i + 1, __i: i }))
      if (archFilter.value !== 'all') {
        out = out.filter((l) => tagList(l).includes(archFilter.value))
      }
      const q = (search.value || '').trim().toLowerCase()
      if (q) out = out.filter((l) => (l.text || '').toLowerCase().includes(q))
      return out
    })

    function lineClass(line) {
      const t = tagList(line)
      if (t.includes('arm')) return 'line-arm'
      if (t.includes('riscv')) return 'line-riscv'
      return ''
    }
    function labelClass(line) {
      const t = tagOf(line)
      if (t === 'arm') return 'label-arm'
      if (t === 'riscv') return 'label-riscv'
      if (t === 'common') return 'label-common'
      if (t === 'custom' && line.customTag) return 'label-custom'
      return 'label-empty'
    }
    function lineLabel(line) {
      const t = tagOf(line)
      if (!t) return ''
      if (t === 'common') return '通用'
      if (t === 'custom') return line.customTag || '自定义'
      return t
    }

    function changeTags(idx, val) {
      emit('update-lines', { index: idx, tags: val })
    }
    function updateLine(idx, text) {
      emit('update-lines', { index: idx, text: text })
    }
    function fontUp() { fontSize.value = Math.min(22, fontSize.value + 1) }
    function fontDown() { fontSize.value = Math.max(10, fontSize.value - 1) }
    function copyCode() {
      const text = props.lines.map((l) => l.text).join('\n')
      navigator.clipboard && navigator.clipboard.writeText(text)
      message.success('已复制当前代码')
    }

    watch(() => props.lines, () => {
      // Prism 高亮需要在 DOM 更新后
      setTimeout(() => Prism.highlightAllUnder(document.querySelector('.code-view') || document), 0)
    }, { deep: false })

    return {
      fontSize, searchRaw, archFilter, archChips, visibleLines,
      lineClass, labelClass, lineLabel, tagOf, tagList, countFor,
      changeTags, updateLine, fontUp, fontDown, copyCode,
    }
  },
})
</script>

<style scoped>
.code { flex: 1; min-height: 0; }
.arch-chips { display: flex; gap: var(--sp-1); align-items: center; }
.chip {
  display: inline-flex; align-items: center; gap: 4px;
  height: 22px; padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--panel-2);
  color: var(--muted);
  font-size: var(--fs-xs);
  cursor: pointer;
  transition: all 0.15s ease;
}
.chip:hover { color: var(--text); border-color: var(--border-strong); }
.chip.active { background: var(--primary); color: #fff; border-color: var(--primary); }
.chip-count { font-variant-numeric: tabular-nums; opacity: 0.8; }
.chip.arm:not(.active) { color: var(--tag-arm-fg); }
.chip.riscv:not(.active) { color: var(--tag-riscv-fg); }
.icon-btn.primary-btn { color: var(--primary); border-color: var(--primary); }
.muted { color: var(--muted); }
.custom-tag-input { font-size: 11px; padding: 2px 4px; border: 1px solid var(--border-strong); border-radius: 2px; margin-left: 4px; width: 100px; background: var(--panel); color: var(--text); }
.tag-select { font-size: 11px; padding: 2px 4px; border: 1px solid var(--border-strong); border-radius: 2px; background: var(--panel); color: var(--text); }
</style>
