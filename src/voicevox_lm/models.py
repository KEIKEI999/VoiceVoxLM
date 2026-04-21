from __future__ import annotations

from enum import Enum
from typing import Any
import unicodedata

from pydantic import BaseModel, Field, field_validator, model_validator


class Character(str, Enum):
    SHIKOKU_METAN = "shikoku_metan"
    ZUNDAMON = "zundamon"
    KASUKABE_TSUMUGI = "kasukabe_tsumugi"


class PersonaStyle(str, Enum):
    FRIENDLY_BRIGHT = "friendly_bright"
    GENTLE_EXPLAINER = "gentle_explainer"
    SLIGHTLY_EXCITED = "slightly_excited"
    APOLOGETIC_SOFT = "apologetic_soft"
    LOGICAL_CALM = "logical_calm"
    INTUITIVE_LIGHT = "intuitive_light"


class ConversationMode(str, Enum):
    STATELESS = "stateless"
    CHAT = "chat"
    AUTO_DIALOGUE = "auto_dialogue"


class LlmProviderKind(str, Enum):
    OPENAI = "openai"
    LOCAL = "local"


class TtsBackendKind(str, Enum):
    ENGINE = "engine"
    CORE = "core"


class ControlMode(str, Enum):
    M1 = "M1"
    M2 = "M2"
    M3 = "M3"


class SpeakerSelectionMode(str, Enum):
    FIXED_ORDER = "fixed_order"
    RANDOM = "random"
    ROLE_FIXED = "role_fixed"


class UtteranceType(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    AUTO_CHARACTER = "auto_character"
    SYSTEM = "system"


CHARACTER_LABELS = {
    Character.SHIKOKU_METAN: "四国めたん",
    Character.ZUNDAMON: "ずんだもん",
    Character.KASUKABE_TSUMUGI: "春日部つむぎ",
}

DEFAULT_STYLE_BY_CHARACTER = {
    Character.SHIKOKU_METAN: PersonaStyle.LOGICAL_CALM,
    Character.ZUNDAMON: PersonaStyle.FRIENDLY_BRIGHT,
    Character.KASUKABE_TSUMUGI: PersonaStyle.INTUITIVE_LIGHT,
}

DEFAULT_PROSODY_BY_CHARACTER = {
    Character.SHIKOKU_METAN: {
        "speed_scale": 1.10,
        "pitch_scale": 0.04,
        "intonation_scale": 1.00,
        "volume_scale": 1.00,
        "pre_phoneme_length": 0.10,
        "post_phoneme_length": 0.12,
        "interrogative": False,
    },
    Character.ZUNDAMON: {
        "speed_scale": 1.15,
        "pitch_scale": 0.05,
        "intonation_scale": 1.12,
        "volume_scale": 1.00,
        "pre_phoneme_length": 0.08,
        "post_phoneme_length": 0.10,
        "interrogative": False,
    },
    Character.KASUKABE_TSUMUGI: {
        "speed_scale": 1.10,
        "pitch_scale": 0.03,
        "intonation_scale": 1.04,
        "volume_scale": 1.00,
        "pre_phoneme_length": 0.08,
        "post_phoneme_length": 0.10,
        "interrogative": False,
    },
}

STYLE_OPTIONS_BY_CHARACTER = {
    Character.SHIKOKU_METAN: [
        (2, "ノーマル"),
        (0, "あまあま"),
        (6, "ツンツン"),
        (4, "セクシー"),
    ],
    Character.ZUNDAMON: [
        (3, "ノーマル"),
        (1, "あまあま"),
        (7, "ツンツン"),
        (5, "セクシー"),
        (75, "ヘロヘロ"),
        (76, "なみだめ"),
    ],
    Character.KASUKABE_TSUMUGI: [
        (8, "ノーマル"),
    ],
}


class Persona(BaseModel):
    character: Character
    style: PersonaStyle


class Prosody(BaseModel):
    speed_scale: float = Field(ge=0.70, le=1.40)
    pitch_scale: float = Field(ge=-0.15, le=0.25)
    intonation_scale: float = Field(ge=0.50, le=1.80)
    volume_scale: float = Field(ge=0.50, le=1.50)
    pre_phoneme_length: float = Field(ge=0.00, le=0.30)
    post_phoneme_length: float = Field(ge=0.00, le=0.40)
    interrogative: bool


class ReadingOverride(BaseModel):
    surface: str = Field(min_length=1, max_length=40)
    reading: str = Field(min_length=1, max_length=80)


class Emphasis(BaseModel):
    surface: str = Field(min_length=1, max_length=40)
    strength: float = Field(ge=0.00, le=0.30)


class NormalizedResponse(BaseModel):
    spoken_text: str = Field(min_length=1, max_length=120)
    spoken_kana: str = Field(default="", max_length=200)
    persona: Persona
    prosody: Prosody
    delivery_notes: list[str] = Field(default_factory=list)
    reading_overrides: list[ReadingOverride] = Field(default_factory=list)
    emphasis: list[Emphasis] = Field(default_factory=list)

    @field_validator("spoken_text")
    @classmethod
    def clean_spoken_text(cls, value: str) -> str:
        normalized = "".join(value.split()).strip()
        normalized = "".join(
            char
            for char in normalized
            if unicodedata.category(char) not in {"Ps", "Pe", "Pi", "Pf"} and char not in _DOUBLE_QUOTES
        )
        if not normalized:
            raise ValueError("spoken_text must not be blank")
        return normalized[:120]

    @field_validator("spoken_kana")
    @classmethod
    def clean_spoken_kana(cls, value: str) -> str:
        normalized = "".join(value.split()).strip()
        normalized = "".join(
            char
            for char in normalized
            if unicodedata.category(char) not in {"Ps", "Pe", "Pi", "Pf"} and char not in _DOUBLE_QUOTES
        )
        return normalized[:200]

    @field_validator("delivery_notes")
    @classmethod
    def clean_notes(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        return cleaned[:5]

    @field_validator("reading_overrides")
    @classmethod
    def trim_reading_overrides(cls, value: list[ReadingOverride]) -> list[ReadingOverride]:
        return value[:8]

    @field_validator("emphasis")
    @classmethod
    def trim_emphasis(cls, value: list[Emphasis]) -> list[Emphasis]:
        return value[:8]


class RunOptions(BaseModel):
    character: Character = Character.SHIKOKU_METAN
    conversation_mode: ConversationMode = ConversationMode.CHAT
    llm_provider: LlmProviderKind = LlmProviderKind.OPENAI
    tts_backend: TtsBackendKind = TtsBackendKind.ENGINE
    control_mode: ControlMode = ControlMode.M3
    style_id_override: int | None = None
    avatar_enabled: bool = True
    lip_sync_enabled: bool = True
    blink_enabled: bool = True
    lip_sync_offset_ms: int = Field(default=-40, ge=-300, le=300)
    speaker_selection_mode: SpeakerSelectionMode = SpeakerSelectionMode.FIXED_ORDER
    max_turns: int = Field(default=9, ge=1, le=20)


class GenerationRequest(BaseModel):
    character: Character
    conversation_mode: ConversationMode
    input_text: str
    theme: str | None = None
    summary: str = ""
    history: list[dict[str, str]] = Field(default_factory=list)
    control_mode: ControlMode = ControlMode.M3
    role_hint: str | None = None
    previous_speaker: str | None = None
    previous_text: str | None = None


_DOUBLE_QUOTES = {'"', "“", "”", "„", "‟", "＂", "〝", "〟", "｢", "｣"}


class ProviderResult(BaseModel):
    raw_text: str
    model_name: str
    provider_used: str
    latency_ms: float
    warnings: list[str] = Field(default_factory=list)


class TtsResult(BaseModel):
    wav_bytes: bytes
    query_payload: dict[str, Any]
    lab_text: str
    viseme_timeline: list[dict[str, Any]]
    viseme_timeline_adjusted: list[dict[str, Any]]
    blink_timeline: list[dict[str, Any]]
    duration_ms: int
    warnings: list[str] = Field(default_factory=list)
    backend_used: str
    style_id: int


class TurnMetrics(BaseModel):
    llm_latency_ms: float
    tts_latency_ms: float
    total_latency_ms: float
    json_validation_pass: bool
    retry_count: int
    style_id: int
    spoken_text_length: int
    reading_override_count: int
    emphasis_count: int
    wav_duration_ms: int
    lip_sync_offset_ms: int
    avatar_enabled: bool
    lip_sync_enabled: bool
    blink_enabled: bool
    session_id: str
    turn_id: str
    speaker: str
    conversation_mode: str
    render_latency_ms: float = 0.0


class TurnRecord(BaseModel):
    turn_id: str
    speaker: str
    utterance_type: UtteranceType
    user_text: str = ""
    assistant_spoken_text: str = ""
    normalized_response: dict[str, Any] = Field(default_factory=dict)
    llm_raw_response: str = ""
    output_wav_path: str = ""
    output_lab_path: str = ""
    viseme_timeline_path: str = ""
    reply_to_turn_id: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    save_dir: str = ""
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    stop_reason: str | None = None
    role_hint: str | None = None


class SessionRecord(BaseModel):
    session_id: str
    title: str
    conversation_mode: ConversationMode
    character_set: list[Character] = Field(default_factory=list)
    llm_provider: LlmProviderKind
    tts_backend: TtsBackendKind
    created_at: str
    updated_at: str
    summary: str = ""
    turns: list[TurnRecord] = Field(default_factory=list)
    final_summary: str = ""

    @model_validator(mode="after")
    def ensure_character_set(self) -> "SessionRecord":
        if not self.character_set:
            self.character_set = [Character.SHIKOKU_METAN]
        return self


def now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def character_label(character: Character) -> str:
    return CHARACTER_LABELS[character]


def style_catalog_for(character: Character) -> list[tuple[int, str]]:
    return list(STYLE_OPTIONS_BY_CHARACTER.get(character, []))


def is_style_available(character: Character, style_id: int) -> bool:
    return any(candidate_id == int(style_id) for candidate_id, _ in style_catalog_for(character))


def style_label(character: Character, style_id: int) -> str:
    for candidate_id, name in style_catalog_for(character):
        if candidate_id == int(style_id):
            return f"{name} ({candidate_id})"
    return f"Style {style_id}"
