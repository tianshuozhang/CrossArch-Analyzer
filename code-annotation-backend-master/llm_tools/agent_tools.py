"""Agent 工具层（改进③：ReAct-lite）。

给 agent 提供一个轻量的 JSON 工具协议（不引入 function-calling 框架，
与现有 rewrite_Agent 纯 prompt-invoke 风格保持一致）：

- get_tools()        返回工具描述（拼进 system prompt）
- dispatch_tool()    解析 LLM 输出的 TOOL_CALL JSON 并执行

工具集（面向代码分析场景，只读为主，安全）：
- scan_errors    对指定代码文本跑 tree-sitter，返回错误片段列表
- read_file      读临时分析目录里的文件内容（限 budget）
- count_tags     统计已有架构标注的分布
- list_files     列出分析目录下的源文件

用法（agent 侧）：
    system_prompt 里拼 get_tools()；
    LLM 回复中出现 ```tool {"tool": "scan_errors", "args": {...}} ``` 时
    调 dispatch_tool() 执行，把结果作为 tool_result 喂回下一轮。
"""

import json
import os
import re
import shutil

# 工具结果预算（防上下文爆炸）
_MAX_TOOL_OUTPUT_CHARS = 4000

TOOLS_SPEC = [
    {
        "name": "scan_errors",
        "desc": "对给定的 C/C++ 代码文本跑 tree-sitter 静态分析，返回语法错误片段（行号+内容）",
        "args": {"code": "要扫描的代码文本"},
    },
    {
        "name": "read_file",
        "desc": "读取当前分析目录下的一个源文件内容（截断到预算长度）",
        "args": {"path": "分析目录内的相对路径"},
    },
    {
        "name": "list_files",
        "desc": "列出当前分析目录下的源文件相对路径",
        "args": {},
    },
    {
        "name": "count_tags",
        "desc": "统计当前项目已有的架构标注分布（arch -> 行数）",
        "args": {},
    },
]


def get_tools_prompt() -> str:
    """生成拼进 system prompt 的工具说明。"""
    lines = ["你可以调用以下工具（需要时输出 ```tool 代码块）："]
    for t in TOOLS_SPEC:
        args_desc = ", ".join(f"{k}: {v}" for k, v in t["args"].items()) or "无参数"
        lines.append(f"- {t['name']}: {t['desc']}。参数：{args_desc}")
    lines.append(
        '调用格式：```tool\n{"tool": "工具名", "args": {...}}\n```\n'
        "不需要工具就直接回答。一次最多调用一个工具。"
    )
    return "\n".join(lines)


TOOL_CALL_PATTERN = re.compile(r"```tool\s*(\{.*?\})\s*```", re.DOTALL)


def extract_tool_call(response: str) -> dict | None:
    """从 LLM 回复中提取工具调用 JSON；无调用返回 None。"""
    if not response:
        return None
    m = TOOL_CALL_PATTERN.search(response)
    if not m:
        return None
    try:
        call = json.loads(m.group(1))
        if isinstance(call, dict) and "tool" in call:
            return call
    except json.JSONDecodeError:
        pass
    return None


class ToolContext:
    """工具执行上下文：分析目录（prescreen 后的临时目录）。"""

    def __init__(self, analysis_root: str = ""):
        self.analysis_root = analysis_root

    def _truncate(self, s: str) -> str:
        if len(s) > _MAX_TOOL_OUTPUT_CHARS:
            return s[:_MAX_TOOL_OUTPUT_CHARS] + "\n...（截断）"
        return s


def dispatch_tool(call: dict, ctx: ToolContext) -> str:
    """执行工具调用，返回字符串结果（供喂回 LLM）。"""
    name = call.get("tool")
    args = call.get("args") or {}
    try:
        if name == "scan_errors":
            code = args.get("code", "")
            return _tool_scan_errors(code)
        if name == "read_file":
            return _tool_read_file(args.get("path", ""), ctx)
        if name == "list_files":
            return _tool_list_files(ctx)
        if name == "count_tags":
            return _tool_count_tags()
        return f"未知工具: {name}（可用: {', '.join(t['name'] for t in TOOLS_SPEC)}）"
    except Exception as e:
        return f"工具执行失败: {type(e).__name__}: {e}"


def _tool_scan_errors(code: str) -> str:
    from algo_framework.utils.static_classify_tool import scan_code

    out = scan_code(code)
    errors = out.error_snippets or []
    if not errors:
        return "scan_errors: 无语法错误。"
    lines = [f"scan_errors: {len(errors)} 处错误："]
    for e in errors:
        lines.append(f"  第{e.start_line}-{e.end_line}行: {e.code_content[:120]!r}")
    return "\n".join(lines)


def _tool_read_file(rel_path: str, ctx: ToolContext) -> str:
    if not ctx.analysis_root:
        return "read_file: 当前没有分析目录上下文。"
    root = os.path.realpath(ctx.analysis_root)
    target = os.path.realpath(os.path.join(root, rel_path))
    # 防路径逃逸
    if not target.startswith(root + os.sep):
        return "read_file: 路径越界，拒绝读取。"
    if not os.path.isfile(target):
        return f"read_file: 文件不存在 {rel_path}"
    try:
        with open(target, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read(_MAX_TOOL_OUTPUT_CHARS)
    except OSError as e:
        return f"read_file: 读取失败 {e}"
    return f"read_file({rel_path}):\n{ctx._truncate(content)}"


def _tool_list_files(ctx: ToolContext) -> str:
    if not ctx.analysis_root:
        return "list_files: 当前没有分析目录上下文。"
    root = os.path.realpath(ctx.analysis_root)
    exts = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh"}
    found = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if os.path.splitext(fn)[1].lower() in exts:
                found.append(os.path.relpath(os.path.join(dirpath, fn), root))
    if not found:
        return "list_files: 目录下没有源文件。"
    return "list_files: " + ", ".join(found[:50])


def _tool_count_tags() -> str:
    try:
        from llm_tools.graph import get_tag_data

        return "count_tags: 需要用户上下文，在 ask 流程中由项目上下文代替。"
    except Exception:
        return "count_tags: 不可用。"


def demo() -> None:
    """冒烟：工具 prompt 生成 + 提取 + 执行。"""
    print(get_tools_prompt()[:200], "...")
    resp = '好的，我先看看有什么文件。\n```tool\n{"tool": "list_files", "args": {}}\n```'
    call = extract_tool_call(resp)
    print("extracted:", call)
    if call:
        print("result:", dispatch_tool(call, ToolContext(os.path.dirname(__file__)))[:120])


if __name__ == "__main__":
    demo()
