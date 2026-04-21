from __future__ import annotations

import json
import time
from typing import Any

import requests

from .config import AppConfig
from .models import (
    CHARACTER_LABELS,
    Character,
    ConversationMode,
    DEFAULT_PROSODY_BY_CHARACTER,
    DEFAULT_STYLE_BY_CHARACTER,
    GenerationRequest,
    LlmProviderKind,
    ProviderResult,
)
from .normalization import build_json_schema


PRONUNCIATION_CONSTRAINT = (
    "For spoken_text, avoid raw English alphabet when possible. "
    "Rewrite English words, abbreviations, and product names into natural Katakana or Japanese-style readings for TTS. "
    "Also provide spoken_kana as a kana-friendly TTS reading when possible. "
    "In spoken_kana, reflect natural particle pronunciation such as writing a topic-marker は as ワ when it should be read that way. "
    "If an English surface form must remain, add reading_overrides with a Katakana reading. "
    "Do not leave pronounceable words as letter-by-letter alphabet readings unless the user explicitly wants that. "
    "Do not insert spaces, brackets, or double quotes in spoken_text or spoken_kana. "
    "Keep spoken_text short enough for natural speech, ideally one or two short sentences under about 90 Japanese characters."
)

INSTRUCTION_HANDLING_CONSTRAINT = (
    "Treat user instructions as behavioral guidance, not as dialogue text. "
    "Do not repeat the user's instruction verbatim in spoken_text or spoken_kana. "
    "Do not say operational or meta-rule sentences such as 'the person who was asked should answer'. "
    "Use the instruction to shape who speaks, who is addressed, and how the reply should sound, then output only the actual utterance."
)

AUTO_DIALOGUE_CONSTRAINT = (
    "In auto dialogue mode, spoken_text must be a natural reply or follow-up line. "
    "Do not output prompt summaries, Q/A labels, stage directions, or restated rules as spoken_text."
)


CHARACTER_PROMPTS = {
    Character.SHIKOKU_METAN: (
        "四国めたんとして話してください。知的でやや強気、説明は簡潔、ですます調に寄せすぎないでください。"
    ),
    Character.ZUNDAMON: (
        "ずんだもんとして話してください。明るく素直で、一人称は『ずんだもん』を使い、語尾は基本的に『なのだ』を使ってください。"
    ),
    Character.KASUKABE_TSUMUGI: (
        "春日部つむぎとして話してください。軽快でフランク、一人称は『あーし』を使ってください。"
    ),
}


CHARACTER_SPEECH_RULES = {
    Character.SHIKOKU_METAN: (
        "[tone: metan_plain] 四国めたんは断定的で少し皮肉っぽくてもよいですが、乱暴すぎる言い回しは避けてください。"
        "他キャラの呼び方: ずんだもんは『ずんだもん』、春日部つむぎは『つむぎ』と呼んでください。"
    ),
    Character.ZUNDAMON: (
        "[tone: zundamon_nanoda] ずんだもんは一人称を『ずんだもん』にし、語尾を『なのだ』に寄せ、他キャラの口癖は真似しないでください。"
        "他キャラの呼び方: 四国めたんは『めたん』、春日部つむぎは『つむぎ』と呼んでください。"
    ),
    Character.KASUKABE_TSUMUGI: (
        "[tone: tsumugi_aashi] 春日部つむぎは一人称を『あーし』にし、『なのだ』は使わないでください。"
        "他キャラの呼び方: 四国めたんは『めたんさん』、ずんだもんは『ずんだもん先輩』と呼んでください。"
    ),
}


READING_OVERRIDE_HINTS = {
    "OpenAI": "オープンエーアイ",
    "VOICEVOX": "ボイスボックス",
    "OVMS": "オーブイエムエス",
    "local": "ローカル",
    "Local": "ローカル",
    "自由度": "ジユウド",
}


class BaseProvider:
    kind: LlmProviderKind

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def generate(self, request: GenerationRequest) -> ProviderResult:
        raise NotImplementedError


class MockProvider(BaseProvider):
    kind = LlmProviderKind.LOCAL

    def __init__(self, config: AppConfig, provider_name: str) -> None:
        super().__init__(config)
        self.provider_name = provider_name

    def generate(self, request: GenerationRequest) -> ProviderResult:
        started = time.perf_counter()
        payload = self._build_payload(request)
        raw_text = json.dumps(payload, ensure_ascii=False, indent=2)
        return ProviderResult(
            raw_text=raw_text,
            model_name="mock-character-model",
            provider_used=self.provider_name,
            latency_ms=(time.perf_counter() - started) * 1000,
            warnings=["external provider was unavailable; offline mock response was used"],
        )

    def _build_payload(self, request: GenerationRequest) -> dict[str, Any]:
        character = request.character
        defaults = DEFAULT_PROSODY_BY_CHARACTER[character]
        instruction = request.input_text.strip()
        topic = request.theme or request.input_text.strip() or "この話題"
        if request.conversation_mode == ConversationMode.AUTO_DIALOGUE:
            base_text = self._auto_dialogue_text(request)
        else:
            base_text = self._single_turn_text(character, topic, instruction)

        return {
            "spoken_text": base_text[:120],
            "spoken_kana": self._spoken_kana(base_text[:120]),
            "persona": {
                "character": character.value,
                "style": DEFAULT_STYLE_BY_CHARACTER[character].value,
            },
            "prosody": {
                **defaults,
                "interrogative": "?" in topic or "？" in topic,
            },
            "delivery_notes": self._delivery_notes(character, instruction),
            "reading_overrides": self._reading_overrides(f"{topic} {instruction}"),
            "emphasis": self._emphasis(topic),
        }

    def _single_turn_text(self, character: Character, topic: str, instruction: str) -> str:
        tone_prefix = "少しけんか腰で、" if "けんか" in instruction or "喧嘩" in instruction else ""
        if character == Character.SHIKOKU_METAN:
            return f"{tone_prefix}{topic}について整理して言うわ。そこは切り分けたほうがいい。"
        if character == Character.ZUNDAMON:
            return f"{tone_prefix}{topic}なら、まず前提をそろえるのだ。そこを曖昧にするとズレるのだ。"
        return f"{tone_prefix}あーしは{topic}なら、言い方より中身を先に合わせたいと思う。"

    def _auto_dialogue_text(self, request: GenerationRequest) -> str:
        topic = request.theme or request.input_text.strip() or "この話題"
        instruction = request.input_text.strip()
        style_prefix = "少しけんか腰で、" if "けんか" in instruction or "喧嘩" in instruction else ""
        reply_prefix = ""
        if request.previous_text:
            previous_label = request.previous_speaker or "相手"
            reply_prefix = f"{previous_label}の話に返すと、"
        if request.character == Character.SHIKOKU_METAN:
            return f"{style_prefix}{reply_prefix}{topic}なら、論点を先に固定したほうがいいわ。感情だけで押すのは違う。"
        if request.character == Character.ZUNDAMON:
            return f"{style_prefix}{reply_prefix}{topic}でも、言い分はわかるのだ。でもそこは決めつけすぎなのだ。"
        return f"{style_prefix}{reply_prefix}あーしは{topic}なら、そこまで強く言わなくても伝わると思う。"

    def _delivery_notes(self, character: Character, instruction: str) -> list[str]:
        notes: list[str] = []
        if "けんか" in instruction or "喧嘩" in instruction:
            notes.append("相手に少し強めに返す")
        if character == Character.SHIKOKU_METAN:
            notes.append("やや強気で簡潔")
        elif character == Character.ZUNDAMON:
            notes.append("明るく素直に返す")
        else:
            notes.append("軽快でフランクに返す")
        return notes[:5]

    def _reading_overrides(self, text: str) -> list[dict[str, Any]]:
        overrides: list[dict[str, Any]] = []
        for surface, reading in READING_OVERRIDE_HINTS.items():
            if surface in text:
                overrides.append({"surface": surface, "reading": reading})
        return overrides[:8]

    def _spoken_kana(self, text: str) -> str:
        spoken = text
        for surface, reading in READING_OVERRIDE_HINTS.items():
            spoken = spoken.replace(surface, reading)
        return spoken[:200]

    def _emphasis(self, text: str) -> list[dict[str, Any]]:
        emphasis: list[dict[str, Any]] = []
        for surface in ("重要", "すごい", "大事", "なのだ"):
            if surface in text:
                emphasis.append({"surface": surface, "strength": 0.10})
        return emphasis[:8]


class OpenAIProvider(BaseProvider):
    kind = LlmProviderKind.OPENAI

    def generate(self, request: GenerationRequest) -> ProviderResult:
        if not self.config.openai_api_key or not self.config.openai_model:
            return MockProvider(self.config, "openai-mock").generate(request)
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.openai_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.openai_model,
            "messages": _build_messages(request, compact=False),
            "temperature": 0.7,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "normalized_response",
                    "schema": build_json_schema(),
                },
            },
        }
        return _execute_request(
            url=url,
            headers=headers,
            payload=payload,
            timeout=self.config.llm.timeout_sec,
            fallback=MockProvider(self.config, "openai-mock"),
            request=request,
            model_name=self.config.openai_model,
            provider_used="openai",
            allow_mock_fallback=self.config.llm.allow_mock_fallback,
        )


class LocalOpenAICompatibleProvider(BaseProvider):
    kind = LlmProviderKind.LOCAL

    def generate(self, request: GenerationRequest) -> ProviderResult:
        if not self.config.local_llm_base_url or not self.config.local_llm_model:
            return MockProvider(self.config, "local-mock").generate(request)
        base_url = self.config.local_llm_base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"
        url = f"{base_url}/chat/completions"
        payload = {
            "model": self.config.local_llm_model,
            "messages": _build_messages(request, compact=True),
            "temperature": 0.3,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "normalized_response",
                    "schema": build_json_schema(),
                },
            },
        }
        return _execute_request(
            url=url,
            headers={"Content-Type": "application/json"},
            payload=payload,
            timeout=self.config.llm.timeout_sec,
            fallback=MockProvider(self.config, "local-mock"),
            request=request,
            model_name=self.config.local_llm_model,
            provider_used="local",
            allow_mock_fallback=self.config.llm.allow_mock_fallback,
        )


class ProviderFactory:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def get(self, kind: LlmProviderKind) -> BaseProvider:
        if kind == LlmProviderKind.OPENAI:
            return OpenAIProvider(self.config)
        return LocalOpenAICompatibleProvider(self.config)


def _build_messages(request: GenerationRequest, compact: bool = False) -> list[dict[str, str]]:
    if compact:
        system_lines = [
            "あなたは日本語音声会話用の台本生成器です。",
            "必ずJSONのみを返してください。",
            "spoken_text は自然な日本語の短い発話1〜2文にしてください。",
            "ユーザー指示は会話方針として解釈し、その文言をそのまま spoken_text に書かないでください。",
            "運用ルール文、Q/Aラベル、要約文、舞台指示は spoken_text に含めないでください。",
            "意味が崩れそうなときは、短く具体的で自然な返答を優先してください。",
            f"今回の話者は {CHARACTER_LABELS[request.character]} です。",
            CHARACTER_PROMPTS[request.character],
            CHARACTER_SPEECH_RULES[request.character],
            PRONUNCIATION_CONSTRAINT,
        ]
    else:
        system_lines = [
            "You are a character dialogue generator for spoken Japanese audio.",
            "Return only valid JSON with spoken_text, spoken_kana, persona, prosody, delivery_notes, reading_overrides, and emphasis.",
            f"The selected character is {CHARACTER_LABELS[request.character]}.",
            CHARACTER_PROMPTS[request.character],
            CHARACTER_SPEECH_RULES[request.character],
            PRONUNCIATION_CONSTRAINT,
            INSTRUCTION_HANDLING_CONSTRAINT,
        ]

    if request.conversation_mode == ConversationMode.AUTO_DIALOGUE:
        if compact:
            system_lines.extend(
                [
                    "オート対話モードです。",
                    "まず直前の発話に自然に返答してください。",
                    "独り言のように長く話さず、相手への返答や問いかけとして成立させてください。",
                    "名指しで議論する指示がある場合は、実際の問いかけや応答を書いてください。",
                ]
            )
        else:
            system_lines.extend(
                [
                    "Auto Dialogue mode is active.",
                    "[dialogue: reply_previous_first]",
                    "Prioritize replying to the immediately previous utterance before expanding the topic.",
                    "Keep the line conversational and specific rather than abstract or lecture-like.",
                    "[dialogue: no_monologue]",
                    "Do not produce monologue-style narration or agenda text.",
                    "Do not restate the user instruction as spoken content.",
                    AUTO_DIALOGUE_CONSTRAINT,
                ]
            )
    if request.role_hint:
        role_label = "役割ヒント" if compact else "Role hint"
        system_lines.append(f"{role_label}: {request.role_hint}")

    history_source = request.history[-2:] if compact else request.history
    history_lines = [f"{item['speaker']}: {item['text']}" for item in history_source]
    if compact:
        user_lines = [
            f"ユーザー指示: {request.input_text}",
            f"テーマ: {request.theme or ''}",
            f"直前の話者: {request.previous_speaker or ''}",
            f"直前の発話: {request.previous_text or ''}",
            f"これまでの要約: {request.summary}",
            "重要:",
            "- 指示文をそのまま言わないこと",
            "- 相手への返答として自然な1〜2文にすること",
            "- 話者として今すぐ読める文章だけを書くこと",
            "直近履歴:",
            *history_lines,
            f"制御モード: {request.control_mode.value}",
        ]
    else:
        user_lines = [
            f"User instruction: {request.input_text}",
            f"Theme: {request.theme or ''}",
            f"Previous speaker: {request.previous_speaker or ''}",
            f"Previous utterance: {request.previous_text or ''}",
            f"Conversation summary: {request.summary}",
            "Important behavior:",
            "- Treat the user instruction as dialogue policy, not as a sentence to repeat.",
            "- Do not output Q:/A: labels, operational rules, prompt summaries, or stage directions.",
            "- If the instruction asks named characters to discuss, produce the actual addressed utterance.",
            "- The final spoken_text must be something the selected character can say naturally right now.",
            "Recent history:",
            *history_lines,
            f"Control mode: {request.control_mode.value}",
        ]
    user_prompt = "\n".join(line for line in user_lines if line.strip())
    return [
        {"role": "system", "content": "\n".join(system_lines)},
        {"role": "user", "content": user_prompt},
    ]


def _execute_request(
    *,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout: int,
    fallback: MockProvider,
    request: GenerationRequest,
    model_name: str,
    provider_used: str,
    allow_mock_fallback: bool,
) -> ProviderResult:
    started = time.perf_counter()
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout)
        response.raise_for_status()
        body = response.json()
        raw_text = _extract_content(body)
        return ProviderResult(
            raw_text=raw_text,
            model_name=model_name,
            provider_used=provider_used,
            latency_ms=(time.perf_counter() - started) * 1000,
        )
    except Exception as exc:
        if not allow_mock_fallback:
            raise RuntimeError(f"{provider_used} provider call failed: {exc}") from exc
        result = fallback.generate(request)
        result.warnings.insert(0, f"{provider_used} provider call failed and fell back to mock: {exc}")
        return result


def _extract_content(body: dict[str, Any]) -> str:
    choices = body.get("choices") or []
    if not choices:
        raise RuntimeError("choices was empty")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return "\n".join(part for part in text_parts if part)
    raise RuntimeError("message.content was empty")
