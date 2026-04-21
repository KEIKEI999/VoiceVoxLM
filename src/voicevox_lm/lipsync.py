from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any


VOWEL_TO_MOUTH = {
    "a": "A",
    "i": "I",
    "u": "U",
    "e": "E",
    "o": "O",
    "N": "CLOSE",
    "sil": "CLOSE",
    "pau": "CLOSE",
    "cl": "CLOSE",
}


@dataclass
class PhonemeSpan:
    start_ms: float
    end_ms: float
    phoneme: str


def build_lab_text(query: dict[str, Any]) -> str:
    lines = []
    for span in extract_phoneme_spans(query):
        start = int(round(span.start_ms * 10000))
        end = int(round(span.end_ms * 10000))
        lines.append(f"{start} {end} {span.phoneme}")
    return "\n".join(lines) + ("\n" if lines else "")


def extract_phoneme_spans(query: dict[str, Any]) -> list[PhonemeSpan]:
    spans: list[PhonemeSpan] = []
    current_ms = 0.0

    pre = float(_get(query, "pre_phoneme_length", "prePhonemeLength", default=0.0))
    if pre > 0:
        spans.append(PhonemeSpan(current_ms, current_ms + pre * 1000, "sil"))
        current_ms += pre * 1000

    for phrase in query.get("accent_phrases") or query.get("accentPhrases") or []:
        for mora in phrase.get("moras") or []:
            consonant = mora.get("consonant")
            consonant_length = float(
                _get(mora, "consonant_length", "consonantLength", default=0.0) or 0.0
            )
            if consonant and consonant_length > 0:
                spans.append(PhonemeSpan(current_ms, current_ms + consonant_length * 1000, consonant))
                current_ms += consonant_length * 1000

            vowel = str(mora.get("vowel") or "a")
            vowel_length = float(_get(mora, "vowel_length", "vowelLength", default=0.1) or 0.1)
            spans.append(PhonemeSpan(current_ms, current_ms + vowel_length * 1000, vowel))
            current_ms += vowel_length * 1000

        pause_mora = phrase.get("pause_mora") or phrase.get("pauseMora")
        if pause_mora:
            pause_length = float(
                _get(pause_mora, "vowel_length", "vowelLength", default=0.08) or 0.08
            )
            spans.append(PhonemeSpan(current_ms, current_ms + pause_length * 1000, "pau"))
            current_ms += pause_length * 1000

    post = float(_get(query, "post_phoneme_length", "postPhonemeLength", default=0.0))
    if post > 0:
        spans.append(PhonemeSpan(current_ms, current_ms + post * 1000, "sil"))
        current_ms += post * 1000

    return spans


def build_viseme_timeline(query: dict[str, Any], lip_sync_offset_ms: int = 0) -> list[dict[str, Any]]:
    spans = extract_phoneme_spans(query)
    visemes: list[dict[str, Any]] = []
    index = 0
    while index < len(spans):
        span = spans[index]
        phoneme = span.phoneme
        if phoneme in VOWEL_TO_MOUTH:
            visemes.append(
                {"start_ms": round(span.start_ms, 3), "end_ms": round(span.end_ms, 3), "mouth": VOWEL_TO_MOUTH[phoneme]}
            )
            index += 1
            continue

        next_index = index + 1
        while next_index < len(spans) and spans[next_index].phoneme not in VOWEL_TO_MOUTH:
            next_index += 1
        if next_index < len(spans):
            next_span = spans[next_index]
            mouth = VOWEL_TO_MOUTH[next_span.phoneme]
            visemes.append(
                {
                    "start_ms": round(span.start_ms, 3),
                    "end_ms": round(next_span.end_ms, 3),
                    "mouth": mouth,
                }
            )
            index = next_index + 1
        else:
            visemes.append(
                {
                    "start_ms": round(span.start_ms, 3),
                    "end_ms": round(span.end_ms, 3),
                    "mouth": "CLOSE",
                }
            )
            index += 1

    merged = _merge_visemes(visemes)
    if lip_sync_offset_ms == 0:
        return merged
    adjusted: list[dict[str, Any]] = []
    for item in merged:
        adjusted.append(
            {
                "start_ms": round(item["start_ms"] + lip_sync_offset_ms, 3),
                "end_ms": round(item["end_ms"] + lip_sync_offset_ms, 3),
                "mouth": item["mouth"],
            }
        )
    return adjusted


def generate_blink_timeline(
    duration_ms: int,
    min_interval_ms: int,
    max_interval_ms: int,
    *,
    speaking: bool = False,
    seed: int | None = None,
) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    factor = 1.15 if speaking else 1.0
    current_ms = rng.randint(min_interval_ms, max_interval_ms)
    timeline: list[dict[str, Any]] = []
    while current_ms < duration_ms:
        frame_len = 60
        sequence = ["OPEN", "HALF", "CLOSE", "HALF", "OPEN"]
        for eye in sequence:
            timeline.append(
                {"start_ms": current_ms, "end_ms": min(current_ms + frame_len, duration_ms), "eye": eye}
            )
            current_ms += frame_len
        if rng.random() < 0.15 and current_ms + 5 * frame_len < duration_ms:
            continue
        current_ms += int(rng.randint(min_interval_ms, max_interval_ms) * factor)
    return timeline


def _get(payload: dict[str, Any], *keys: str, default: Any) -> Any:
    for key in keys:
        if key in payload:
            return payload[key]
    return default


def _merge_visemes(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return []
    merged = [items[0].copy()]
    for item in items[1:]:
        last = merged[-1]
        if item["mouth"] == last["mouth"] and item["start_ms"] <= last["end_ms"]:
            last["end_ms"] = max(last["end_ms"], item["end_ms"])
        else:
            merged.append(item.copy())
    return merged

