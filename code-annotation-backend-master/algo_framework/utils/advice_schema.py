"""LLM 修复建议的结构化输出定义。

改进①（结构化输出层）：
- LLM 建议以 JSON 数组输出，用 AdviceItem 描述每条建议
- Pydantic 校验 + 白名单动作，杜绝幻觉格式的建议
- 上限 N 条，防 LLM 灌水
"""

from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Literal


class AdviceItem(BaseModel):
    """一条修复建议：对第 line 行的宏做 action 操作。

    - action="delete"       删除该宏（line 行只含宏时）
    - action="replace"      替换为标准 C++ 关键字（value 字段给出关键字）
    - action="add_semicolon" 在宏调用末尾补分号
    """

    line: int = Field(ge=1, description="行号（1 起）")
    macro: str = Field(min_length=1, max_length=200, description="宏名")
    action: Literal["delete", "replace", "add_semicolon"]
    value: str | None = Field(
        default=None, max_length=64, description="replace 动作的目标关键字"
    )

    @model_validator(mode="after")
    def _replace_needs_value(self):
        if self.action == "replace" and not self.value:
            raise ValueError("action=replace 时 value 不能为空")
        return self


class AdviceList(BaseModel):
    """LLM 返回的建议集合。"""

    advice: list[AdviceItem] = Field(default_factory=list, max_length=50)


# 动作 → ModifyPattern 的 after_pattern 映射（add_semicolon 的 after 由宏名拼接）
def to_modify_patterns(advice: AdviceList) -> list:
    """把校验后的建议转为流水线用的 ModifyPattern 列表。

    约定沿用 rewriteContent 的解析：
    - delete        -> after_pattern="<null>"（整块替换为等长空白行）
    - replace       -> after_pattern=关键字
    - add_semicolon -> before="NAME(...)", after="NAME(...);"
    """
    from algo_framework.utils.data_structures import ModifyPattern

    patterns = []
    for item in advice.advice:
        if item.action == "delete":
            patterns.append(
                ModifyPattern(before_pattern=item.macro, after_pattern="<null>")
            )
        elif item.action == "replace":
            patterns.append(
                ModifyPattern(before_pattern=item.macro, after_pattern=item.value)
            )
        else:  # add_semicolon
            patterns.append(
                ModifyPattern(
                    before_pattern=f"{item.macro}(...)",
                    after_pattern=f"{item.macro}(...);",
                )
            )
    return patterns
