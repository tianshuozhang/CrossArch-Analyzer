import { postData } from './webpost.js';
import { getData } from './webget.js';
import path from './path.js';

// 项目管理相关API（参数名与后端 request.form.get 对齐）
export const projectApi = {
  // 获取项目列表（POST，无需参数，user_id 从 token 解出）
  getProjectList: () => postData(path.project.getProjectList, {}),

  // 添加项目（上传文件，字段名 file）
  addProject: (formData) => postData(path.project.addProject, formData),

  // 打开项目（project_id）
  openProject: (projectId) => postData(path.project.openProject, { project_id: projectId }),

  // 关闭项目
  closeProject: () => postData(path.project.closeProject, {}),

  // 删除项目（project_id）
  deleteProject: (projectId) => postData(path.project.deleteProject, { project_id: projectId }),

  // 上传项目（multipart，字段名 file）
  uploadProject: (formData) => postData(path.project.uploadProject, formData),

  // 获取项目目录树（GET，project_id）
  getProjectTree: (projectId) => getData(path.project.getProjectTree, { project_id: projectId }),
};

// 分析相关API
export const analysisApi = {
  // 启动分析（project_id）
  analysis: (projectId) => postData(path.analysis.analysis, { project_id: projectId }),

  // 轮询进度（GET，task_id）
  progress: (taskId) => getData(path.analysis.progress, { task_id: taskId }),

  // 取分析结果（project_id, task_id, file_path）
  fetch: (projectId, taskId, filePath) => postData(path.analysis.fetch, {
    project_id: projectId,
    task_id: taskId,
    file_path: filePath || "",
  }),

  // 取消分析（task_id）
  cancel: (taskId) => postData(path.analysis.cancel, { task_id: taskId }),

  // 问答（question）
  ask: (question) => postData(path.analysis.ask, { question: question }),

  // 下载报告（project_id）
  report: (projectId) => postData(path.analysis.report, { project_id: projectId }),

  // 项目统计（后端 POST /Analysis/statistics，rst.arch_lines = {arm, riscv, ...}）
  statistics: (projectId) => postData(path.analysis.statistics, { project_id: projectId }),
};

// 文件相关API
export const fileApi = {
  // 打开文件（file_path）
  open: (filePath) => postData(path.file.open, { file_path: filePath }),

  // 保存文件（file_path, content）
  save: (filePath, content) => postData(path.file.save, { file_path: filePath, content: content }),

  // 撤销最近一次修改（file_path）
  cancel: (filePath) => postData(path.file.cancel, { file_path: filePath }),

  // 关闭文件（file_path）
  close: (filePath) => postData(path.file.close, { file_path: filePath }),
};
