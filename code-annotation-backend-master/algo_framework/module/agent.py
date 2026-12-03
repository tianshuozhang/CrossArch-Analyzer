from algo_framework.utils.state_manager import StateManager
from algo_framework.utils.memory_manager import MemoryManager
from algo_framework.utils.rela_path import resource_path
from algo_framework.utils.llm_config import get_llm_config, is_llm_configured, build_http_client

from langchain_openai import ChatOpenAI
from langchain_classic.memory import ConversationBufferWindowMemory
from datetime import datetime
from langchain_core.messages import BaseMessage
from typing import List


class BaseLLMAgent:
    """report_Agent / rewrite_Agent 共用的 LLM 构建逻辑"""

    def _build_llm(self, temperature: float | None = None) -> ChatOpenAI:
        config = get_llm_config()
        if temperature is not None:
            config["temperature"] = temperature
        if not config["openai_api_key"]:
            # 未配置 key 时给占位符，使 ChatOpenAI 可以实例化；
            # 真正调用前由 is_llm_configured() 分支降级，不会发起请求
            config["openai_api_key"] = "not-configured"
        http_client = build_http_client()
        if http_client is not None:
            config["http_client"] = http_client
        return ChatOpenAI(**config)


class report_Agent(BaseLLMAgent):
    def __init__(self, system_prompt: str, agent_id: str = "orchestrator_001"):
        self.system_prompt = system_prompt

        self.llm = self._build_llm()
        self.state_manager = StateManager()
        # 分层记忆：
        # 1. 长期/项目知识库 (MemoryManager)：分析结果等结构化数据，语义检索
        self.long_term_knowledge = MemoryManager(
            model_name=resource_path("../models/all-MiniLM-L6-v2")
        )

        # 2. 短期/会话记忆 (ConversationBufferWindowMemory)：当前会话的对话历史
        self.session_memory = ConversationBufferWindowMemory(
            k=50,
            memory_key="chat_history",
            return_messages=True,
        )
        self.agent_id = agent_id
        # 当前状态（会话记忆不做持久化，跨进程只恢复可序列化的字段）
        self.current_state = {
            "agent_id": self.agent_id,
            "last_analyzed_code": None,
            "last_analysis_result": None,
            "created_time": datetime.now().isoformat(),
        }
        self.load_agent_state()
        self.load_agent_memories()

    def get_response(self, user_prompt: str) -> str:
        context = self.build_context(user_prompt)
        response = self.llm.invoke(
            [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": context},
            ]
        )
        self.current_state["last_analysis_result"] = response.content
        self.current_state["last_analyzed_code"] = user_prompt
        self.session_memory.save_context(
            {"input": user_prompt}, {"output": response.content}
        )
        self.long_term_knowledge.add_memory(
            importance=0.5,
            memory_type="analysis_result",
            content=response.content,
            metadata={"timestamp": datetime.now().isoformat(), "input": user_prompt},
        )
        self.save_agent_state()
        self.save_agent_memories()
        return response.content

    def load_agent_state(self, version: str = "latest", format_type: str = "json"):
        """加载Agent状态"""
        state = self.state_manager.load_state(self.agent_id, format_type, version)
        if state:
            self.current_state.update(state.get("current_state", {}))
            print("load existing agent state")
            return True
        print("initialize new agent state")
        return False

    def load_agent_memories(self, version: str = "latest", format_type: str = "json"):
        """加载Agent记忆"""
        return self.long_term_knowledge.load_memories(
            agent_id=self.agent_id, format_type=format_type, version=version
        )

    def save_agent_state(self, format_type: str = "json"):
        """保存Agent状态"""
        state_to_save = {
            "current_state": self.current_state,
            "memory_count": len(self.long_term_knowledge.memories),
            "last_saved": datetime.now().isoformat(),
        }

        return self.state_manager.save_state(self.agent_id, state_to_save, format_type)

    def build_context(self, user_prompt: str) -> str:
        """构建分层记忆上下文：会话历史 + 长期记忆摘要 + 相关记忆"""
        memory_summary = self.long_term_knowledge.summarize_memories(max_tokens=3000)
        relevant_memories = self.long_term_knowledge.retrieve_relevant_memories(
            user_prompt,
            memory_type="analysis_result",
            top_k=3,
        )
        context_parts = []
        history_vars = self.session_memory.load_memory_variables({})
        chat_history_messages: List[BaseMessage] = history_vars.get("chat_history", [])

        if chat_history_messages:
            formatted_history = "\n".join(
                [
                    f"[{msg.type.capitalize()}]: {msg.content}"
                    for msg in chat_history_messages
                ]
            )
            context_parts.append("【会话历史摘要】")
            context_parts.append(formatted_history)
            context_parts.append("###")
        context_parts.append("【长期记忆摘要】")
        context_parts.append(memory_summary)
        context_parts.append("###")
        context_parts.append("【相关记忆】")
        context_parts.append(
            "\n".join([memory.content for memory in relevant_memories])
        )

        return "\n".join(context_parts)

    def save_agent_memories(self, format_type: str = "json"):
        """保存Agent记忆"""
        return self.long_term_knowledge.save_memories(
            agent_id=self.agent_id, format_type=format_type
        )


class rewrite_Agent(BaseLLMAgent):
    def __init__(self, system_prompt: str, agent_id: str = "orchestrator_001"):
        self.system_prompt = system_prompt
        self.llm = self._build_llm()

    def get_response(self, user_prompt: str) -> str:

        response = self.llm.invoke(
            [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        )
        return response.content
