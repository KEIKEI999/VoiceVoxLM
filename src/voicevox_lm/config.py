from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from .models import (
    Character,
    ConversationMode,
    LlmProviderKind,
    SpeakerSelectionMode,
    TtsBackendKind,
)


class LlmConfig(BaseModel):
    provider_default: LlmProviderKind = LlmProviderKind.OPENAI
    max_retries: int = 1
    timeout_sec: int = 60
    allow_mock_fallback: bool = True


class ConversationConfig(BaseModel):
    mode_default: ConversationMode = ConversationMode.CHAT
    recent_turns_for_context: int = 4
    summary_update_every_n_turns: int = 5


class AutoDialogueConfig(BaseModel):
    speaker_order: list[Character] = Field(
        default_factory=lambda: [
            Character.SHIKOKU_METAN,
            Character.ZUNDAMON,
            Character.KASUKABE_TSUMUGI,
        ]
    )
    speaker_selection_mode: SpeakerSelectionMode = SpeakerSelectionMode.FIXED_ORDER
    max_turns: int = 9
    repeated_similarity_stop_count: int = 2
    roles: dict[Character, str] = Field(
        default_factory=lambda: {
            Character.SHIKOKU_METAN: "explainer",
            Character.ZUNDAMON: "naive_questioner",
            Character.KASUKABE_TSUMUGI: "intuitive_summarizer",
        }
    )


class CharacterTtsConfig(BaseModel):
    engine_style_id: int
    core_style_id: int
    core_vvm_path: str = ""


class TtsConfig(BaseModel):
    backend_default: TtsBackendKind = TtsBackendKind.ENGINE
    allow_mock_fallback: bool = True
    sample_rate: int = 24000
    characters: dict[Character, CharacterTtsConfig] = Field(
        default_factory=lambda: {
            Character.SHIKOKU_METAN: CharacterTtsConfig(engine_style_id=2, core_style_id=2),
            Character.ZUNDAMON: CharacterTtsConfig(engine_style_id=3, core_style_id=3),
            Character.KASUKABE_TSUMUGI: CharacterTtsConfig(engine_style_id=8, core_style_id=8),
        }
    )


class AvatarConfig(BaseModel):
    enabled: bool = True
    lip_sync_enabled: bool = True
    blink_enabled: bool = True
    lip_sync_offset_ms: int = -40
    blink_interval_min_ms: int = 2500
    blink_interval_max_ms: int = 5000


class AvatarFeatureBox(BaseModel):
    left: int
    top: int
    width: int
    height: int


class CharacterAvatarLayout(BaseModel):
    left_eye: AvatarFeatureBox
    right_eye: AvatarFeatureBox
    mouth: AvatarFeatureBox


class AvatarLayoutConfig(BaseModel):
    canvas_size: int = 640
    characters: dict[Character, CharacterAvatarLayout] = Field(
        default_factory=lambda: {
            Character.SHIKOKU_METAN: CharacterAvatarLayout(
                left_eye=AvatarFeatureBox(left=220, top=235, width=60, height=30),
                right_eye=AvatarFeatureBox(left=360, top=235, width=60, height=30),
                mouth=AvatarFeatureBox(left=245, top=330, width=150, height=100),
            ),
            Character.ZUNDAMON: CharacterAvatarLayout(
                left_eye=AvatarFeatureBox(left=220, top=235, width=60, height=30),
                right_eye=AvatarFeatureBox(left=360, top=235, width=60, height=30),
                mouth=AvatarFeatureBox(left=245, top=330, width=150, height=100),
            ),
            Character.KASUKABE_TSUMUGI: CharacterAvatarLayout(
                left_eye=AvatarFeatureBox(left=220, top=235, width=60, height=30),
                right_eye=AvatarFeatureBox(left=360, top=235, width=60, height=30),
                mouth=AvatarFeatureBox(left=245, top=330, width=150, height=100),
            ),
        }
    )


class ExperimentConfig(BaseModel):
    compare_four_conditions: bool = True
    save_all_artifacts: bool = True


class AppConfig(BaseModel):
    llm: LlmConfig = Field(default_factory=LlmConfig)
    conversation: ConversationConfig = Field(default_factory=ConversationConfig)
    auto_dialogue: AutoDialogueConfig = Field(default_factory=AutoDialogueConfig)
    tts: TtsConfig = Field(default_factory=TtsConfig)
    avatar: AvatarConfig = Field(default_factory=AvatarConfig)
    avatar_layout: AvatarLayoutConfig = Field(default_factory=AvatarLayoutConfig)
    experiment: ExperimentConfig = Field(default_factory=ExperimentConfig)
    openai_api_key: str = ""
    openai_model: str = ""
    local_llm_base_url: str = ""
    local_llm_model: str = ""
    voicevox_engine_url: str = "http://127.0.0.1:50021"
    voicevox_core_vvm_path: str = ""
    voicevox_core_onnxruntime_dir: str = ""
    voicevox_openjtalk_dict_dir: str = ""
    app_output_dir: str = "./sessions"
    project_root: str = "."

    @classmethod
    def load(cls, project_root: Path | str | None = None) -> "AppConfig":
        root = Path(project_root or Path.cwd()).resolve()
        config_path = root / "config" / "app.yaml"
        payload: dict[str, Any] = {}
        if config_path.exists():
            payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

        env_map = _read_dotenv(root / ".env")
        merged = dict(payload)
        merged.update(
            {
                "openai_api_key": _env_or_dotenv(env_map, "OPENAI_API_KEY"),
                "openai_model": _env_or_dotenv(env_map, "OPENAI_MODEL"),
                "local_llm_base_url": _env_or_dotenv(env_map, "LOCAL_LLM_BASE_URL"),
                "local_llm_model": _env_or_dotenv(env_map, "LOCAL_LLM_MODEL"),
                "voicevox_engine_url": _env_or_dotenv(
                    env_map, "VOICEVOX_ENGINE_URL", "http://127.0.0.1:50021"
                ),
                "voicevox_core_vvm_path": _env_or_dotenv(env_map, "VOICEVOX_CORE_VVM_PATH"),
                "voicevox_core_onnxruntime_dir": _env_or_dotenv(
                    env_map, "VOICEVOX_CORE_ONNXRUNTIME_DIR"
                ),
                "voicevox_openjtalk_dict_dir": _env_or_dotenv(
                    env_map, "VOICEVOX_OPENJTALK_DICT_DIR"
                ),
                "app_output_dir": _env_or_dotenv(
                    env_map, "APP_OUTPUT_DIR", payload.get("app_output_dir", "./sessions")
                ),
                "project_root": str(root),
            }
        )
        _apply_character_vvm_env_overrides(merged, env_map)
        return cls.model_validate(merged)

    @property
    def output_dir(self) -> Path:
        return (Path(self.project_root) / self.app_output_dir).resolve()

    def style_id_for(self, character: Character, backend: TtsBackendKind) -> int:
        entry = self.tts.characters[character]
        return entry.engine_style_id if backend == TtsBackendKind.ENGINE else entry.core_style_id

    def core_vvm_path_for(self, character: Character) -> str:
        entry = self.tts.characters[character]
        return entry.core_vvm_path or self.voicevox_core_vvm_path

    @property
    def user_dict_path(self) -> Path:
        return Path(self.project_root).resolve() / "config" / "user_dict.json"

    @property
    def assets_dir(self) -> Path:
        return Path(self.project_root).resolve() / "assets"

    def avatar_layout_for(self, character: Character) -> CharacterAvatarLayout:
        return self.avatar_layout.characters[character]


def _read_dotenv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _env_or_dotenv(env_map: dict[str, str], key: str, default: str = "") -> str:
    env_value = os.getenv(key, "").strip()
    if env_value:
        return env_value
    return env_map.get(key, default)


def _apply_character_vvm_env_overrides(payload: dict[str, Any], env_map: dict[str, str]) -> None:
    tts_payload = payload.setdefault("tts", {})
    characters_payload = tts_payload.setdefault("characters", {})
    for character in Character:
        env_key = f"VOICEVOX_CORE_VVM_PATH_{character.value.upper()}"
        override = _env_or_dotenv(env_map, env_key)
        if not override:
            continue
        character_payload = characters_payload.setdefault(character.value, {})
        character_payload["core_vvm_path"] = override
