<template>
  <section class="panel">
    <div class="panel-title strong">
      <span>分类结果统计</span>
      <select v-model="statType" class="stat-type-select">
        <option value="architecture">架构分布统计</option>
        <option value="function">函数级别统计</option>
      </select>
    </div>
    <div class="bar-chart">
      <div class="bar-row" v-for="b in bars" :key="b.key">
        <div class="bar-label">{{ b.label }}</div>
        <div class="bar-track"><div class="bar" :style="{ width: b.percent + '%', background: b.color }"></div></div>
        <div class="bar-count">{{ b.count }}</div>
      </div>
      <div class="bar-note">总行数：{{ total }}；有标签行：{{ tagged }}</div>
    </div>
  </section>
</template>

<script>
import { defineComponent, ref, computed } from 'vue'

export default defineComponent({
  props: {
    // [{ text, tags }]
    lines: { type: Array, default: () => [] },
  },
  setup(props) {
    const statType = ref('architecture')

    function tagList(l) {
      if (Array.isArray(l.tags)) return l.tags
      if (typeof l.tags === 'string') return l.tags ? [l.tags] : []
      return []
    }

    const total = computed(() => props.lines.length)
    const tagged = computed(() => props.lines.filter((l) => tagList(l).length).length)

    const bars = computed(() => {
      if (statType.value === 'function') {
        const funcs = props.lines.filter((l) => l.type === 'function')
        const mk = (arch) => funcs.filter((l) => tagList(l).includes(arch)).length
        const c = { arm: mk('arm'), riscv: mk('riscv'), common: mk('common') }
        const sum = Math.max(1, c.arm + c.riscv + c.common)
        return [
          { key: 'f-arm', label: 'ARM函数', count: c.arm, percent: Math.round((c.arm / sum) * 100), color: 'var(--arm)' },
          { key: 'f-riscv', label: 'RISC-V函数', count: c.riscv, percent: Math.round((c.riscv / sum) * 100), color: 'var(--riscv)' },
          { key: 'f-common', label: '通用函数', count: c.common, percent: Math.round((c.common / sum) * 100), color: '#b0b0b0' },
        ]
      }
      const mk = (arch) => props.lines.filter((l) => tagList(l).includes(arch)).length
      const c = { arm: mk('arm'), riscv: mk('riscv'), common: mk('common') }
      const sum = Math.max(1, c.arm + c.riscv + c.common)
      return [
        { key: 'arm', label: 'ARM', count: c.arm, percent: Math.round((c.arm / sum) * 100), color: 'var(--arm)' },
        { key: 'riscv', label: 'RISC-V', count: c.riscv, percent: Math.round((c.riscv / sum) * 100), color: 'var(--riscv)' },
        { key: 'common', label: '通用', count: c.common, percent: Math.round((c.common / sum) * 100), color: '#b0b0b0' },
      ]
    })

    return { statType, bars, total, tagged }
  },
})
</script>

<style scoped>
.stat-type-select { padding: 2px 8px; border: 1px solid var(--border); border-radius: var(--radius-s); font-size: 12px; background: var(--panel-2); color: var(--text); min-width: 120px; }
</style>
