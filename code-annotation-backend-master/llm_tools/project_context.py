"""项目上下文工具层

为 LLM agent（尤其是 ask 场景）提供当前打开项目的上下文：
- 项目内关键文件内容（受预算限制，架构相关优先）
- 已保存的分析报告
- 已有架构标注关系（来自 llm_tools.graph）

该模块是纯工具层，不依赖 Flask request，参数显式传入，便于单测。
"""

import json
import os

from db.db_user import UserDB
from db.db_file import FileDB
from db.db_project import ProjectDB
from db.db_relation import RelationDB
from db.db_archTag import ArchTagDB

db_user = UserDB()
db_file = FileDB()
db_project = ProjectDB()
db_relation = RelationDB()
db_archTag = ArchTagDB()

# 上下文预算（字符数），避免把整个项目塞进 prompt
MAX_CONTEXT_CHARS = 24000
# 单个文件最多注入的字符数
MAX_FILE_CHARS = 4000
# 最多注入的文件数
MAX_FILES = 8

# 架构相关文件路径关键词（优先注入）
_ARCH_PATH_KEYWORDS = ("arch", "platform", "hal", "bsp", "sim", "neon", "sse")


def get_project_context(user_id: int, project_root: str) -> str:
    """构建当前项目的上下文字符串，供 ask 的 system/user prompt 注入。"""
    opened_project_id = db_user.get_opened_project_id(user_id)
    if opened_project_id in (None, 0):
        return ""

    parts = []

    project_name = db_project.get_project_name(opened_project_id)
    if project_name:
        parts.append(f"当前项目：{project_name}（project_id={opened_project_id}）")

    # 1. 已保存的分析报告摘要（如果有）
    report_summary = _get_report_summary(user_id, opened_project_id)
    if report_summary:
        parts.append("已有分析报告摘要：\n" + report_summary)

    # 2. 已有架构标注统计
    tag_summary = _get_tag_summary(opened_project_id)
    if tag_summary:
        parts.append("已有架构标注统计：\n" + tag_summary)

    # 3. 关键文件内容（架构相关优先，受预算限制）
    files_block = _get_key_files_block(project_root)
    if files_block:
        parts.append("项目关键文件内容：\n" + files_block)

    return "\n\n".join(parts)


def _get_report_summary(user_id: int, project_id: int) -> str:
    """从项目 zip 中读取 report.json，截取前若干字符作为摘要。"""
    # 延迟导入避免模块级 Flask 依赖
    try:
        from utils.path import path_file_save_zip
        from utils.zip import zip_read_file_from_zip
    except Exception:
        return ""

    try:
        report = zip_read_file_from_zip(
            path_file_save_zip(user_id=user_id, project_id=project_id), "report.json"
        )
    except Exception:
        return ""
    if not report:
        return ""
    # 摘要预算
    limit = 4000
    if len(report) > limit:
        report = report[:limit] + "\n...(报告过长，已截断)"
    return report


def _get_tag_summary(project_id: int) -> str:
    """统计已有架构标注数量，按架构名汇总。"""
    try:
        relations = db_relation.get_relations_by_project_id(project_id)
    except Exception:
        return ""
    if not relations:
        return ""
    arch_counter: dict[str, int] = {}
    for rel in relations:
        for name in rel.get("arch_names", []):
            arch_counter[name] = arch_counter.get(name, 0) + 1
    lines = [f"共 {len(relations)} 处架构标注："]
    lines += [f"- {name}: {count} 处" for name, count in sorted(arch_counter.items())]
    return "\n".join(lines)


def _list_project_files(project_root: str) -> list[str]:
    """扫描项目根目录下的源文件相对路径（忽略常见噪声目录）。"""
    if not project_root or not os.path.isdir(project_root):
        return []
    ignore_dirs = {".git", ".svn", "build", "bin", "obj", "__pycache__", "node_modules"}
    exts = {".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hxx", ".hh"}
    result = []
    for root, dirs, files in os.walk(project_root):
        dirs[:] = [d for d in dirs if d not in ignore_dirs]
        for name in files:
            if os.path.splitext(name)[1].lower() in exts:
                result.append(os.path.join(root, name))
    return result


def _get_key_files_block(project_root: str) -> str:
    """挑选架构相关的关键文件，拼接受预算限制的内容块。"""
    files = _list_project_files(project_root)
    if not files:
        return ""

    # 架构相关优先，其次小文件优先（信息密度高）
    def _score(path: str):
        lower = path.lower().replace("\\", "/")
        arch = any(k in lower for k in _ARCH_PATH_KEYWORDS)
        return (0 if arch else 1, os.path.getsize(path) if os.path.exists(path) else 1 << 30)

    files.sort(key=_score)

    blocks = []
    total = 0
    for path in files[: MAX_FILES * 3]:
        if len(blocks) >= MAX_FILES or total >= MAX_CONTEXT_CHARS:
            break
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read(MAX_FILE_CHARS + 1)
        except OSError:
            continue
        if not content.strip():
            continue
        rel = os.path.relpath(path, project_root).replace("\\", "/")
        if len(content) > MAX_FILE_CHARS:
            content = content[:MAX_FILE_CHARS] + "\n...(文件过长，已截断)"
        block = f"--- {rel} ---\n{content}"
        blocks.append(block)
        total += len(block)
    return "\n\n".join(blocks)
