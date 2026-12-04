<template>
  <section class="panel">
    <div class="panel-title strong">
      <span>移植评估</span>
      <select v-model="targetArch" class="arch-select">
        <option value="arm">移植到 ARM</option>
        <option value="riscv">移植到 RISC-V</option>
      </select>
    </div>
    <div class="porting-body">
      <!-- 迁移项：与目标架构不兼容、需重写的行 -->
      <div class="metric">
        <div class="metric-label">需重写行数<span class="hint" title="与目标架构绑定/非通用的行">?</span></div>
        <div class="metric-value">{{ metrics.rewrite }}<small> / {{ metrics.total }} 行</small></div>
      </div>
      <div class="metric">
        <div class="metric-label">目标架构绑定行数</div>
        <div class="metric-value accent">{{ metrics.bound }}</div>
      </div>
      <div class="metric">
        <div class="metric-label">涉及文件数</div>
        <div class="metric-value">{{ metrics.files }}</div>
      </div>
      <div class="metric">
        <div class="metric-label">预估移植工作量</div>
        <div class="metric-value">
          {{ metrics.effort }}<small v-if="metrics.effortUnit"> {{ metrics.effortUnit }}</small>
        </div>
      </div>
      <div class="porting-note">
        基于当前文件标注本地聚合；需重写行 = 目标架构绑定行 + 其他架构专属行（通用代码可直接复用）。
        预估按 30 行/小时重写速率折算。
      </div>
    </div>
  </section>
</template>

<script>
import { defineComponent, ref, computed } from 'vue'

export default defineComponent({
  props: {
    // 当前文件行数据（用于精确统计）
    lines: { type: Array, default: () => [] },
  },
  setup(props) {
    const targetArch = ref('riscv')

    const metrics = computed(() => {
      const total = props.lines.length
      let bound = 0       // 目标架构绑定行
      let otherArch = 0   // 非目标、非通用架构行
      props.lines.forEach((l) => {
        const t = Array.isArray(l.tags) ? l.tags : (typeof l.tags === 'string' && l.tags ? [l.tags] : [])
        if (t.includes(targetArch.value)) bound += 1
        else if (t.some((x) => x === 'arm' || x === 'riscv')) otherArch += 1
      })
      const rewrite = bound + otherArch
      // 涉及文件数：单文件视图下按当前文件是否有需重写行计
      const files = rewrite > 0 ? 1 : 0
      const hours = Math.ceil(rewrite / 30)
      const effort = rewrite === 0 ? 0 : hours
      const effortUnit = rewrite === 0 ? '' : (hours <= 8 ? '小时' : '人天(' + (hours / 8).toFixed(1) + ')')
      return { total, bound, rewrite, files, effort, effortUnit }
    })

    return { targetArch, metrics }
  },
})
</script>

<style scoped>
.arch-select { padding: 2px 8px; border: 1px solid var(--border); border-radius: var(--radius-s); font-size: 12px; background: var(--panel-2); color: var(--text); min-width: 130px; }
.porting-body { padding: var(--sp-3); display: grid; grid-template-columns: 1fr 1fr; gap: var(--sp-3); }
.metric { border: 1px solid var(--border); border-radius: var(--radius-s); padding: var(--sp-3); background: var(--panel-2); }
.metric-label { font-size: var(--fs-xs); color: var(--muted); margin-bottom: 4px; }
.metric-value { font-size: var(--fs-l); font-weight: 700; color: var(--text); font-variant-numeric: tabular-nums; }
.metric-value small { font-size: var(--fs-xs); color: var(--faint); font-weight: 400; }
.accent { color: var(--primary); }
.hint { display: inline-block; margin-left: 4px; width: 14px; height: 14px; line-height: 14px; text-align: center; border: 1px solid var(--border-strong); border-radius: 50%; font-size: 10px; color: var(--faint); cursor: help; }
.porting-note { grid-column: 1 / 3; font-size: var(--fs-xs); color: var(--faint); line-height: 1.6; }
</style>
