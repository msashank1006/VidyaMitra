import asyncio
import json
import logging
from typing import Any, Dict, List, Optional
import httpx

from app.config import Settings, get_settings

logger = logging.getLogger("vidyamitra.ai.groq")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


class AIProviderError(Exception):
    """Raised when GroqCloud is unconfigured, unreachable, rate-limited, or returns invalid output."""


class BaseAIClient:
    async def generate_json(
        self, system_prompt: str, user_prompt: str, temperature: float = 0.2
    ) -> Dict[str, Any]:
        raise NotImplementedError

    async def generate_text(
        self, messages: List[Dict[str, str]], temperature: float = 0.3
    ) -> str:
        raise NotImplementedError


class GroqAIClient(BaseAIClient):
    """Reusable async GroqCloud REST client with timeouts and bounded retries."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.last_usage: Dict[str, int] = {}
        self.stats: Dict[str, int] = {
            "attempted": 0,
            "succeeded": 0,
            "failed": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }

    async def _post_completion(self, payload: Dict[str, Any]) -> str:
        api_key = self.settings.GROQ_API_KEY.strip()
        if not api_key or "your_groq" in api_key.lower():
            raise AIProviderError(
                "GroqCloud API key is not configured. Set GROQ_API_KEY in backend/.env."
            )

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        max_attempts = max(self.settings.GROQ_MAX_RETRIES, 0) + 1
        last_error = "GroqCloud request failed."

        async with httpx.AsyncClient(timeout=self.settings.GROQ_TIMEOUT_SECONDS) as client:
            for attempt in range(max_attempts):
                self.stats["attempted"] += 1
                try:
                    resp = await client.post(GROQ_CHAT_URL, headers=headers, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        usage = data.get("usage") or {}
                        p_tok = int(usage.get("prompt_tokens") or 0)
                        c_tok = int(usage.get("completion_tokens") or 0)
                        t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
                        self.last_usage = {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": t_tok}
                        self.stats["succeeded"] += 1
                        self.stats["prompt_tokens"] += p_tok
                        self.stats["completion_tokens"] += c_tok
                        self.stats["total_tokens"] += t_tok
                        return str(data["choices"][0]["message"]["content"])
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                        retry_hdr = resp.headers.get("Retry-After")
                        wait_s = 0.5 * (2**attempt)
                        if retry_hdr:
                            try:
                                wait_s = max(wait_s, min(float(retry_hdr), 20.0))
                            except ValueError:
                                pass
                        elif resp.status_code == 429:
                            wait_s = max(wait_s, 2.0 * (2**attempt))
                        await asyncio.sleep(wait_s)
                        continue
                    self.stats["failed"] += 1
                    if resp.status_code == 401:
                        raise AIProviderError("GroqCloud authentication failed.")
                    if resp.status_code == 429:
                        raise AIProviderError("GroqCloud rate limit exceeded. Please try again shortly.")
                    raise AIProviderError(f"GroqCloud returned status {resp.status_code}.")
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = "GroqCloud request timed out or encountered a network error."
                    if attempt < max_attempts - 1:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    self.stats["failed"] += 1
                    raise AIProviderError(last_error) from exc
                except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
                    self.stats["failed"] += 1
                    raise AIProviderError("Unexpected response structure from GroqCloud.") from exc

        self.stats["failed"] += 1
        raise AIProviderError(last_error)

    async def generate_json(
        self, system_prompt: str, user_prompt: str, temperature: float = 0.2
    ) -> Dict[str, Any]:
        payload = {
            "model": self.settings.GROQ_MODEL_ID,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        raw = await self._post_completion(payload)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning("GroqCloud returned non-JSON output")
            raise AIProviderError("AI provider returned malformed JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("AI provider JSON output must be an object.")
        return parsed

    async def generate_text(
        self, messages: List[Dict[str, str]], temperature: float = 0.3
    ) -> str:
        payload = {
            "model": self.settings.GROQ_MODEL_ID,
            "temperature": temperature,
            "messages": messages,
        }
        return await self._post_completion(payload)


_ai_override: Optional[BaseAIClient] = None


def set_ai_client_override(client: Optional[BaseAIClient]) -> None:
    """Inject a mocked AI client during automated tests."""
    global _ai_override
    _ai_override = client


def get_ai_client(settings: Optional[Settings] = None) -> BaseAIClient:
    if _ai_override is not None:
        return _ai_override
    return GroqAIClient(settings or get_settings())
