from __future__ import annotations

import json
import unicodedata
from typing import Any

from pydantic import ValidationError

from .models import (
    Character,
    DEFAULT_PROSODY_BY_CHARACTER,
    DEFAULT_STYLE_BY_CHARACTER,
    Emphasis,
    NormalizedResponse,
    Persona,
    PersonaStyle,
    Prosody,
    ReadingOverride,
)


FALLBACK_SPOKEN_TEXT = "うまく話せなかったから、言い直すね。"
DOUBLE_QUOTES = {'"', "“", "”", "„", "‟", "＂", "〝", "〟", "｢", "｣"}


class NormalizationError(RuntimeError):
    """Raised when an LLM response cannot be normalized."""


class ResponseNormalizer:
    def normalize(
        self, raw_text: str | dict[str, Any], requested_character: Character
    ) -> tuple[NormalizedResponse, list[str]]:
        warnings: list[str] = []
        payload = self._load_payload(raw_text)
        repaired = self._repair_payload(payload, requested_character, warnings)
        try:
            response = NormalizedResponse.model_validate(repaired)
        except ValidationError as exc:
            raise NormalizationError(str(exc)) from exc
        return response, warnings

    def _load_payload(self, raw_text: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw_text, dict):
            return raw_text
        raw = raw_text.strip()
        if not raw:
            raise NormalizationError("empty LLM response")

        if raw.startswith("```"):
            raw = raw.strip("`")
            raw = raw.replace("json\n", "", 1).strip()

        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        decoder = json.JSONDecoder()
        for index, character in enumerate(raw):
            if character != "{":
                continue
            try:
                parsed, _ = decoder.raw_decode(raw[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
        raise NormalizationError("JSON payload was not found in raw response")

    def _repair_payload(
        self, payload: dict[str, Any], requested_character: Character, warnings: list[str]
    ) -> dict[str, Any]:
        text = (
            payload.get("spoken_text")
            or payload.get("assistant_spoken_text")
            or payload.get("text")
            or payload.get("response")
            or ""
        )
        kana = payload.get("spoken_kana") or payload.get("tts_kana") or payload.get("kana") or ""
        if not text:
            warnings.append("spoken_text was missing and replaced with a fallback sentence")
            text = FALLBACK_SPOKEN_TEXT
        text, text_warnings = _sanitize_spoken_text(str(text))
        warnings.extend(text_warnings)
        kana, kana_warnings = _sanitize_spoken_kana(str(kana))
        warnings.extend(kana_warnings)

        persona_payload = payload.get("persona") or {}
        character_value = persona_payload.get("character", requested_character.value)
        try:
            character = Character(character_value)
        except ValueError:
            warnings.append("persona.character was invalid and replaced with the requested character")
            character = requested_character
        if character != requested_character:
            warnings.append("persona.character differed from the requested character and was replaced")
            character = requested_character

        style_value = persona_payload.get("style", DEFAULT_STYLE_BY_CHARACTER[character].value)
        try:
            style = PersonaStyle(style_value)
        except ValueError:
            warnings.append("persona.style was invalid and replaced with a default style")
            style = DEFAULT_STYLE_BY_CHARACTER[character]

        prosody_payload = dict(DEFAULT_PROSODY_BY_CHARACTER[character])
        for key, value in (payload.get("prosody") or {}).items():
            prosody_payload[key] = value

        repaired_payload = {
            "spoken_text": text,
            "spoken_kana": kana,
            "persona": Persona(character=character, style=style).model_dump(mode="json"),
            "prosody": self._coerce_prosody(prosody_payload, character, warnings).model_dump(
                mode="json"
            ),
            "delivery_notes": payload.get("delivery_notes") or [],
            "reading_overrides": self._coerce_reading_overrides(
                payload.get("reading_overrides") or [], warnings
            ),
            "emphasis": self._coerce_emphasis(payload.get("emphasis") or [], warnings),
        }
        return repaired_payload

    def _coerce_prosody(
        self, payload: dict[str, Any], character: Character, warnings: list[str]
    ) -> Prosody:
        defaults = DEFAULT_PROSODY_BY_CHARACTER[character]

        def clamp(name: str, minimum: float, maximum: float) -> float:
            raw = payload.get(name, defaults[name])
            try:
                value = float(raw)
            except (TypeError, ValueError):
                warnings.append(f"prosody.{name} was invalid and replaced with a default")
                value = float(defaults[name])
            if value < minimum or value > maximum:
                warnings.append(f"prosody.{name} was clamped into the allowed range")
            return max(minimum, min(maximum, value))

        interrogative = payload.get("interrogative", defaults["interrogative"])
        if not isinstance(interrogative, bool):
            interrogative = str(interrogative).strip().lower() in {"1", "true", "yes"}
            warnings.append("prosody.interrogative was coerced to boolean")

        return Prosody(
            speed_scale=clamp("speed_scale", 0.70, 1.40),
            pitch_scale=clamp("pitch_scale", -0.15, 0.25),
            intonation_scale=clamp("intonation_scale", 0.50, 1.80),
            volume_scale=clamp("volume_scale", 0.50, 1.50),
            pre_phoneme_length=clamp("pre_phoneme_length", 0.00, 0.30),
            post_phoneme_length=clamp("post_phoneme_length", 0.00, 0.40),
            interrogative=interrogative,
        )

    def _coerce_reading_overrides(
        self, payload: list[dict[str, Any]], warnings: list[str]
    ) -> list[dict[str, Any]]:
        repaired: list[dict[str, Any]] = []
        for item in payload[:8]:
            try:
                repaired.append(ReadingOverride.model_validate(item).model_dump(mode="json"))
            except ValidationError:
                warnings.append("one reading_overrides item was discarded")
        return repaired

    def _coerce_emphasis(
        self, payload: list[dict[str, Any]], warnings: list[str]
    ) -> list[dict[str, Any]]:
        repaired: list[dict[str, Any]] = []
        for item in payload[:8]:
            try:
                repaired.append(Emphasis.model_validate(item).model_dump(mode="json"))
            except ValidationError:
                warnings.append("one emphasis item was discarded")
        return repaired


def _sanitize_spoken_text(value: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    text = value

    collapsed = "".join(text.split())
    if collapsed != text:
        warnings.append("spoken_text whitespace was removed for smoother TTS")
    text = collapsed

    stripped = "".join(
        char
        for char in text
        if unicodedata.category(char) not in {"Ps", "Pe", "Pi", "Pf"} and char not in DOUBLE_QUOTES
    )
    if stripped != text:
        warnings.append("spoken_text brackets or quotes were removed for smoother TTS")
    text = stripped

    if len(text) > 120:
        text = _shorten_spoken_text(text, 120)
        warnings.append("spoken_text was truncated to 120 characters")

    if not text.strip():
        text = FALLBACK_SPOKEN_TEXT
        warnings.append("spoken_text became blank after sanitization and was replaced")

    return text, warnings


def _sanitize_spoken_kana(value: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    text = "".join(value.split()).strip()
    stripped = "".join(
        char
        for char in text
        if unicodedata.category(char) not in {"Ps", "Pe", "Pi", "Pf"} and char not in DOUBLE_QUOTES
    )
    if stripped != text:
        warnings.append("spoken_kana brackets or quotes were removed for smoother TTS")
    return stripped[:200], warnings


def _shorten_spoken_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text

    sentence_marks = "。！？!?"
    boundary = max(text.rfind(mark, 0, limit) for mark in sentence_marks)
    if boundary >= max(10, limit // 2):
        return text[: boundary + 1]

    soft_marks = "、,;；:"
    boundary = max(text.rfind(mark, 0, limit) for mark in soft_marks)
    if boundary >= max(10, limit // 2):
        shortened = text[:boundary].rstrip(soft_marks)
        return (shortened + "。")[:limit]

    shortened = text[: max(limit - 1, 1)].rstrip(soft_marks)
    if shortened and shortened[-1] not in sentence_marks:
        shortened += "。"
    return shortened[:limit]


def build_json_schema() -> dict[str, Any]:
    return NormalizedResponse.model_json_schema()
