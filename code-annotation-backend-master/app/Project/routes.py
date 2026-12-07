from flask import request, jsonify
from werkzeug.datastructures import FileStorage
import os, shutil

from app.Project import Project
from db.db_project import ProjectDB
from db.db_user import UserDB
from db.db_file import FileDB
from utils.token import token_required
from utils.name import sanitize_project_name
from utils.project import (
    execute_open_project,
    register_project_files,
    make_file_tree_from_zip,
    save_file_tree_to_zip,
    execute_close_project,
    read_file_tree_from_zip,
)
from utils.path import *
from utils.zip import *
from utils.statistics import aggregate_project_statistics
from db.db_task import TaskDB

task_db = TaskDB()

file_db = FileDB()
project_db = ProjectDB()
user_db = UserDB()


def _register_project_and_save(
    project_name: str, user_id: int, file: FileStorage, base_name, ext
):
    # === 1. 向数据库注册项目信息并保存项目 ===
    project_id = project_db.add_project(name=project_name, user_id=user_id)

    try:
        if ext == ".zip":
            # === 如果是zip，先解压整理好目录结构，然后压缩到对应位置 ===
            # 使用每次上传独立的临时目录（原实现共用 data/<uid>/extract，
            # 并发上传时互相清空/覆盖 → 项目 zip 里装进别的项目内容，实测复现）
            import tempfile

            extract_root_path = tempfile.mkdtemp(
                prefix=f"upload_{user_id}_{project_id}_"
            )
            try:
                content_dir = os.path.join(extract_root_path, "content")
                os.makedirs(content_dir, exist_ok=True)
                zip_extract_fileStorage_to(file, content_dir)
                os.makedirs(os.path.join(extract_root_path, "graph"), exist_ok=True)
                zip_pack_dir_to(
                    src_root_dir_path=extract_root_path,
                    dst_zip_path=path_file_save_zip(user_id, project_id),
                )
            finally:
                shutil.rmtree(extract_root_path, ignore_errors=True)

        else:
            # === 如果不是zip，则生成一个整理好目录结构的zip ===
            zip_make_a_zip(
                path_file_save_zip(user_id, project_id),
                [
                    (f"content/{file.filename}", file.stream.read()),
                    ("graph/", ""),
                ],
            )

        # === 2. 向数据库注册文件信息 ===
        project_path = path_file_save_zip(user_id=user_id, project_id=project_id)
        register_project_files(project_path, project_id)

        # === 3. 获取项目的目录树并返回 ===
        project_tree = make_file_tree_from_zip(project_path)
        save_file_tree_to_zip(project_path, project_tree)
    except Exception:
        # 失败回滚：删除已写入的 zip 与数据库记录，避免留下半成品项目
        project_zip_path = path_file_save_zip(user_id, project_id)
        if os.path.exists(project_zip_path):
            try:
                os.remove(project_zip_path)
            except OSError:
                pass
        project_db.delete_project_by_id(project_id)
        raise
    # === 4. 返回项目ID和目录树 ===
    return project_id, project_tree


@Project.route("/upload", methods=["POST"])
@token_required
def upload_project(user_id: int):
    # === 1. 获取文件和参数 ===
    if "file" not in request.files:
        return jsonify({"state": "fail", "description": "请上传文件", "rst": {}}), 400

    file: FileStorage = request.files["file"]
    if not file.filename:
        return (
            jsonify(
                {"state": "fail", "description": "请上传有文件名的文件", "rst": {}}
            ),
            400,
        )
    base_name, ext = os.path.splitext(file.filename)
    project_name = sanitize_project_name(base_name)
    if not project_name:
        return (
            jsonify({"state": "fail", "description": "文件名无效", "rst": {}}),
            400,
        )

    # === 2. 向数据库注册项目信息并保存项目 ===
    try:
        project_id, project_tree = _register_project_and_save(
            project_name=project_name,
            user_id=user_id,
            file=file,
            base_name=base_name,
            ext=ext,
        )
    except Exception as e:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "项目保存失败，已回滚",
                    "rst": {"msg": str(e)},
                }
            ),
            500,
        )

    # === 3. 打开该项目 ===
    try:
        execute_open_project(user_id=user_id, project_id=project_id)
    except Exception as e:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "上传项目时打开项目失败",
                    "rst": {"msg": f"打开项目失败：{str(e)}"},
                }
            ),
            500,
        )

    return (
        jsonify(
            {
                "state": "success",
                "description": "成功上传项目",
                "rst": {
                    "project_id": project_id,
                    "project_name": project_name,
                    "file_tree": project_tree,
                },
            }
        )
    ), 201


@Project.route("/add", methods=["POST"])
@token_required
def add_project(user_id: int):
    # === 1. 获取文件和参数 ===
    if "file" not in request.files:
        return jsonify({"state": "fail", "description": "请上传文件", "rst": {}}), 400

    file: FileStorage = request.files["file"]
    if not file.filename:
        return (
            jsonify(
                {"state": "fail", "description": "请上传有文件名的文件", "rst": {}}
            ),
            400,
        )
    base_name, ext = os.path.splitext(file.filename)
    project_name = sanitize_project_name(base_name)
    if not project_name:
        return (
            jsonify({"state": "fail", "description": "文件名无效", "rst": {}}),
            400,
        )

    # === 2. 向数据库注册项目信息，并将文件保存到指定位置 ===
    try:
        project_id, _ = _register_project_and_save(
            project_name=project_name,
            user_id=user_id,
            file=file,
            base_name=base_name,
            ext=ext,
        )
    except Exception as e:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "项目保存失败，已回滚",
                    "rst": {"msg": str(e)},
                }
            ),
            500,
        )

    return (
        jsonify(
            {
                "state": "success",
                "description": "成功添加项目",
                "rst": {
                    "project_id": project_id,
                    "project_name": project_name,
                },
            }
        )
    ), 201


@Project.route("/get_project_list", methods=["POST"])
@token_required
def get_project_list(user_id: int):
    # === 根据user_id获取用户已打开的项目列表 ===
    project_list = project_db.get_project_view_list_by_user_id(user_id)
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取项目列表",
                "rst": {"list": project_list},
            }
        ),
        200,
    )


@Project.route("/open", methods=["POST"])
@token_required
def open_project(user_id: int):
    # === 1. 获取项目ID ===
    project_id = request.form.get("project_id")
    if not project_id:
        return jsonify({"state": "fail", "description": "请提供项目ID", "rst": {}}), 400
    try:
        project_id = int(project_id)
    except ValueError:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "项目ID无效",
                    "rst": {},
                }
            ),
            400,
        )

    # === 2. 打开该项目 ===
    try:
        execute_open_project(user_id=user_id, project_id=project_id)
    except Exception as e:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "打开项目失败",
                    "rst": {"msg": f"打开项目失败：{str(e)}"},
                }
            ),
            500,
        )

    # === 3. 获取项目的目录树 ===
    project_tree = read_file_tree_from_zip(user_id=user_id, project_id=project_id)

    # === 4. 返回结果 ===

    return (
        jsonify(
            {
                "state": "success",
                "description": "成功打开项目",
                "rst": {
                    "project_id": project_id,
                    "project_name": project_db.get_project_name(project_id),
                    "file_tree": project_tree,
                },
            }
        ),
        200,
    )


@Project.route("/close", methods=["POST"])
@token_required
def close_project(user_id: int):
    # === 1. 获取用户当前打开的项目ID、状态、名字 ===
    open_project_id = user_db.get_opened_project_id(user_id)
    if open_project_id is None:
        return (
            jsonify({"state": "fail", "description": "没有打开的项目", "rst": {}}),
            400,
        )

    # === 2. 执行关闭项目函数 ===
    execute_close_project(user_id, open_project_id)

    # === 3. 返回成功 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "关闭项目成功",
                "rst": {},
            }
        ),
        200,
    )


@Project.route("/get_tree", methods=["GET"])
@token_required
def get_project_tree(user_id: int):
    # === 1. 读取项目ID ===
    project_id = request.args.get("project_id")
    if not project_id:
        return (
            jsonify({"state": "fail", "description": "请提供项目ID", "rst": {}}),
            400,
        )
    project_id = int(project_id)
    # === 2. 获取项目目录树 ===
    project_tree = read_file_tree_from_zip(user_id=user_id, project_id=project_id)
    # === 3. 返回目录树 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取项目目录树",
                "rst": {
                    "project_id": project_id,
                    "project_name": project_db.get_project_name(project_id),
                    "file_tree": project_tree,
                },
            }
        ),
        200,
    )


@Project.route("/dashboard", methods=["POST"])
@token_required
def dashboard(user_id: int):
    # === 1. 获取用户项目列表 ===
    project_list = project_db.get_project_view_list_by_user_id(user_id)

    # === 2. 逐项目附统计摘要（项目多时逐项聚合可能慢：去 per_file 明细，保留汇总行） ===
    projects = []
    for p in project_list:
        try:
            stats = aggregate_project_statistics(int(p["id"]))
        except Exception:
            stats = {
                "arch_lines": {},
                "total_lines": 0,
                "tagged_files": 0,
                "per_file": [],
            }
        projects.append(
            {
                "project_id": int(p["id"]),
                "project_name": p["name"],
                "modified_time": p["modified_time"].isoformat()
                if hasattr(p["modified_time"], "isoformat")
                else str(p["modified_time"]),
                "statistics": {
                    "arch_lines": stats["arch_lines"],
                    "total_lines": stats["total_lines"],
                    "tagged_files": stats["tagged_files"],
                },
            }
        )

    # === 3. 查询用户最近 5 个任务 ===
    recent_tasks = [
        {
            "task_id": int(t["task_id"]),
            "project_id": int(t["project_id"]),
            "progress": int(t["progress"] or 0),
            "created_at": t["created_at"].isoformat()
            if hasattr(t["created_at"], "isoformat")
            else str(t["created_at"]),
        }
        for t in task_db.get_recent_tasks_by_user_id(user_id, limit=5)
    ]

    # === 4. 返回首页聚合数据 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功获取首页数据",
                "rst": {"projects": projects, "recent_tasks": recent_tasks},
            }
        ),
        200,
    )


@Project.route("/delete", methods=["POST"])
@token_required
def delete_project(user_id: int):
    # === 1. 获取项目ID ===
    project_id = request.form.get("project_id")
    project_id = int(project_id)

    # === 2. 如果该项目是当前打开的项目，那么先关闭项目 ===
    opened_project_id = user_db.get_opened_project_id(user_id)
    if opened_project_id == project_id:
        execute_close_project(user_id, opened_project_id)

    # === 3. 删除项目 ===
    if not project_db.delete_project_by_id(project_id):
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "删除项目失败",
                    "rst": {},
                }
            ),
            500,
        )
    project_zip_path = path_file_save_zip(user_id, project_id)
    if os.path.exists(project_zip_path):
        os.remove(project_zip_path)
    else:
        return (
            jsonify(
                {
                    "state": "fail",
                    "description": "项目文件不存在",
                    "rst": {},
                }
            ),
            500,
        )

    # === 4. 返回成功 ===
    return (
        jsonify(
            {
                "state": "success",
                "description": "成功删除项目",
                "rst": {},
            }
        ),
        200,
    )
