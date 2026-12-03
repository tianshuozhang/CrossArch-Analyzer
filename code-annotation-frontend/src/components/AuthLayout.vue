<template>
  <div class="auth-shell">
    <!-- Left brand panel -->
    <div class="auth-brand">
      <div class="brand-mark">
        <span class="mark-badge">C</span>
        <span class="mark-name">CrossArch</span>
      </div>
      <div class="brand-body">
        <h1 class="brand-title">代码架构标注<br />分析平台</h1>
        <p class="brand-slogan">上传 C/C++ 项目，自动完成跨架构代码标注与分析。</p>
        <ul class="brand-features">
          <li><CheckCircleFilled class="feat-icon" /><span>行级架构标注：arm / riscv / common</span></li>
          <li><CheckCircleFilled class="feat-icon" /><span>LLM Agent 驱动的智能分析报告</span></li>
          <li><CheckCircleFilled class="feat-icon" /><span>架构分布可视化与 AI 问答</span></li>
        </ul>
      </div>
      <div class="brand-footer">CrossArch Analyzer · Static + LLM Analysis</div>
    </div>

    <!-- Right form panel -->
    <div class="auth-form-side">
      <div class="auth-card">
        <h2 class="auth-title">{{ title }}</h2>
        <p class="auth-subtitle">{{ subtitle }}</p>
        <slot />
      </div>
      <div class="auth-alt" v-if="$slots.alt"><slot name="alt" /></div>
    </div>
  </div>
</template>

<script>
import { CheckCircleFilled } from '@ant-design/icons-vue'
export default {
  name: 'AuthLayout',
  components: { CheckCircleFilled },
  props: { title: String, subtitle: String },
}
</script>

<style scoped>
.auth-shell {
  display: grid;
  grid-template-columns: minmax(380px, 46%) 1fr;
  min-height: 100vh;
}
.auth-brand {
  background: linear-gradient(160deg, #101a3a 0%, #16224d 55%, #1c2f66 100%);
  color: #e8edf7;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 48px 56px;
  position: relative;
  overflow: hidden;
}
.auth-brand::after {
  content: '';
  position: absolute;
  right: -120px;
  bottom: -120px;
  width: 420px;
  height: 420px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(90, 130, 255, 0.28), transparent 70%);
  pointer-events: none;
}
.brand-mark { display: flex; align-items: center; gap: 12px; }
.mark-badge {
  width: 36px; height: 36px;
  border-radius: 10px;
  background: linear-gradient(135deg, #4d7cff, #7aa2ff);
  color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-weight: 700; font-size: 16px;
  box-shadow: 0 4px 16px rgba(77, 124, 255, 0.4);
}
.mark-name { font-size: 18px; font-weight: 700; letter-spacing: 0.02em; }
.brand-body { max-width: 420px; }
.brand-title { font-size: 32px; line-height: 1.35; font-weight: 700; margin: 0 0 16px; }
.brand-slogan { color: #9fb0d8; font-size: 15px; line-height: 1.7; margin: 0 0 36px; }
.brand-features { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 14px; }
.brand-features li { display: flex; align-items: center; gap: 10px; font-size: 14px; color: #c6d2ec; }
.feat-icon { color: #57c988; font-size: 16px; }
.brand-footer { font-size: 12px; color: #5d6f9e; letter-spacing: 0.04em; }

.auth-form-side {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 24px;
  padding: 48px 32px;
  background: var(--bg, #f7f8fa);
}
[data-theme='dark'] .auth-form-side { background: #0b1220; }
.auth-card {
  width: 100%;
  max-width: 400px;
  background: var(--panel, #fff);
  border: 1px solid var(--border, #e3e6ea);
  border-radius: 14px;
  box-shadow: 0 4px 12px rgba(16, 24, 40, 0.08);
  padding: 32px 28px;
}
[data-theme='dark'] .auth-card { background: #101828; border-color: #243049; box-shadow: none; }
.auth-title { margin: 0 0 6px; font-size: 20px; font-weight: 700; color: var(--text, #1f2328); }
.auth-subtitle { margin: 0 0 24px; font-size: 13px; color: var(--muted, #6b7280); }
.auth-alt { font-size: 13px; color: var(--muted, #6b7280); }

@media (max-width: 900px) {
  .auth-shell { grid-template-columns: 1fr; }
  .auth-brand { display: none; }
}
</style>
