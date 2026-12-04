from algo_framework.module.prescreener import PreScreener
from algo_framework.module.code_rewriter import CodeRewriter
from algo_framework.module.code_analyzer import CodeAnalyzer
from algo_framework.module.agent import MemoryAgent, report_Agent, rewrite_Agent

import algo_framework.utils.project_helper as ph
import algo_framework.utils.static_classify_tool as sct
from algo_framework.utils.llm_prompts import (
    system_prompts_for_reporter,
    system_prompts_for_ask,
)
from algo_framework.utils.global_vars import task_data
from algo_framework.utils.llm_config import is_llm_configured

from llm_tools.task import check_and_update
from llm_tools.project_context import get_project_context

import json
import os
import re
import shutil

# ask 返回中 graph 为空对象的前端契约值
EMPTY_GRAPH = {}


def analyze(
    project_root: str,
    task_id,
    user_prompt="请为我分析以下代码的架构依赖关系，并生成一份详细的报告。",
):
    task_data["task_id_saved"] = task_id
    task_data["task_progress"] = 5
    check_and_update(task_id, 5)
    # 预筛选：扫描项目下所有支持的源文件，复制到临时目录进行分析
    orig_file_paths, file_paths = PreScreener.prescreen(project_root)
    task_data["task_progress"] = 5
    check_and_update(task_id, 5)
    if not file_paths:
        # 没有可分析的文件：直接产出空结果报告
        file_tagTarget_relations, advice = {}, []
        file_analysis_results = ph.FileResultDict(data={})
    else:
        check_and_update(task_id, 7)
        # 只扫一次：rewrite（内部迭代修复会重扫修复后的代码），
        # 之后把 rewrite 结束时最后一轮的扫描结果直接给 analyze，
        # 避免 analyze 入口对未变更的文件再重复解析一遍
        scan_results = ph.map_out_tuple(file_paths, sct.scan_file, use_path=True)
        file_tagTarget_relations, advice = CodeRewriter.rewrite(
            file_paths,
            *scan_results,
        )
        check_and_update(task_id, 70)
        # rewrite 内部可能已修改文件内容——用当前磁盘内容重扫（仅一次）
        scan_results_final = ph.map_out_tuple(
            file_paths, sct.scan_file, use_path=True
        )
        file_analysis_results = CodeAnalyzer.analyze(
            file_paths,
            file_tagTarget_relations,
            *scan_results_final,
        )
        check_and_update(task_id, 80)
        # 把临时目录下的 file_path 映射回原项目里的相对路径
        file_analysis_results = _map_to_original_paths(
            file_analysis_results, file_paths, orig_file_paths, project_root
        )

    # 清理预筛选临时目录
    _cleanup_prescreen_temp(file_paths)

    # 改进⑤：评估环——收集迭代修复的量化指标，拼进报告
    eval_summary = _build_eval_summary(advice, file_analysis_results)
    report = _generate_report(user_prompt, advice, file_analysis_results, eval_summary)
    check_and_update(task_id, 95)

    result = api(file_analysis_results, report)
    return result


def _map_to_original_paths(
    file_analysis_results, file_paths, orig_file_paths, project_root: str
):
    """将分析结果里临时目录的 file_path 映射回原项目的相对路径。

    PreScreener 返回 orig_file_paths（原项目绝对路径）与 file_paths（临时目录路径）
    一一对应；映射回原项目绝对路径后再剥离 project_root 前缀，
    得到项目内相对路径（fetch 时 get_file_id_by_file_path 使用的契约形式）。
    """
    mapping = dict(zip(file_paths, orig_file_paths))
    # prescreen 内部对 project_root 做了 resolve()，这里同样 resolve 后再剥前缀，
    # 避免 Windows 短路径/盘符大小写差异导致前缀匹配失败
    root_str = os.path.realpath(str(project_root))
    new_data = {}
    for key, value in file_analysis_results.data.items():
        orig = mapping.get(key, key)
        orig_str = os.path.realpath(str(orig))
        if orig_str.startswith(root_str + os.sep):
            orig_str = orig_str[len(root_str) + 1:]
        new_data[orig_str.replace("\\", "/")] = value
    return ph.FileResultDict(data=new_data)


def _generate_report(user_prompt, advice, file_analysis_results, eval_summary: str = "") -> str:
    """生成自然语言报告；LLM 未配置/调用失败时降级为静态摘要。

    关键：LLM 网络异常（连接错误/超时等）绝不能炸掉整个 analyze 流水线
    ——静态分析结果仍然有效，报告降级为静态摘要即可。
    """
    if is_llm_configured():
        try:
            report_Agent_instance = report_Agent(system_prompts_for_reporter)
            return report_Agent_instance.get_response(
                f"请基于以下建议和分析结果，根据用户的要求{user_prompt}，生成一份报告：\n\nllm提出的修改建议：{advice}\n\n分析结果：{file_analysis_results}\n\n{eval_summary}"
            )
        except Exception as e:
            # LLM 调用失败（连接/超时/服务异常）→ 降级静态摘要，不中断流水线
            print(f"[WARN] LLM 报告生成失败，降级静态摘要: {type(e).__name__}: {e}")
    # 降级：无 API Key 或 LLM 调用失败时输出静态摘要，保证流水线路径可走通
    file_count = len(file_analysis_results.data) if file_analysis_results.data else 0
    reason = "LLM 调用失败" if is_llm_configured() else "LLM 未配置"
    base = (
        f"（{reason}，以下为静态摘要）\n"
        f"共分析了 {file_count} 个文件，静态分析共产生 {len(advice) if isinstance(advice, list) else 0} 条修改建议。"
    )
    return base + ("\n" + eval_summary if eval_summary else "")


def _build_eval_summary(advice, file_analysis_results) -> str:
    """改进⑤：评估环——量化迭代修复效果，供报告呈现。

    指标：
    - 建议接受率：LLM 建议（非 fallback 删除）占全部 advice 的比例
    - 标注覆盖：产出标注的文件数 / 行级标注段数
    - 迭代历史：CodeRewriter 记录的每轮错误数（收敛曲线）
    """
    from algo_framework.utils.global_vars import task_data

    parts = ["【迭代修复评估】"]
    advice_list = advice if isinstance(advice, list) else []
    llm_kept = [a for a in advice_list if a.after_pattern != "<null>"]
    if advice_list:
        accept_rate = len(llm_kept) / len(advice_list) * 100
        parts.append(
            f"- 修复建议 {len(advice_list)} 条，其中 LLM 精准修复 {len(llm_kept)} 条"
            f"（接受率 {accept_rate:.0f}%），其余为保守删除（fallback）。"
        )
    if file_analysis_results is not None and file_analysis_results.data:
        tag_total = sum(len(v) for v in file_analysis_results.data.values())
        parts.append(
            f"- 架构标注：{len(file_analysis_results.data)} 个文件、{tag_total} 个行级标注段。"
        )
    history = task_data.get("error_history")
    if history:
        parts.append(f"- 迭代收敛：各轮错误数 {history}。")
    return "\n".join(parts)


def _cleanup_prescreen_temp(file_paths: list[str]):
    """删除预筛选生成的临时目录（tempfile.mkdtemp 产生）。"""
    if not file_paths:
        return
    temp_dir = None
    try:
        from pathlib import Path

        # 临时目录 = 新路径去掉相对路径部分后的根
        for p in file_paths:
            # prescreen 的临时目录形如 <temp>/prescreened_xxx/...
            parts = Path(p).parts
            if "prescreened_" in str(p):
                idx = None
                for i, part in enumerate(parts):
                    if part.startswith("prescreened_"):
                        idx = i
                        break
                if idx is not None:
                    temp_dir = Path(*parts[: idx + 1])
                    break
        if temp_dir and temp_dir.exists() and "prescreened_" in temp_dir.name:
            shutil.rmtree(temp_dir, ignore_errors=True)
    except Exception as e:
        print(f"清理预筛选临时目录失败（忽略）: {e}")


def ask(question: str, project_root: str = "", user_id: int | None = None):
    """回答用户关于当前项目的问题。

    注入当前项目的上下文（关键文件内容、已有分析结果），
    并尝试让 LLM 返回结构化的 graph（ECharts option）。

    改进③：接入 ReAct-lite 工具环——LLM 可调用
    list_files/read_file/scan_errors 主动查看项目（工具见 llm_tools/agent_tools.py）。
    """
    context = ""
    if project_root or user_id is not None:
        try:
            context = get_project_context(user_id=user_id, project_root=project_root)
        except Exception as e:
            print(f"构建项目上下文失败（忽略）: {e}")

    user_prompt = question
    if context:
        user_prompt = f"{context}\n\n---\n用户问题：{question}"

    if not is_llm_configured():
        # LLM 未配置：返回降级提示，保持 {response, graph} 响应契约
        return {
            "response": "（LLM 未配置：请设置 LLM_API_KEY 环境变量后重试）",
            "graph": EMPTY_GRAPH,
        }

    agent = _get_ask_agent()
    # 改进③：带工具环（项目目录作为工具上下文）
    from llm_tools.agent_tools import ToolContext

    ctx = ToolContext(analysis_root=project_root or "")
    response = None
    try:
        response = agent.get_response_with_tools(user_prompt, ctx)
    except Exception as e:
        print(f"工具环调用失败，退回普通调用: {type(e).__name__}")
        try:
            response = agent.get_response(user_prompt)
        except Exception as e2:
            # LLM 服务彻底不可用（连接/超时）→ 降级文案，不抛 500
            print(f"[WARN] ask 的 LLM 调用失败: {type(e2).__name__}: {e2}")
            return {
                "response": "（LLM 服务暂不可用，请稍后重试。已收到您的问题："
                + question[:100] + "）",
                "graph": EMPTY_GRAPH,
            }

    graph = _extract_graph(response)
    return {"response": response, "graph": graph}


# 改进④：ask 的常驻 agent（模块级单例——会话记忆跨 ask 调用保留）
_ask_agent_instance = None


def _get_ask_agent() -> "MemoryAgent":
    global _ask_agent_instance
    if _ask_agent_instance is None:
        _ask_agent_instance = MemoryAgent(system_prompts_for_ask)
    return _ask_agent_instance


_GRAPH_JSON_PATTERN = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_graph(response: str) -> dict:
    """尝试从回答中提取 ECharts 图配置；无图时返回空对象（前端契约）。"""
    if not response:
        return EMPTY_GRAPH
    try:
        for match in _GRAPH_JSON_PATTERN.finditer(response):
            candidate = json.loads(match.group(1))
            if _looks_like_graph(candidate):
                return candidate
    except (json.JSONDecodeError, TypeError):
        pass
    return EMPTY_GRAPH


def _looks_like_graph(candidate) -> bool:
    """判断 JSON 是否像可视化图配置（含 title/option/series/xAxis 等字段）。"""
    if not isinstance(candidate, dict):
        return False
    if "option" in candidate or "series" in candidate:
        return True
    graph_keys = {"title", "xAxis", "yAxis", "legend", "tooltip"}
    return bool(set(candidate.keys()) & graph_keys)


def api(file_analysis_results, report):
    json_results = {}
    json_results["report"] = report
    json_results["file_tag_data"] = [
        {
            "file_path": k,
            "tag_data": [
                {"start": key[0], "end": key[1], "arch_names": value}
                for key, value in v.items()
            ],
        }
        for k, v in file_analysis_results.data.items()
    ]
    return json_results


if __name__ == "__main__":
    project_root = "LLM/config/eigen"
    analyze(project_root)
