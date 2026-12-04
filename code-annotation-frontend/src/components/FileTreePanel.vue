<template>
  <section class="panel tree-panel">
    <div class="panel-title strong">
      <span>文件浏览</span>
      <button class="icon-btn small" @click="$emit('refresh')" title="刷新文件树"><ReloadOutlined /></button>
    </div>
    <a-spin :spinning="loading" size="small">
      <div class="file-tree">
        <tree-node
          v-for="node in tree"
          :key="node.name"
          :node="node"
          :depth="0"
          :selected-path="selectedPath"
          :file-stats="fileStats"
          @select="onSelect"
        />
        <div v-if="!loading && (!tree || tree.length === 0)" class="empty">
          项目暂无文件<br />请先上传项目
        </div>
      </div>
    </a-spin>
  </section>
</template>

<script>
import { defineComponent, ref } from 'vue'
import { ReloadOutlined } from '@ant-design/icons-vue'
import { Spin as ASpin } from 'ant-design-vue'
import TreeNode from './TreeNode.vue'

export default defineComponent({
  components: { ReloadOutlined, ASpin, TreeNode },
  props: {
    // [{name, type: 'dir'|'file', children: []}]
    tree: { type: Array, default: () => [] },
    selectedPath: { type: String, default: '' },
    // path -> { tagged, total }（覆盖率徽标数据）
    fileStats: { type: Object, default: () => ({}) },
    loading: { type: Boolean, default: false },
  },
  emits: ['select', 'refresh'],
  setup(props, { emit }) {
    const local = ref('')
    function onSelect(path) {
      emit('select', path)
    }
    return { onSelect, local }
  },
})
</script>

<style scoped>
.tree-panel { display: flex; flex-direction: column; min-height: 0; }
.tree-panel :deep(.ant-spin-nested-loading) { overflow: auto; flex: 1; }
</style>
