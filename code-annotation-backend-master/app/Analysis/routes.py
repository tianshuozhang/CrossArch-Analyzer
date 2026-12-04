from app.Analysis import Analysis
from flask import jsonify, request, send_file
import os, shutil, json, time


from utils.token import token_required
from utils.file import execute_read_file_data
from utils.path import *
from utils.zip import *
from utils.analysis import execute_analysis, execute_ask, _running_analysis_threads, _threads_lock
from utils.statistics import aggregate_project_statistics
from db.db_project import ProjectDB

project_db = ProjectDB()

from db.db_user import UserDB
from db.db_task import TaskDB
from db.db_relation import RelationDB
from db.db_file import FileDB
from db.db_visualData import VisualizationDataDB

user_db = UserDB()
task_db = TaskDB()
relation_db = RelationDB()
file_db = FileDB()
graph_db = VisualizationDataDB()


@Analysis.route("/cancel", methods=["POST"])
@token_required
def cancel_task(user_id: int):
    # === 1. 获取任务ID ===
    task_id = request.args.get("task_id")
    if not task_id:
        return (
            jsonify({"state": "failed", "description": "请提供任务ID", "rst": {}}),
            400,
        )
    task_id = int(task_id)

    # === 2. 检查任务是否存在 ===
    if task_db.get_task_progress(task_id) is None:
        return (
            jsonify({"state": "failed", "description": "任务不存在", "rst": {}}),
            404,
        )

    # === 3. 设置任务取消，并等待工作线程结束（协调 race） ===
    task_db.set_task_killed(task_id)
    with _threads_lock:
        thread = _running_analysis_threads.get(task_id)
    if thread is not None:
        thread.join(timeout=30)
        if thread.is_alive():
            # 工作线程卡在 LLM 调用等长操作上，无法立刻取消
            return (
                jsonify(
                    {
                        "state": "failed",
                        "description": "任务取消超时，请稍后重试",
                        "rst": {},
                    }
                ),
                400,
            )
    # 兜底：等待 killed 标志被工作线程（check_and_update）清理
    for _ in range(30):
        if not task_db.get_task_killed(task_id):
            break
        time.sleep(0.5)
    else:
        return (
            jsonify({"state": "failed", "description": "任务取消超时", "rst": {}}),
            400,
        )
    # === 4. 清理任务资源（工作线程已退出，无竞态） ===
    shutil.rmtree(path_dir_analysis_task(user_id, task_id), ignore_errors=True)
    task_db.delete_task(task_id)

    return (
        jsonify(
            {
                "state": "success",
                "description": "成功取消",
                "rst": {},
            }
        ),
        200,
    )


@Analysis.route("/progress", methods=["GET"])
@token_required
def get_progress(user_id: int):
    # === 1. 获取任务ID ===
    task_id = request.args.get("task_id")
    task_id = int(task_id)
    # === 2. 获取任务进度 ===
    progress = task_db.get_task_progress(task_id)
    if progress is None:
        return (
            jsonify({"state": "failed", "description": "任务不存在", "rst": {}}),
            404,
        )

    # === 3. 返回任务进度 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "success",
                "rst": {"progress": progress},
            }
        ),
        200,
    )


@Analysis.route("/ask", methods=["POST"])
@token_required
def ask(user_id: int):
    # === 1. 获取用户提问的内容，以及当前打开的文件路径 ===
    question = request.form.get("question")
    if not question:
        return (
            jsonify({"state": "failed", "description": "请提供问题", "rst": {}}),
            400,
        )

    # === 2. 获取当前打开的项目路径 ===
    opened_project_id = user_db.get_opened_project_id(user_id)

    # === 3. 启动分析任务 ===
    # 没有打开项目时降级为通用问答（ask() 内部注入空上下文），
    # 而不是拒绝 —— 前端聊天在没有项目时也能问通用架构问题
    answer = execute_ask(question, user_id)

    # === 4. 答案中，如果graph非空，那么保存graph到打开目录里 ===
    if answer["graph"]:
        graph_id = graph_db.add_visualization_data(
            natural_language_requirement=question,
            title=answer["graph"]["title"],
            project_id=opened_project_id,
        )
        with open(
            path_file_open_graph_item(user_id=user_id, graph_id=graph_id), "w"
        ) as f:
            json.dump(answer["graph"]["option"], f)

    # === 5. 返回答案 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "success",
                "rst": {"answer": answer["response"], "graph": answer["graph"]},
            }
        ),
        200,
    )


@Analysis.route("/fetch", methods=["POST"])
@token_required
def fetch(user_id: int):
    # === 1. 获取项目ID和任务ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "failed", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    project_id = int(project_id)
    task_id = request.form.get("task_id")
    if not task_id:
        return (
            jsonify({"state": "failed", "description": "请提供任务ID", "rst": {}}),
            400,
        )
    task_id = int(task_id)
    cur_open_file_path = request.form.get("file_path")
    if cur_open_file_path is None:
        return (
            jsonify(
                {
                    "state": "failed",
                    "description": "请提供当前打开的文件路径，如果没有打开文件，需要提供一个空字串",
                    "rst": {},
                }
            ),
            400,
        )

    # === 2. 检查任务进度是否为100% ===
    if task_db.get_task_progress(task_id) != 100:
        return (
            jsonify(
                {
                    "state": "failed",
                    "description": "任务未完成，请稍后再试",
                    "rst": {},
                }
            ),
            400,
        )

    # === 3. 取出任务结果 ===
    # 注意：目录删除推迟到所有落库动作成功之后。原实现先 rmtree 再落库，
    # 任何一步失败（如 add_relation 异常 / 文件 404）时 result.json 已被删、
    # 任务行还在且 progress=100，前端会陷入"progress=100 → fetch 500 → 重试"死循环。
    result_path = path_file_analysis_task_result(user_id, task_id)
    if not os.path.exists(result_path):
        # 结果文件缺失（任务被并发 fetch 过/磁盘异常）——清理任务行，
        # 前端可重新发起分析而不是死循环重试
        task_db.delete_task(task_id)
        return (
            jsonify(
                {
                    "state": "failed",
                    "description": "分析结果文件缺失，请重新发起分析",
                    "rst": {},
                }
            ),
            400,
        )
    with open(result_path, "r") as f:
        analysis_result = json.load(f)
    # === 4. 将文件分析报告保存到json里，将架构标记结果记录到数据库里 ===
    zip_add_to_zip(
        path_file_save_zip(user_id=user_id, project_id=project_id),
        content=[
            ("report.json", analysis_result["report"]),
        ],
    )

    file_tag_data = analysis_result["file_tag_data"]
    for file_tag_data_item in file_tag_data:
        file_path = file_tag_data_item["file_path"]
        file_id = file_db.get_file_id_by_file_path(file_path, project_id)
        if file_id is None:
            print(file_path)
            return (
                jsonify(
                    {
                        "state": "failed",
                        "description": "分析了不存在的文件",
                        "rst": {},
                    }
                ),
                404,
            )
        # 先清该文件旧标注再写入（避免重复分析后标注段叠加）
        relation_db.delete_relations_by_file_id(file_id, project_id)
        for tag_data_item in file_tag_data_item["tag_data"]:
            relation_db.add_relation(
                start=tag_data_item["start"],
                end=tag_data_item["end"],
                arch_names=tag_data_item["arch_names"],
                project_id=project_id,
                file_id=file_id,
            )
    # === 5. 所有落库成功后，再清理分析目录与任务行 ===
    shutil.rmtree(path_dir_analysis_task(user_id, task_id), ignore_errors=True)
    task_db.delete_task(task_id)
    # === 6. 读取当前打开文件的内容并返回 ===
    opened_project_id = user_db.get_opened_project_id(user_id=user_id)
    if cur_open_file_path == "":
        return (
            jsonify(
                {
                    "state": "success",
                    "description": "success",
                    "rst": {},
                }
            ),
            200,
        )
    else:
        if not opened_project_id:
            return (
                jsonify(
                    {
                        "state": "failed",
                        "description": "只有一个项目被打开时才需要提供一个非空的字符串",
                        "rst": {},
                    }
                ),
                400,
            )
        else:
            try:
                file_data = execute_read_file_data(cur_open_file_path, user_id)
            except:
                return (
                    jsonify(
                        {"state": "failed", "description": "没有找到文件", "rst": {}}
                    ),
                    404,
                )
            return (
                jsonify(
                    {
                        "state": "success",
                        "description": "success",
                        "rst": {"file_data": file_data},
                    }
                ),
                200,
            )


@Analysis.route("/analysis", methods=["POST"])
@token_required
def analysis(user_id: int):
    # === 1. 获取要分析的项目ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "failed", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    project_id = int(project_id)

    # === 2. 将项目复制到analysis目录下，如果是当前项目，就复制，如果是其他项目，就解压 ===
    # 约定：任务工作目录 = analysis/<task_id>/content/（与 open 目录结构一致，
    # 线程侧 path_dir_analysis_content 读取的就是这里）
    task_id = task_db.add_task(project_id)
    opened_project_id = user_db.get_opened_project_id(user_id=user_id)
    analysis_project_root = path_dir_analysis_task(user_id, task_id)
    content_root = path_dir_analysis_content(user_id, task_id)
    if opened_project_id == project_id:
        # 当前打开的项目：open/content 里的内容直接复制为 content/
        # （copytree 要求目标目录不存在，因此不预建）
        shutil.copytree(path_dir_open_content(user_id=user_id), content_root)
    else:
        # 未打开的项目：zip 里的内容在 content/ 前缀下，
        # 直接解压到任务根 —— zip 的 content/ 即任务 content/（无需搬移）
        zip_extract_file_to(
            src_zip_path=path_file_save_zip(user_id, project_id),
            dst_dir_path=analysis_project_root,
        )

    # === 3. 启动分析任务 ===
    execute_analysis(task_id=task_id, user_id=user_id)

    # === 4. 返回结果 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "success",
                "rst": {
                    "task_id": task_id,
                },
            }
        ),
        200,
    )


@Analysis.route("/statistics", methods=["POST"])
@token_required
def statistics(user_id: int):
    # === 1. 获取并校验项目ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "fail", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    try:
        project_id = int(project_id)
    except (TypeError, ValueError):
        return (
            jsonify({"state": "fail", "description": "项目ID无效", "rst": {}}),
            400,
        )
    if project_db.get_project_name(project_id) is None:
        return (
            jsonify({"state": "fail", "description": "项目不存在", "rst": {}}),
            404,
        )

    # === 2. 聚合 relation 表统计并返回 ===
    stats = aggregate_project_statistics(project_id)
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取统计",
                "rst": stats,
            }
        ),
        200,
    )


@Analysis.route("/compare", methods=["POST"])
@token_required
def compare(user_id: int):
    # === 1. 获取并校验两个项目ID ===
    project_id_a = request.form.get("project_id_a")
    project_id_b = request.form.get("project_id_b")
    if not project_id_a or not project_id_b:
        return (
            jsonify(
                {"state": "fail", "description": "请提供两个项目ID", "rst": {}}
            ),
            400,
        )
    try:
        project_id_a = int(project_id_a)
        project_id_b = int(project_id_b)
    except (TypeError, ValueError):
        return (
            jsonify({"state": "fail", "description": "项目ID无效", "rst": {}}),
            400,
        )
    if project_db.get_project_name(project_id_a) is None or project_db.get_project_name(
        project_id_b
    ) is None:
        return (
            jsonify({"state": "fail", "description": "项目不存在", "rst": {}}),
            404,
        )

    # === 2. 分别聚合两个项目的统计 ===
    stats_a = aggregate_project_statistics(project_id_a)
    stats_b = aggregate_project_statistics(project_id_b)

    # === 3. 计算架构差异（a 相对 b 的新增/减少）与文件差异 ===
    arch_names = sorted(set(stats_a["arch_lines"]) | set(stats_b["arch_lines"]))
    delta = {
        arch: stats_a["arch_lines"].get(arch, 0) - stats_b["arch_lines"].get(arch, 0)
        for arch in arch_names
    }
    paths_a = {item["path"] for item in stats_a["per_file"]}
    paths_b = {item["path"] for item in stats_b["per_file"]}

    # === 4. 返回对比结果 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取对比",
                "rst": {
                    "a": stats_a,
                    "b": stats_b,
                    "delta": {"arch_lines": delta},
                    "files_only_in_a": sorted(paths_a - paths_b),
                    "files_only_in_b": sorted(paths_b - paths_a),
                },
            }
        ),
        200,
    )


@Analysis.route("/report_data", methods=["POST"])
@token_required
def report_data(user_id: int):
    # === 1. 获取并校验项目ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "fail", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    try:
        project_id = int(project_id)
    except (TypeError, ValueError):
        return (
            jsonify({"state": "fail", "description": "项目ID无效", "rst": {}}),
            400,
        )
    if project_db.get_project_name(project_id) is None:
        return (
            jsonify({"state": "fail", "description": "项目不存在", "rst": {}}),
            404,
        )

    # === 2. 读取项目 zip 里的 report.json（无报告时返回空串） ===
    try:
        report_text = zip_read_file_from_zip(
            path_file_save_zip(user_id=user_id, project_id=project_id), "report.json"
        )
    except Exception:
        report_text = ""

    # === 3. 聚合统计并返回结构化报告数据 ===
    stats = aggregate_project_statistics(project_id)
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取报告数据",
                "rst": {"report_text": report_text, "statistics": stats},
            }
        ),
        200,
    )


@Analysis.route("/tasks", methods=["GET"])
@token_required
def list_tasks(user_id: int):
    # === 1. 查询当前用户最近的任务列表 ===
    # tasks 表没有 user_id 列，按 project 的 user_id 过滤（join projects）
    tasks = task_db.get_recent_tasks_by_user_id(user_id)

    # === 2. 序列化（datetime 转 isoformat，避免 jsonify 失败） ===
    task_list = [
        {
            "task_id": int(t["task_id"]),
            "project_id": int(t["project_id"]),
            "progress": int(t["progress"] or 0),
            "created_at": t["created_at"].isoformat()
            if hasattr(t["created_at"], "isoformat")
            else str(t["created_at"]),
        }
        for t in tasks
    ]

    # === 3. 返回任务列表 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取任务列表",
                "rst": {"list": task_list},
            }
        ),
        200,
    )


@Analysis.route("/report", methods=["POST"])
@token_required
def report(user_id: int):
    # === 1. 获取要查看的项目ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "failed", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    project_id = int(project_id)

    # === 2. 获取文字项目报告 ===
    try:
        text_report_content = zip_read_file_from_zip(
            path_file_save_zip(user_id=user_id, project_id=project_id), "report.json"
        )
    except:
        return (
            jsonify(
                {
                    "state": "failed",
                    "description": "没有找到项目报告",
                    "rst": {},
                }
            ),
            404,
        )

    # === 3. 获取架构标注报告 ===
    tag_data = relation_db.get_relations_by_project_id(project_id)
    arch_lines_tag_data = {}
    for tag_data_item in tag_data:
        arch_names = tag_data_item["arch_names"]
        start, end = tag_data_item["start"], tag_data_item["end"]
        for arch_name in arch_names:
            if arch_name not in arch_lines_tag_data:
                arch_lines_tag_data[arch_name] = []
            arch_lines_tag_data[arch_name] += list(range(start, end + 1))

    arch_report_content = json.dumps(arch_lines_tag_data, indent=2)

    # === 4. 拼接报告 ===
    report_content = f"文字分析报告如下：\n{text_report_content}\n架构标注结构化报告如下：\n{arch_report_content}"

    # === 5. 返回项目报告 ===
    # send_file 的第一个参数是路径或文件对象，传字符串内容会被当作
    # 文件系统路径（FileNotFoundError → 500）。这里用 BytesIO 包装内容。
    import io

    return send_file(
        io.BytesIO(report_content.encode("utf-8")),
        download_name="report.txt",
        as_attachment=True,
        mimetype="text/plain; charset=utf-8",
    )
