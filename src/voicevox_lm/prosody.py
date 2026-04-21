from __future__ import annotations

from typing import Any

from .models import (
    Character,
    ControlMode,
    DEFAULT_PROSODY_BY_CHARACTER,
    NormalizedResponse,
    Prosody,
)


def prosody_defaults_for(character: Character) -> Prosody:
    return Prosody.model_validate(DEFAULT_PROSODY_BY_CHARACTER[character])


def adapt_response_for_mode(
    response: NormalizedResponse, control_mode: ControlMode
) -> tuple[NormalizedResponse, list[str]]:
    warnings: list[str] = []
    adapted = response.model_copy(deep=True)
    if control_mode == ControlMode.M1:
        adapted.prosody = prosody_defaults_for(adapted.persona.character)
        adapted.reading_overrides = []
        adapted.emphasis = []
        warnings.append("control mode M1 ignored generated prosody, reading overrides, and emphasis")
    elif control_mode == ControlMode.M2:
        adapted.prosody, stabilized = _stabilize_prosody(
            adapted.prosody, adapted.persona.character, preserve_ratio=0.12
        )
        adapted.reading_overrides = []
        adapted.emphasis = []
        warnings.extend(stabilized)
        warnings.append("control mode M2 ignored reading overrides and emphasis")
    else:
        adapted.prosody, stabilized = _stabilize_prosody(
            adapted.prosody, adapted.persona.character, preserve_ratio=0.16
        )
        warnings.extend(stabilized)
    return adapted, warnings


def apply_reading_overrides(text: str, overrides: list[dict[str, Any]]) -> tuple[str, list[str]]:
    warnings: list[str] = []
    result = text
    sorted_items = sorted(
        [item for item in overrides if item.get("surface") and item.get("reading")],
        key=lambda item: len(str(item["surface"])),
        reverse=True,
    )
    for item in sorted_items:
        surface = str(item["surface"])
        reading = str(item["reading"])
        if surface == result:
            result = reading
            continue
        if surface in result:
            result = result.replace(surface, reading)
        else:
            warnings.append(f"reading override was not applied: {surface}")
    return result, warnings


def apply_prosody_to_query(query: dict[str, Any], prosody: Prosody) -> None:
    mapping = {
        "speedScale": prosody.speed_scale,
        "speed_scale": prosody.speed_scale,
        "pitchScale": prosody.pitch_scale,
        "pitch_scale": prosody.pitch_scale,
        "intonationScale": prosody.intonation_scale,
        "intonation_scale": prosody.intonation_scale,
        "volumeScale": prosody.volume_scale,
        "volume_scale": prosody.volume_scale,
        "prePhonemeLength": prosody.pre_phoneme_length,
        "pre_phoneme_length": prosody.pre_phoneme_length,
        "postPhonemeLength": prosody.post_phoneme_length,
        "post_phoneme_length": prosody.post_phoneme_length,
    }
    for key, value in mapping.items():
        if key in query:
            query[key] = value


def apply_emphasis_to_query(query: dict[str, Any], emphasis: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    if not emphasis:
        return warnings
    accent_phrases = query.get("accent_phrases") or query.get("accentPhrases") or []
    for item in emphasis:
        surface = str(item.get("surface", "")).strip()
        strength = float(item.get("strength", 0.0) or 0.0)
        applied = False
        for phrase in accent_phrases:
            moras = phrase.get("moras") or []
            phrase_text = "".join(str(mora.get("text") or "") for mora in moras)
            if surface and surface in phrase_text:
                for mora in moras:
                    current_pitch = float(mora.get("pitch", 5.0) or 5.0)
                    mora["pitch"] = round(current_pitch + strength * 10, 4)
                applied = True
                break
        if not applied and surface:
            warnings.append(f"emphasis target was not found: {surface}")
    return warnings


def _stabilize_prosody(
    prosody: Prosody,
    character: Character,
    *,
    preserve_ratio: float,
) -> tuple[Prosody, list[str]]:
    defaults = prosody_defaults_for(character)
    warnings: list[str] = []

    def blend(name: str, half_range: float) -> float:
        default_value = float(getattr(defaults, name))
        generated_value = float(getattr(prosody, name))
        blended = default_value + (generated_value - default_value) * preserve_ratio
        stabilized = max(default_value - half_range, min(default_value + half_range, blended))
        if abs(stabilized - generated_value) > 1e-6:
            warnings.append(f"prosody.{name} was stabilized for natural voice rendering")
        return round(stabilized, 4)

    return (
        Prosody(
            speed_scale=blend("speed_scale", 0.08),
            pitch_scale=blend("pitch_scale", 0.015),
            intonation_scale=blend("intonation_scale", 0.14),
            volume_scale=blend("volume_scale", 0.08),
            pre_phoneme_length=blend("pre_phoneme_length", 0.03),
            post_phoneme_length=blend("post_phoneme_length", 0.04),
            interrogative=prosody.interrogative,
        ),
        warnings,
    )
