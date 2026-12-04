let Ip = "/api/";

let path = {
  website: {
    register: Ip + "User/register",
    login: Ip + "User/login",
    modifyPW: Ip + "User/modify_password",
  },
  project: {
    // 项目管理相关API（与后端 app/Project/routes.py 对齐）
    getProjectList: Ip + "Project/get_project_list",
    addProject: Ip + "Project/add",
    openProject: Ip + "Project/open",
    closeProject: Ip + "Project/close",
    deleteProject: Ip + "Project/delete",
    uploadProject: Ip + "Project/upload",
    getProjectTree: Ip + "Project/get_tree",
  },
  analysis: {
    // 分析相关API（与后端 app/Analysis/routes.py 对齐）
    analysis: Ip + "Analysis/analysis",
    progress: Ip + "Analysis/progress",
    fetch: Ip + "Analysis/fetch",
    cancel: Ip + "Analysis/cancel",
    ask: Ip + "Analysis/ask",
    report: Ip + "Analysis/report",
    // 项目级统计（新接口；若后端未实现返回 fail，前端用本地聚合占位）
    statistics: Ip + "Analysis/statistics",
  },
  file: {
    // 文件相关API（与后端 app/File/routes.py 对齐）
    open: Ip + "File/open",
    save: Ip + "File/save",
    cancel: Ip + "File/cancel",
    close: Ip + "File/close",
  },
  graph: {
    getGraphList: Ip + "Graph/get_list",
    getGraph: Ip + "Graph/get_graph",
  },
  archTag: {
    modify: Ip + "ArchTag/modify",
  },
};
export default path;
