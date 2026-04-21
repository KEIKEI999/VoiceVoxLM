from __future__ import annotations

import io
import math
import struct
import time
import wave
from pathlib import Path
from typing import Any

import requests

from .config import AppConfig
from .lipsync import build_lab_text, build_viseme_timeline, generate_blink_timeline
from .user_dict import UserDictManager
from .models import (
    Character,
    NormalizedResponse,
    RunOptions,
    TtsBackendKind,
    TtsResult,
    is_style_available,
)
from .prosody import (
    adapt_response_for_mode,
    apply_emphasis_to_query,
    apply_prosody_to_query,
    apply_reading_overrides,
)


class BaseTtsBackend:
    kind: TtsBackendKind

    def __init__(self, config: AppConfig, user_dict_manager: UserDictManager | None = None) -> None:
        self.config = config
        self.user_dict_manager = user_dict_manager

    def synthesize(self, response: NormalizedResponse, options: RunOptions) -> TtsResult:
        raise NotImplementedError

    def _postprocess(
        self, query: dict[str, Any], wav_bytes: bytes, options: RunOptions, style_id: int
    ) -> TtsResult:
        raw_visemes = build_viseme_timeline(query, 0)
        adjusted_visemes = build_viseme_timeline(query, options.lip_sync_offset_ms)
        duration_ms = _wav_duration_ms(wav_bytes)
        blink_timeline = generate_blink_timeline(
            duration_ms,
            self.config.avatar.blink_interval_min_ms,
            self.config.avatar.blink_interval_max_ms,
            speaking=True,
            seed=duration_ms,
        )
        return TtsResult(
            wav_bytes=wav_bytes,
            query_payload=query,
            lab_text=build_lab_text(query),
            viseme_timeline=raw_visemes,
            viseme_timeline_adjusted=adjusted_visemes,
            blink_timeline=blink_timeline,
            duration_ms=duration_ms,
            warnings=[],
            backend_used=self.kind.value,
            style_id=style_id,
        )


class VoiceVoxEngineBackend(BaseTtsBackend):
    kind = TtsBackendKind.ENGINE

    def synthesize(self, response: NormalizedResponse, options: RunOptions) -> TtsResult:
        if self.user_dict_manager:
            sync_warnings = self.user_dict_manager.ensure_engine_sync(self.config.voicevox_engine_url)
        else:
            sync_warnings = []
        adapted_response, warnings = adapt_response_for_mode(response, options.control_mode)
        warnings = sync_warnings + warnings
        style_id, style_warning = _resolve_style_id(
            self.config,
            adapted_response.persona.character,
            self.kind,
            options.style_id_override,
        )
        if style_warning:
            warnings.append(style_warning)
        text, reading_warnings = apply_reading_overrides(
            adapted_response.spoken_text,
            [item.model_dump(mode="json") for item in adapted_response.reading_overrides],
        )
        warnings.extend(reading_warnings)
        started = time.perf_counter()
        try:
            query = self._create_real_query(text, style_id)
            apply_prosody_to_query(query, adapted_response.prosody)
            warnings.extend(
                apply_emphasis_to_query(
                    query, [item.model_dump(mode="json") for item in adapted_response.emphasis]
                )
            )
            wav_bytes = self._synthesize_real_audio(query, style_id)
            result = self._postprocess(query, wav_bytes, options, style_id)
        except Exception as exc:
            if not self.config.tts.allow_mock_fallback:
                raise RuntimeError(f"VOICEVOX Engine synthesis failed: {exc}") from exc
            query = build_fallback_audio_query(text, adapted_response.prosody, engine_style=True)
            warnings.append(f"VOICEVOX Engine fallback was used: {exc}")
            warnings.extend(
                apply_emphasis_to_query(
                    query, [item.model_dump(mode="json") for item in adapted_response.emphasis]
                )
            )
            wav_bytes = build_fallback_wav(query, self.config.tts.sample_rate)
            result = self._postprocess(query, wav_bytes, options, style_id)
            result.backend_used = "engine_fallback"
        result.style_id = style_id
        result.warnings.extend(warnings)
        result.warnings.append(
            f"tts_processing_ms={round((time.perf_counter() - started) * 1000, 2)}"
        )
        return result

    def _create_real_query(self, text: str, style_id: int) -> dict[str, Any]:
        response = requests.post(
            f"{self.config.voicevox_engine_url.rstrip('/')}/audio_query",
            params={"text": text, "speaker": style_id},
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    def _synthesize_real_audio(self, query: dict[str, Any], style_id: int) -> bytes:
        response = requests.post(
            f"{self.config.voicevox_engine_url.rstrip('/')}/synthesis",
            params={"speaker": style_id},
            json=query,
            timeout=60,
        )
        response.raise_for_status()
        return response.content


class VoiceVoxCoreBackend(BaseTtsBackend):
    kind = TtsBackendKind.CORE

    def synthesize(self, response: NormalizedResponse, options: RunOptions) -> TtsResult:
        adapted_response, warnings = adapt_response_for_mode(response, options.control_mode)
        style_id, style_warning = _resolve_style_id(
            self.config,
            adapted_response.persona.character,
            self.kind,
            options.style_id_override,
        )
        if style_warning:
            warnings.append(style_warning)
        text, reading_warnings = apply_reading_overrides(
            adapted_response.spoken_text,
            [item.model_dump(mode="json") for item in adapted_response.reading_overrides],
        )
        warnings.extend(reading_warnings)
        started = time.perf_counter()
        try:
            query, wav_bytes, vvm_warning = self._synthesize_real_audio(text, style_id, adapted_response)
            if vvm_warning:
                warnings.append(vvm_warning)
            result = self._postprocess(query, wav_bytes, options, style_id)
        except Exception as exc:
            if not self.config.tts.allow_mock_fallback:
                raise RuntimeError(f"VOICEVOX Core synthesis failed: {exc}") from exc
            query = build_fallback_audio_query(text, adapted_response.prosody, engine_style=False)
            warnings.append(f"VOICEVOX Core fallback was used: {exc}")
            warnings.extend(
                apply_emphasis_to_query(
                    query, [item.model_dump(mode="json") for item in adapted_response.emphasis]
                )
            )
            wav_bytes = build_fallback_wav(query, self.config.tts.sample_rate)
            result = self._postprocess(query, wav_bytes, options, style_id)
            result.backend_used = "core_fallback"
        result.style_id = style_id
        result.warnings.extend(warnings)
        result.warnings.append(
            f"tts_processing_ms={round((time.perf_counter() - started) * 1000, 2)}"
        )
        return result

    def _synthesize_real_audio(
        self, text: str, style_id: int, response: NormalizedResponse
    ) -> tuple[dict[str, Any], bytes, str | None]:
        try:
            from voicevox_core import StyleId
            from voicevox_core.blocking import Onnxruntime, OpenJtalk, Synthesizer, VoiceModelFile
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("voicevox_core is not installed") from exc

        requested_vvm_path = self.config.core_vvm_path_for(response.persona.character)
        if not requested_vvm_path:
            raise RuntimeError("VOICEVOX_CORE_VVM_PATH is not configured")
        if not self.config.voicevox_openjtalk_dict_dir:
            raise RuntimeError("VOICEVOX_OPENJTALK_DICT_DIR is not configured")

        vvm_path, vvm_warning = _select_core_vvm_path(
            self.config.project_root, requested_vvm_path, style_id, VoiceModelFile
        )
        dict_dir = _resolve_config_path(self.config.project_root, self.config.voicevox_openjtalk_dict_dir)
        onnxruntime = _load_onnxruntime(
            self.config.project_root, self.config.voicevox_core_onnxruntime_dir, Onnxruntime
        )

        openjtalk = OpenJtalk(str(dict_dir))
        synthesizer = Synthesizer(onnxruntime, openjtalk, acceleration_mode="AUTO")
        if self.user_dict_manager:
            core_user_dict = self.user_dict_manager.build_core_user_dict()
            if core_user_dict is not None:
                try:
                    synthesizer.load_user_dict(core_user_dict)
                except Exception:
                    pass
        with VoiceModelFile.open(str(vvm_path)) as model:
            synthesizer.load_voice_model(model)
            style = StyleId(style_id)
            query_obj = synthesizer.create_audio_query(text, style)
            _apply_prosody_to_audio_query(query_obj, response.prosody)
            _apply_emphasis_to_audio_query(query_obj, response.emphasis)
            wav_bytes = synthesizer.synthesis(query_obj, style)
        query = _audio_query_to_dict(query_obj)
        return query, bytes(wav_bytes), vvm_warning


class TtsBackendFactory:
    def __init__(self, config: AppConfig, user_dict_manager: UserDictManager | None = None) -> None:
        self.config = config
        self.user_dict_manager = user_dict_manager

    def get(self, kind: TtsBackendKind) -> BaseTtsBackend:
        if kind == TtsBackendKind.ENGINE:
            return VoiceVoxEngineBackend(self.config, self.user_dict_manager)
        return VoiceVoxCoreBackend(self.config, self.user_dict_manager)


def build_fallback_audio_query(
    text: str, prosody: Any, *, engine_style: bool = True
) -> dict[str, Any]:
    speed = float(getattr(prosody, "speed_scale", 1.0))
    pre = float(getattr(prosody, "pre_phoneme_length", 0.08))
    post = float(getattr(prosody, "post_phoneme_length", 0.10))
    pitch_scale = float(getattr(prosody, "pitch_scale", 0.0))
    intonation_scale = float(getattr(prosody, "intonation_scale", 1.0))
    volume = float(getattr(prosody, "volume_scale", 1.0))
    accent_phrases: list[dict[str, Any]] = []
    current_moras: list[dict[str, Any]] = []
    phrase_breaks = {".", ",", "!", "?", ";", ":"}

    for char in text:
        if char.isspace():
            continue
        if char in phrase_breaks:
            if current_moras:
                accent_phrases.append(
                    {
                        "moras": current_moras,
                        "pause_mora": _pause_mora(engine_style, speed),
                        "is_interrogative": char == "?",
                    }
                )
                current_moras = []
            continue
        consonant, vowel = _char_to_mora(char)
        current_moras.append(
            _mora_payload(
                text=char,
                consonant=consonant,
                vowel=vowel,
                speed=speed,
                pitch_scale=pitch_scale,
                intonation_scale=intonation_scale,
                engine_style=engine_style,
            )
        )
    if current_moras:
        accent_phrases.append({"moras": current_moras, "pause_mora": None, "is_interrogative": False})

    return {
        "accent_phrases": accent_phrases,
        "prePhonemeLength" if engine_style else "pre_phoneme_length": pre,
        "postPhonemeLength" if engine_style else "post_phoneme_length": post,
        "speedScale" if engine_style else "speed_scale": speed,
        "pitchScale" if engine_style else "pitch_scale": pitch_scale,
        "intonationScale" if engine_style else "intonation_scale": intonation_scale,
        "volumeScale" if engine_style else "volume_scale": volume,
    }


def build_fallback_wav(query: dict[str, Any], sample_rate: int) -> bytes:
    from .lipsync import extract_phoneme_spans

    phonemes = extract_phoneme_spans(query)
    frames: list[int] = []
    phase = 0.0
    for span in phonemes:
        duration_sec = max((span.end_ms - span.start_ms) / 1000.0, 0.0)
        sample_count = max(1, int(sample_rate * duration_sec))
        frequency = 440.0
        if span.phoneme in {"i", "e"}:
            frequency = 520.0
        elif span.phoneme in {"u", "o"}:
            frequency = 360.0
        amplitude = 0.22 if span.phoneme not in {"sil", "pau", "cl", "N"} else 0.0
        for _ in range(sample_count):
            value = int(32767 * amplitude * math.sin(phase))
            frames.append(value)
            phase += 2 * math.pi * frequency / sample_rate

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"".join(struct.pack("<h", sample) for sample in frames))
    return buffer.getvalue()


def _char_to_mora(char: str) -> tuple[str | None, str]:
    lower = char.lower()
    if lower in {"a", "i", "u", "e", "o"}:
        return None, lower
    if lower.isalpha():
        return lower, "a"
    if lower.isdigit():
        return None, "o"
    return None, "a"


def _mora_payload(
    *,
    text: str,
    consonant: str | None,
    vowel: str,
    speed: float,
    pitch_scale: float,
    intonation_scale: float,
    engine_style: bool,
) -> dict[str, Any]:
    consonant_length = round(0.035 / speed, 4) if consonant else None
    vowel_length = round(0.090 / speed, 4)
    pitch = round(5.0 + pitch_scale * 10 + (intonation_scale - 1.0) * 2.0, 4)
    payload = {"text": text, "consonant": consonant, "vowel": vowel, "pitch": pitch}
    if engine_style:
        payload["consonantLength"] = consonant_length
        payload["vowelLength"] = vowel_length
    else:
        payload["consonant_length"] = consonant_length
        payload["vowel_length"] = vowel_length
    return payload


def _pause_mora(engine_style: bool, speed: float) -> dict[str, Any]:
    payload = {"text": ",", "consonant": None, "vowel": "pau", "pitch": 0.0}
    if engine_style:
        payload["consonantLength"] = None
        payload["vowelLength"] = round(0.080 / speed, 4)
    else:
        payload["consonant_length"] = None
        payload["vowel_length"] = round(0.080 / speed, 4)
    return payload


def _wav_duration_ms(wav_bytes: bytes) -> int:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
    return int(round((frames / max(rate, 1)) * 1000))


def _resolve_style_id(
    config: AppConfig,
    character: Character,
    backend: TtsBackendKind,
    requested_style_id: int | None,
) -> tuple[int, str | None]:
    default_style_id = config.style_id_for(character, backend)
    if requested_style_id is None:
        return default_style_id, None
    if is_style_available(character, int(requested_style_id)):
        return int(requested_style_id), None
    return (
        default_style_id,
        (
            f"style_id_override={requested_style_id} is not valid for {character.value}; "
            f"fell back to default style_id={default_style_id}"
        ),
    )


def _resolve_config_path(project_root: str, configured_path: str) -> Path:
    path = Path(configured_path)
    if path.is_absolute():
        return path
    return (Path(project_root) / path).resolve()


def _select_core_vvm_path(
    project_root: str, configured_path: str, style_id: int, voice_model_file_cls: Any
) -> tuple[Path, str | None]:
    candidates = _discover_core_vvm_candidates(project_root, configured_path)
    if not candidates:
        raise RuntimeError("No VOICEVOX Core VVM files were found")

    configured = _resolve_config_path(project_root, configured_path) if configured_path else None
    if configured and configured in candidates and _vvm_contains_style_id(
        configured, style_id, voice_model_file_cls
    ):
        return configured, None

    for candidate in candidates:
        if _vvm_contains_style_id(candidate, style_id, voice_model_file_cls):
            if candidate == configured:
                return candidate, None
            warning = (
                f"VOICEVOX Core selected VVM automatically for style_id={style_id}: {candidate.name}"
                if configured is None
                else (
                    f"VOICEVOX Core switched VVM automatically for style_id={style_id}: "
                    f"{configured.name} -> {candidate.name}"
                )
            )
            return candidate, warning

    searched = ", ".join(path.name for path in candidates)
    raise RuntimeError(
        f"No VVM containing style_id={style_id} was found. Searched: {searched}"
    )


def _discover_core_vvm_candidates(project_root: str, configured_path: str) -> list[Path]:
    candidates: list[Path] = []
    configured = _resolve_config_path(project_root, configured_path)
    if configured.is_file():
        candidates.append(configured)
        candidates.extend(sorted(configured.parent.glob("*.vvm")))
    elif configured.is_dir():
        candidates.extend(sorted(configured.glob("*.vvm")))

    default_dir = (Path(project_root) / "tools" / "voicevox_core" / "models" / "vvms").resolve()
    if default_dir.exists():
        candidates.extend(sorted(default_dir.glob("*.vvm")))

    unique_candidates: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen or not resolved.exists():
            continue
        seen.add(resolved)
        unique_candidates.append(resolved)
    return unique_candidates


def _vvm_contains_style_id(vvm_path: Path, style_id: int, voice_model_file_cls: Any) -> bool:
    with voice_model_file_cls.open(str(vvm_path)) as model:
        for meta in model.metas:
            for style in meta.styles:
                if int(style.id) == int(style_id):
                    return True
    return False


def _load_onnxruntime(project_root: str, configured_dir: str, onnxruntime_cls: Any) -> Any:
    if not configured_dir:
        return onnxruntime_cls.load_once()
    base = _resolve_config_path(project_root, configured_dir)
    dll_path = base / "voicevox_onnxruntime.dll" if base.is_dir() else base
    if not dll_path.exists():
        raise RuntimeError(f"VOICEVOX Core onnxruntime DLL was not found: {dll_path}")
    return onnxruntime_cls.load_once(filename=str(dll_path))


def _apply_prosody_to_audio_query(query_obj: Any, prosody: Any) -> None:
    query_obj.speed_scale = prosody.speed_scale
    query_obj.pitch_scale = prosody.pitch_scale
    query_obj.intonation_scale = prosody.intonation_scale
    query_obj.volume_scale = prosody.volume_scale
    query_obj.pre_phoneme_length = prosody.pre_phoneme_length
    query_obj.post_phoneme_length = prosody.post_phoneme_length


def _apply_emphasis_to_audio_query(query_obj: Any, emphasis: list[Any]) -> None:
    for item in emphasis:
        surface = str(_value_from_model_or_dict(item, "surface", "")).strip()
        if not surface:
            continue
        strength = float(_value_from_model_or_dict(item, "strength", 0.0) or 0.0)
        for phrase in query_obj.accent_phrases:
            phrase_text = "".join(str(mora.text or "") for mora in phrase.moras)
            if surface in phrase_text:
                for mora in phrase.moras:
                    mora.pitch = round(float(mora.pitch or 5.0) + strength * 10, 4)
                break


def _audio_query_to_dict(query_obj: Any) -> dict[str, Any]:
    return {
        "accent_phrases": [_accent_phrase_to_dict(phrase) for phrase in query_obj.accent_phrases],
        "speed_scale": float(query_obj.speed_scale),
        "pitch_scale": float(query_obj.pitch_scale),
        "intonation_scale": float(query_obj.intonation_scale),
        "volume_scale": float(query_obj.volume_scale),
        "pre_phoneme_length": float(query_obj.pre_phoneme_length),
        "post_phoneme_length": float(query_obj.post_phoneme_length),
        "output_sampling_rate": int(query_obj.output_sampling_rate),
        "output_stereo": bool(query_obj.output_stereo),
        "kana": query_obj.kana,
    }


def _accent_phrase_to_dict(phrase: Any) -> dict[str, Any]:
    return {
        "moras": [_mora_to_dict(mora) for mora in phrase.moras],
        "accent": int(phrase.accent),
        "pause_mora": _mora_to_dict(phrase.pause_mora) if phrase.pause_mora else None,
        "is_interrogative": bool(phrase.is_interrogative),
    }


def _mora_to_dict(mora: Any) -> dict[str, Any]:
    if isinstance(mora, dict):
        return {
            "text": mora.get("text"),
            "consonant": mora.get("consonant"),
            "consonant_length": float(mora["consonant_length"]) if mora.get("consonant_length") is not None else None,
            "vowel": mora.get("vowel"),
            "vowel_length": float(mora.get("vowel_length", 0.0) or 0.0),
            "pitch": float(mora.get("pitch", 0.0) or 0.0),
        }
    return {
        "text": mora.text,
        "consonant": mora.consonant,
        "consonant_length": float(mora.consonant_length) if mora.consonant_length is not None else None,
        "vowel": mora.vowel,
        "vowel_length": float(mora.vowel_length),
        "pitch": float(mora.pitch),
    }


def _value_from_model_or_dict(item: Any, key: str, default: Any) -> Any:
    if hasattr(item, key):
        return getattr(item, key)
    if isinstance(item, dict):
        return item.get(key, default)
    return default
