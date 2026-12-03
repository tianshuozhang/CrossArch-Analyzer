"""LLM 配置模块

从环境变量读取 LLM 的 model / api_key / base_url 等配置，
支持可选的后端根目录 .env 文件（无第三方依赖的简易解析）。

环境变量：
    LLM_MODEL        模型名称（默认 deepseek-v3:671b）
    LLM_API_KEY      API Key（必填，占位时为空）
    LLM_BASE_URL     API Base URL（默认 https://uni-api.cstcloud.cn/v1）
    LLM_TEMPERATURE  采样温度（默认 0.2）

注意：密钥不写入代码库，请在 .env（不入库）或环境变量中配置。
"""

import os
from pathlib import Path

# 后端根目录（algo_framework/utils/ 的上两级）
_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_dotenv(path: Path) -> None:
    """简易 .env 加载器：KEY=VALUE 行，支持 # 注释，不覆盖已有环境变量。"""
    if not path.is_file():
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key, value = key.strip(), value.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        # .env 读取失败时静默忽略，仅使用进程环境变量
        pass


_load_dotenv(_BACKEND_ROOT / ".env")


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def get_llm_config() -> dict:
    """返回构建 ChatOpenAI 所需的配置字典。"""
    return {
        "model": _env("LLM_MODEL", "deepseek-v3:671b"),
        "openai_api_key": _env("LLM_API_KEY") or _env("OPENAI_API_KEY", ""),
        "openai_api_base": _env("LLM_BASE_URL", "https://uni-api.cstcloud.cn/v1"),
        "temperature": float(_env("LLM_TEMPERATURE", "0.2")),
    }


def is_llm_configured() -> bool:
    """API Key 是否已配置（未配置时调用方可以跳过/降级 LLM 相关步骤）。"""
    return bool(get_llm_config()["openai_api_key"])
