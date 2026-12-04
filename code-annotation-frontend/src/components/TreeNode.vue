<template>
  <div class="tree-node-wrap">
    <div
      class="node-label"
      :class="{ active: selectedPath === node.__path }"
      :style="{ paddingLeft: (depth * 12 + 8) + 'px' }"
      @click="onClick"
    >
      <span class="node-icon" v-if="node.type === 'dir'">
        <FolderOpenOutlined v-if="expanded" /><FolderOutlined v-else />
      </span>
      <span class="node-icon" v-else><FileTextOutlined /></span>
      <span class="node-name">{{ node.name }}</span>
      <span
        v-if="node.type === 'file' && coverage !== null"
        class="cov-badge"
        :class="covClass"
        :title="`标注覆盖率 ${coverage}%`"
      >{{ coverage }}%</span>
    </div>
    <div v-if="node.type === 'dir' && expanded && node.children && node.children.length" class="node-children">
      <tree-node
        v-for="child in node.children"
        :key="child.name"
        :node="child"
        :depth="depth + 1"
        :selected-path="selectedPath"
        :file-stats="fileStats"
        @select="$emit('select', $event)"
      />
    </div>
  </div>
</template>

<script>
import { defineComponent, ref, computed } from 'vue'

import { FolderOpenOutlined, FolderOutlined, FileTextOutlined } from '@ant-design/icons-vue'

export default defineComponent({
  name: 'TreeNode',
  components: { FolderOpenOutlined, FolderOutlined, FileTextOutlined },
  props: {
    node: Object,
    depth: { type: Number, default: 0 },
    selectedPath: { type: String, default: '' },
    fileStats: { type: Object, default: () => ({}) },
  },
  emits: ['select'],
  setup(props, { emit }) {
    const expanded = ref(props.depth === 0)
    const coverage = computed(() => {
      const st = props.fileStats && props.fileStats[props.node.__path]
      if (!st || !st.total) return null
      return Math.round((st.tagged / st.total) * 100)
    })
    const covClass = computed(() => {
      const c = coverage.value
      if (c === null) return ''
      if (c >= 60) return 'cov-high'
      if (c >= 20) return 'cov-mid'
      return 'cov-low'
    })
    function onClick() {
      if (props.node.type === 'dir') {
        expanded.value = !expanded.value
      } else if (props.node.__path) {
        emit('select', props.node.__path)
      }
    }
    return { expanded, coverage, covClass, onClick }
  },
})
</script>

<style scoped>
.cov-badge {
  margin-left: auto;
  flex-shrink: 0;
  font-size: 10px;
  padding: 0 6px;
  height: 16px;
  line-height: 16px;
  border-radius: var(--radius-pill);
  font-variant-numeric: tabular-nums;
}
.cov-high { background: var(--arm-soft); color: var(--tag-arm-fg); }
.cov-mid { background: var(--riscv-soft); color: var(--tag-riscv-fg); }
.cov-low { background: var(--panel-2); color: var(--faint); }
.node-label.active .cov-badge { background: rgba(255,255,255,0.25); color: #fff; }
</style>
