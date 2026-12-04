from algo_framework.module.agent import rewrite_Agent

import algo_framework.utils.static_classify_tool as sct
from algo_framework.utils.llm_prompts import system_prompts_for_codeRewriter
from algo_framework.utils.data_structures import *
import algo_framework.utils.project_helper as ph
from algo_framework.utils.rela_path import resource_path
from algo_framework.utils.global_vars import task_data

from llm_tools.task import check_and_update

from sentence_transformers import SentenceTransformer
from sklearn.cluster import KMeans
import numpy as np
import re


class CodeRewriter:
    # 迭代修复循环的控制参数（改进②）
    MAX_ROUNDS = 5  # 最多迭代轮次（防止无限循环烧 token）
    MIN_ERRORS_FOR_LLM = 1  # 有错误就值得 LLM（单错误片段可能含多个宏）
    MAX_ROUNDS_NO_PROGRESS = 2  # 连续无进展轮数上限（停止条件）

    def __init__(self):
        self.history_data = []
        self.rounds = 0
        self.no_progress_rounds = 0
        self.agent = rewrite_Agent(system_prompts_for_codeRewriter)

    def recordHistory(self, errors: list[ErrorSnippet]):
        """记录每轮错误数；检测停滞（连续无下降）。"""
        count = len(errors)
        if self.history_data and count >= self.history_data[-1]:
            self.no_progress_rounds += 1
        else:
            self.no_progress_rounds = 0
        self.history_data.append(count)
        # 改进⑤：错误数历史供评估环（report 呈现收敛曲线）
        task_data["error_history"] = list(self.history_data)

    def choose_llm_or_fallback(
        self,
        file_paths: list[str],
        file_error_vector_dict: FileResultDict[dict[ErrorSnippet, VectorType]],
        file_content: FileResultDict[str],
    ):
        """决策器（落实原 TODO）：是否值得本轮动用 LLM。

        判据（任一命中即 fallback，省 token）：
        - 迭代轮次耗尽
        - 错误数低于 MIN_ERRORS_FOR_LLM（收益太小）
        - 连续 MAX_ROUNDS_NO_PROGRESS 轮错误数未下降（LLM 修复不奏效，避免死循环）
        - LLM 未配置
        """
        from algo_framework.utils.llm_config import is_llm_configured

        if not is_llm_configured():
            return False
        if self.rounds >= self.MAX_ROUNDS:
            return False
        if self.history_data and self.history_data[-1] < self.MIN_ERRORS_FOR_LLM:
            return False
        if self.no_progress_rounds >= self.MAX_ROUNDS_NO_PROGRESS:
            return False
        return True

    def rankTopXErrors(
        self, error_vector_dict: dict[ErrorSnippet, VectorType]
    ) -> list[ErrorSnippet]:
        # TODO:根据向量按照Kmeans计算，选出得分最高的前X个错误
        embeddings = np.array([vector for vector in error_vector_dict.values()])
        n_clusters = min(1, len(embeddings))  # 确保聚类数不超过样本数
        if len(embeddings) > n_clusters:  # 确保至少有两个错误行
            kmeans = KMeans(n_clusters=n_clusters, random_state=0)  # 选择1个聚类中心
            kmeans.fit(embeddings)
            representative_error_snippet = []
            for cluster_center in kmeans.cluster_centers_:
                distances = np.linalg.norm(embeddings - cluster_center, axis=1)
                closest_idx = np.argmin(distances)  # 找到距离最小的样本
                representative_error_snippet.append(
                    list(error_vector_dict.keys())[closest_idx]
                )

        else:
            representative_error_snippet = list(error_vector_dict.keys())
        return representative_error_snippet

    _ADVICE_RETRIES = 3

    def getLLMadvice(self, errors: list[ErrorSnippet]) -> list[ModifyPattern]:
        """结构化输出版：LLM 以 JSON 输出建议，Pydantic 校验 + 重试 + 幻觉检查。

        改进①：
        - prompt 要求 LLM 只输出 JSON 数组
        - AdviceList（pydantic）校验：动作白名单、replace 必带 value、条数上限
        - _checkLLMadvice 落实为"建议行号必须落在错误片段行号范围内"
        - 解析/校验失败重试（最多 _ADVICE_RETRIES 次），一直失败 → fallback
        """
        code_snippets = "\n".join(
            [
                f"代码片段{i + 1}（第 {cs.start_line}-{cs.end_line} 行）：\n{cs.code_content}"
                for i, cs in enumerate(errors, start=1)
            ]
        )
        # LLM 未配置（无 API Key）时直接走 fallback，避免调用失败
        from algo_framework.utils.llm_config import is_llm_configured

        if not is_llm_configured():
            return CodeRewriter.getFallbackAdvice(errors)

        human_prompt = f"""请分析以下 C++ 代码片段（每段标注了行号范围），仅当未定义宏会导致语法解析失败时给出修复建议。

{code_snippets}

只输出一个 JSON 数组（不要 markdown、不要解释），每个元素格式：
{{"line": 行号, "macro": "宏名", "action": "delete|replace|add_semicolon", "value": "替换后的C++关键字（仅replace需要）"}}

规则：
- 宏独立成行且无分号、下一行是合法语句 → delete
- 宏对应标准关键字（如 INLINE→inline） → replace（value 填关键字）
- 函数式宏调用 NAME(...) 作为独立语句缺分号 → add_semicolon
- 无需修复就输出 []
"""
        try:
            response = self.agent.get_response(human_prompt)
        except Exception as e:
            print(f"LLM 调用失败（网络/服务异常），走 fallback: {type(e).__name__}")
            return CodeRewriter.getFallbackAdvice(errors)

        for attempt in range(self._ADVICE_RETRIES):
            advice = CodeRewriter._parse_advice_json(response)
            if advice is not None:
                checked = CodeRewriter._checkLLMadvice(advice, errors)
                if checked is not None:
                    return checked
            print(
                f"建议解析/校验失败（第 {attempt + 1} 次），"
                f"{'重试' if attempt < self._ADVICE_RETRIES - 1 else '走 fallback'}"
            )
            if attempt < self._ADVICE_RETRIES - 1:
                try:
                    response = self.agent.get_response(
                        "上次输出无法解析为合法 JSON 或建议越界。请只输出 JSON 数组，"
                        '元素格式 {"line":int,"macro":str,"action":"delete|replace|add_semicolon","value":str}。'
                        "行号必须落在所给片段的行号范围内，无需修复输出 []。"
                    )
                except Exception as e:
                    print(f"重试请求失败: {type(e).__name__}")
                    break
        return CodeRewriter.getFallbackAdvice(errors)

    @staticmethod
    def _parse_advice_json(response: str):
        """从 LLM 回复提取并校验 JSON 建议列表；失败返回 None。"""
        import json

        from algo_framework.utils.advice_schema import AdviceList

        if not response:
            return None
        text = response.strip()
        # 剥掉可能的 ```json ``` 包裹
        m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
        if m:
            text = m.group(1)
        else:
            s, e = text.find("["), text.rfind("]")
            if s == -1 or e == -1 or e <= s:
                return None
            text = text[s : e + 1]
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return None
        try:
            return AdviceList(advice=raw)
        except Exception:
            return None

    @staticmethod
    def _checkLLMadvice(advice, errors: list[ErrorSnippet]):
        """幻觉检查：建议行号必须落在某个错误片段的行号范围内。

        越界建议丢弃（幻觉）；合法项保留；全越界返回 None（触发重试）。
        """
        from algo_framework.utils.advice_schema import to_modify_patterns

        ranges = [(e.start_line, e.end_line) for e in errors]
        kept, dropped = [], 0
        for item in advice.advice:
            if any(s <= item.line <= t for s, t in ranges):
                kept.append(item)
            else:
                dropped += 1
        if dropped:
            print(f"丢弃 {dropped} 条行号越界的建议（幻觉）")
        if not kept:
            return None
        return to_modify_patterns(advice.__class__(advice=kept))

    @staticmethod
    def getFallbackAdvice(errors: list[ErrorSnippet]):
        # TODO:fallback的处理就是直接删除errors的代码片段？即我们放弃对这些片段的架构分类标注
        return [
            ModifyPattern(before_pattern=error.code_content, after_pattern="<null>")
            for error in errors
        ]

    @staticmethod
    def rewriteContent(
        args,
        content: str = None,
        errors: list[ErrorSnippet] = None,
        advice: list[ModifyPattern] = None,
    ) -> tuple[str, list[DepRelation]]:
        # TODO:对于每个错误看看是否可以匹配建议，如果匹配的话，先生成一条tagTarget_relation，然后修改content的内容
        # WARNING: 修改content的时候**不能改变error原本的行数**，例如不能5行变4行，
        # 因为之后还要对这个content用ts分析，如果行号变了，那么就是不同的tag_target了
        content, errors, advice = args
        tagTarget_relations = []
        content_lines = content.splitlines()
        # 遍历所有修改建议
        for suggestion in advice:
            before_pattern = re.escape(suggestion.before_pattern)  # 将特殊字符转义
            after_pattern = re.escape(suggestion.after_pattern)  # 将特殊字符转义
            # 跨行匹配
            multi_line_pattern = re.compile(
                before_pattern, re.DOTALL
            )  # DOTALL 允许'.'匹配换行符
            # 查找所有匹配的跨行代码块
            for error in errors:
                error_content = error.code_content
                start_line = error.start_line - 1  # 由于行号从1开始，列表索引从0开始
                end_line = error.end_line
                matches = multi_line_pattern.finditer(error_content)

                if after_pattern == "<null>":
                    for match in matches:
                        # 在跨行代码块的地方，用空白行替换掉，确保行数不变
                        matched_text = error_content[match.start() : match.end()]
                        matched_lines = matched_text.splitlines()
                        # 生成等长的空白行，确保删除的行数与原始行数一致
                        replacement_lines = [" " * len(line) for line in matched_lines]
                        replacement_text = "\n".join(replacement_lines)
                        error_content = (
                            error_content[: match.start()]
                            + replacement_text
                            + error_content[match.end() :]
                        )
                        # 替换掉代码块，保持原来的行数
                        content_lines[start_line:end_line] = error_content.splitlines()
                        # 记录标签关系
                        # tagTarget_relations.append(DepRelation(match, suggestion))
                # 对content进行正则匹配和替换
                else:
                    for match in matches:
                        matched_text = error_content[match.start() : match.end()]
                        # 在调用末尾添加分号
                        replacement_text = re.sub(
                            before_pattern, after_pattern, matched_text
                        )
                        error_content = (
                            error_content[: match.start()]
                            + replacement_text
                            + error_content[match.end() :]
                        )
                        # 替换掉代码块，保持原来的行数
                        content_lines[start_line:end_line] = error_content.splitlines()
                        # 记录标签关系
                        # tagTarget_relations.append(DepRelation(match, suggestion))
        return "\n".join(content_lines), tagTarget_relations

    # 嵌入模型单例缓存：每次 vectorize 都 new SentenceTransformer 会
    # 重新加载 103 权重（数秒×N 次调用），进程内复用一个实例
    _embedding_model = None

    @classmethod
    def _get_embedding_model(cls):
        if cls._embedding_model is None:
            cls._embedding_model = SentenceTransformer(
                resource_path("../models/all-MiniLM-L6-v2"), device="cpu"
            )
        return cls._embedding_model

    @staticmethod
    def vectorize(errors: list[ErrorSnippet]) -> dict[ErrorSnippet, VectorType]:
        # 计算 errors 的向量，返回 <error, vector> 字典
        # 注意：ph.map 以 (错误列表,) 的单参数元组形式传入（_make_map_args
        # 的 path_arg + parsed_args 拼接），因此 errors[0] 才是真正的
        # ErrorSnippet 列表；兼容直接传列表的调用形态
        error_list = errors[0] if (isinstance(errors, tuple) and errors and isinstance(errors[0], list)) else errors
        embedding_model = CodeRewriter._get_embedding_model()
        embeddings = {
            error_snippet: embedding_model.encode(error_snippet.code_content)
            for error_snippet in error_list
        }
        return embeddings

    @staticmethod
    def rewrite(
        file_paths: list[str],
        _,
        file_errors: FileResultDict[list[ErrorSnippet]],
    ) -> tuple[FileResultDict[list[DepRelation]], list[ModifyPattern]]:
        def _read_file(p):
            with open(p[0], "r") as f:
                return f.read()

        def _write_file(args):
            p, content = args
            with open(p, "w") as f:
                f.write(content)

        check_and_update(task_data["task_id_saved"], 7)

        code_rewritter = CodeRewriter()
        file_content = ph.map(file_paths, _read_file, use_path=True)
        file_error_vector_dicts: FileResultDict[dict[ErrorSnippet, VectorType]] = (
            ph.map(file_paths, CodeRewriter.vectorize, file_errors)
        )
        errors = ph.de_file_and_merge(file_errors)
        file_tagTarget_relations_total = ph.map(file_paths, lambda file_path: [])

        total_advice = []
        while len(errors) > 0:
            check_and_update(task_data["task_id_saved"], task_data["task_progress"])
            task_data["task_progress"] += 1
            if task_data["task_progress"] > 65:
                task_data["task_progress"] = 65
            print(
                f"第 {code_rewritter.rounds + 1}/{CodeRewriter.MAX_ROUNDS} 轮，"
                f"当前还有 {len(errors)} 处错误需要重写..."
            )
            code_rewritter.rounds += 1
            code_rewritter.recordHistory(errors)
            useLLM = code_rewritter.choose_llm_or_fallback(
                file_paths, file_error_vector_dicts, file_content
            )
            print(f"本轮重写使用 {'LLM' if useLLM else 'Fallback'} 策略")
            if useLLM:
                selected_errors = code_rewritter.rankTopXErrors(
                    ph.de_file_and_merge(file_error_vector_dicts)
                )
                advice = code_rewritter.getLLMadvice(selected_errors)

            else:
                advice = CodeRewriter.getFallbackAdvice(errors)
            total_advice.extend(advice)
            file_content, file_tagTarget_relations = ph.map_out_tuple(
                file_paths,
                CodeRewriter.rewriteContent,
                file_content,
                file_errors,
                advice,
            )

            def _merge_tagTarget_relations(args):
                total, new = args
                return total + new

            file_tagTarget_relations_total = ph.map(
                file_paths,
                _merge_tagTarget_relations,
                file_tagTarget_relations_total,
                file_tagTarget_relations,
            )
            _, file_errors = ph.map_out_tuple(file_paths, sct.scan_code, file_content)
            errors = ph.de_file_and_merge(file_errors)

            def filter_errors_by_vector(
                args,
                error_vector_dict: dict[ErrorSnippet, VectorType] = None,
                errors: list[ErrorSnippet] = None,
            ) -> dict[ErrorSnippet, VectorType]:
                error_vector_dict, errors = args
                return {
                    error: vector
                    for error, vector in error_vector_dict.items()  # 使用 .items() 来遍历字典
                    if error in errors  # 只保留在 errors 列表中的错误
                }

            file_error_vector_dicts = ph.map(
                file_paths,
                filter_errors_by_vector,
                file_error_vector_dicts,
                file_errors,
            )

        ph.map(file_paths, _write_file, file_content, use_path=True)

        # 原实现误传 task_progress 当 task_id：进度 68 写错行、killed 检查错任务
        check_and_update(task_data["task_id_saved"], 68)

        return file_tagTarget_relations_total, total_advice
