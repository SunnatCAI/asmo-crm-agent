"""Google Gemini backend (bepul tarif bilan sinash uchun). Vositalar va CRM mantiqi ai.Agent bilan umumiy."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

if TYPE_CHECKING:
    from .ai import Agent, ChatCtx

log = logging.getLogger(__name__)

TECH_ERROR = "Kechirasiz, hozir texnik nosozlik. Birozdan so'ng qayta yozing yoki qo'ng'iroq qiling 🙏"
HANDOFF_TEXT = "Savolingizni menejerimizga yetkazdim, tez orada javob beradi 😊"


def _declarations(tools: list[dict]) -> list[types.FunctionDeclaration]:
    out = []
    for t in tools:
        schema = {k: v for k, v in t["input_schema"].items() if k != "additionalProperties"}
        out.append(types.FunctionDeclaration(name=t["name"], description=t["description"],
                                             parameters_json_schema=schema))
    return out


def dump(content: types.Content) -> dict:
    return content.model_dump(mode="json", exclude_none=True)


def load(d: dict) -> types.Content:
    return types.Content.model_validate(d)


RETRYABLE = {429, 500, 503, 504}
STRONG_VISION_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash")


class GeminiBackend:
    def __init__(self, api_key: str, model: str, fallback_model: str = ""):
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=45_000, retry_options=types.HttpRetryOptions(attempts=1)))
        self.models = [m for m in (model, fallback_model) if m]

    async def _generate(self, contents, config) -> types.GenerateContentResponse:
        """Asosiy model band bo'lsa (503/504/429), zaxira modelga o'tadi."""
        last: Exception | None = None
        for m in self.models:
            try:
                return await self.client.aio.models.generate_content(model=m, contents=contents, config=config)
            except genai_errors.APIError as e:
                last = e
                if getattr(e, "code", None) not in RETRYABLE:
                    raise
                log.warning("Gemini %s band (%s), keyingi modelga o'tiladi", m, e.code)
        assert last is not None
        raise last

    def _config(self, system_text: str, tools: list[dict] | None) -> types.GenerateContentConfig:
        kw: dict = dict(system_instruction=system_text,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        if tools:
            kw["tools"] = [types.Tool(function_declarations=_declarations(tools))]
        return types.GenerateContentConfig(**kw)

    async def reply(self, agent: "Agent", ctx: "ChatCtx", text: str, tools: list[dict],
                    max_age_s: float, max_messages: int, max_rounds: int,
                    image: tuple[bytes, str] | None = None) -> str:
        key = ctx.chat_key + "#gemini"
        history = [load(d) for d in agent.store.load_conversation(key, max_age_s, max_messages)]
        user_text = types.Part(text=f"[MIJOZ: {ctx.display}] {text}")
        user_idx = len(history)
        parts = [types.Part.from_bytes(data=image[0], mime_type=image[1]), user_text] if image else [user_text]
        history.append(types.Content(role="user", parts=parts))
        config = self._config(agent.system_text(), tools)
        final_text = ""
        try:
            for _ in range(max_rounds):
                resp = await self._generate(history, config)
                cand = resp.candidates[0] if resp.candidates else None
                if cand is None or cand.content is None:
                    reason = cand.finish_reason if cand else resp.prompt_feedback
                    log.warning("Gemini bo'sh javob: %s", reason)
                    agent.store.reset_conversation(key)
                    await agent.notify_staff(ctx, "⚠️ Bot javob bera olmadi", text[:500])
                    return HANDOFF_TEXT
                history.append(cand.content)
                calls = resp.function_calls or []
                if calls:
                    parts = []
                    for fc in calls:
                        out, is_err = await agent.run_tool(ctx, fc.name, dict(fc.args or {}))
                        parts.append(types.Part.from_function_response(
                            name=fc.name, response={"error" if is_err else "result": out}))
                    history.append(types.Content(role="user", parts=parts))
                    continue
                final_text = (resp.text or "").strip()
                break
        except genai_errors.APIError as e:
            log.error("Gemini API xatosi %s: %s", getattr(e, "code", "?"), e)
            return TECH_ERROR

        if image:   # rasm baytlarini tarixda saqlamaymiz (baza shishmasin), o'rniga belgi qoladi
            history[user_idx] = types.Content(role="user", parts=[
                types.Part(text="(mijoz shu xabar bilan rasm yuborgan edi)"), user_text])
        agent.store.save_conversation(key, [dump(c) for c in history])
        return final_text or HANDOFF_TEXT

    async def describe_image(self, data: bytes, mime: str, prompt: str, strong: bool = False) -> str:
        contents = [types.Part.from_bytes(data=data, mime_type=mime), types.Part(text=prompt)]
        if strong:   # ko'rish aniqligi muhim (rasm burchagi): kuchliroq modellar, band bo'lsa oddiysiga o'tadi
            for m in STRONG_VISION_MODELS:
                try:
                    resp = await self.client.aio.models.generate_content(model=m, contents=contents)
                    return (resp.text or "").strip()
                except genai_errors.APIError as e:
                    log.warning("Gemini %s: %s", m, getattr(e, "code", e))
        resp = await self._generate(contents, types.GenerateContentConfig())
        return (resp.text or "").strip()

    async def one_shot(self, system_text: str, prompt: str) -> str:
        try:
            resp = await self._generate(prompt, self._config(system_text, None))
        except genai_errors.APIError:
            log.exception("Gemini kommentariya xatosi")
            return "SKIP"
        return (resp.text or "").strip() or "SKIP"
