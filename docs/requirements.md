# CrossArch Analyzer 产品需求与设计（2026-12-04 重构版）

## 一、用户画像与场景分析

| 用户 | 场景 | 核心诉求 | 对应功能 |
|---|---|---|---|
| 嵌入式工程师 | 驱动/内核模块移植（x86→RISCV 等） | 定位架构绑定代码、评估移植工作量 | 行级标注 + 移植评估面板 + 移植前后对比 |
| 架构师/Tech Lead | 架构审查、合规检查、汇报 | 项目架构分布全貌、专业报告 | Dashboard + 图表化报告页 |
| 开源贡献者 | 理解陌生 C/C++ 项目 | 快速找到架构热点文件 | 文件树覆盖率徽标 + 热点排序 |
| QA | 验证移植正确性 | 对比移植前后标注变化 | compare 接口 + diff 视图 |
| 管理员 | 多用户项目管理 | 用户/项目一览 | 管理面板 |

## 二、信息架构

```
├─ 登录/注册/游客（自动临时账号）
├─ Dashboard（首页）
│   ├─ 项目卡片（架构分布微型图、最近分析时间、快捷操作）
│   ├─ 全局统计（项目数/累计标注行数/最近任务）
│   └─ 新建项目引导卡
├─ 工作台 Workbench（拆分自原 Preview 巨石组件）
│   ├─ FileTreePanel（文件树 + 覆盖率徽标）
│   ├─ CodePanel（代码标注 + 架构筛选 chips + 函数跳转）
│   ├─ StatsPanel（架构分布统计）
│   ├─ ChatPanel（AI 问答，带记忆/工具环）
│   ├─ AnalysisReportModal（图表化 + Markdown 报告）
│   └─ 移植评估面板（目标架构 → 工作量预估）
├─ 任务中心（当前进度 + 会话内历史）
└─ 管理面板（用户项目）
```

## 三、后端新增接口契约

| 接口 | 方法/参数 | 返回 rst |
|---|---|---|
| /Analysis/statistics | POST project_id | {arch_lines, total_lines, tagged_files, per_file[]} |
| /Analysis/compare | POST project_id_a, project_id_b | {a, b, delta, files_only_in_a/b} |
| /Analysis/report_data | POST project_id | {report_text, statistics} |
| /Analysis/tasks | GET | {list: [{task_id, project_id, progress, created_at}]} |
| /Project/dashboard | POST | {projects(+统计摘要), recent_tasks} |

统一响应 {state:'success'|'fail', description, rst}，JWT Bearer 鉴权。

## 四、既有链路（E2E 已验证，重构中必须保持）

- 登录 token（localStorage）→ Authorization 头
- 顶栏上传 Project/upload → currentProjectId → 分析三步流（analysis/progress 轮询/fetch）
- 聊天 Analysis/ask；文件 File/open(file_path)→file_data.tag_data
- 行级标注渲染 applyAnnotations

## 五、质量红线

- 前端组件 <500 行；npm run build 必须通过
- test_browser_e2e.py（8 项）全部保持通过
- git main 持续提交；legacy 分支保留旧版
