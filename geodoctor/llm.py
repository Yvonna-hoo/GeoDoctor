# -*- coding: utf-8 -*-
"""可选 LLM 适配层（OpenAI 兼容 /chat/completions）。

设计边界：LLM 只负责“提议”（改写情境、生成讲评话术），
所有结构化结论必须回到规则层校验，因此没有 API Key 也能完整运行。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    raise LLMError(f"模型返回中未找到 JSON：{text[:120]}")


class LLMClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int = 60,
    ):
        self.base_url = (base_url or os.environ.get("GEO_LLM_BASE_URL") or "https://api.deepseek.com").rstrip("/")
        self.api_key = api_key or os.environ.get("GEO_LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
        self.model = model or os.environ.get("GEO_LLM_MODEL") or "deepseek-v4-flash"
        self.chat_path = os.environ.get("GEO_LLM_CHAT_PATH") or "/chat/completions"
        self.auth_header = os.environ.get("GEO_LLM_AUTH_HEADER") or "Authorization"
        self.auth_scheme = os.environ.get("GEO_LLM_AUTH_SCHEME", "Bearer")
        self.timeout = timeout

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict:
        token = f"{self.auth_scheme} {self.api_key}".strip() if self.auth_scheme else self.api_key
        return {
            "Content-Type": "application/json",
            self.auth_header: token,
        }

    def _post(self, messages: list[dict], temperature: float = 0.2) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        request = urllib.request.Request(
            f"{self.base_url}{self.chat_path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise LLMError(f"LLM 请求失败：{exc}") from exc
        except json.JSONDecodeError as exc:
            raise LLMError("LLM 响应不是合法 JSON") from exc
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"LLM 响应结构异常：{data}") from exc

    def chat(self, system: str, user: str, temperature: float = 0.2) -> str:
        if not self.available:
            raise LLMError("未配置 GEO_LLM_API_KEY，LLM 功能不可用")
        return self._post(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
        )

    def chat_messages(self, messages: list[dict], temperature: float = 0.3) -> str:
        """多轮对话（追问用）。messages 需含 system 与若干 user/assistant。"""
        if not self.available:
            raise LLMError("未配置模型，无法对话")
        return self._post(messages, temperature=temperature)

    def chat_vision(
        self,
        system: str,
        user: str,
        image_data_url: str,
        temperature: float = 0.1,
    ) -> str:
        """OpenAI 兼容的多模态消息；模型必须支持 image_url。"""
        if not self.available:
            raise LLMError("未配置 GEO_LLM_API_KEY，无法识图")
        if not image_data_url.startswith("data:image/"):
            raise LLMError("图片必须是 data:image/... 的 base64 格式")
        return self._post(
            [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user},
                        {"type": "image_url", "image_url": {"url": image_data_url}},
                    ],
                },
            ],
            temperature=temperature,
        )

    def chat_json(self, system: str, user: str, temperature: float = 0.2) -> dict:
        return _extract_json(self.chat(system, user, temperature=temperature))


def client_or_none() -> LLMClient | None:
    client = LLMClient()
    return client if client.available else None
