from __future__ import annotations

import json
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterator

from .config import AppConfig
from .models import (
    Character,
    ConversationMode,
    GenerationRequest,
    LlmProviderKind,
    RunOptions,
    SessionRecord,
    SpeakerSelectionMode,
    TtsBackendKind,
    TurnMetrics,
    TurnRecord,
    UtteranceType,
    character_label,
    now_iso,
)
from .normalization import NormalizationError, ResponseNormalizer
from .providers import ProviderFactory
from .store import SessionStore
from .tts import TtsBackendFactory
from .user_dict import UserDictManager


class VoiceVoxLMSystem:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.load()
        self.store = SessionStore(self.config)
        self.normalizer = ResponseNormalizer()
        self.providers = ProviderFactory(self.config)
        self.user_dict_manager = UserDictManager(self.config.user_dict_path)
        self.tts_factory = TtsBackendFactory(self.config, self.user_dict_manager)

    def run_turn(
        self,
        *,
        input_text: str,
        options: RunOptions,
        session_id: str | None = None,
        reply_to_turn_id: str | None = None,
        utterance_type: UtteranceType = UtteranceType.ASSISTANT,
        role_hint: str | None = None,
        theme: str | None = None,
        previous_speaker: str | None = None,
        previous_text: str | None = None,
    ) -> tuple[SessionRecord, TurnRecord]:
        session = self._get_or_create_session(session_id, options)
        turn_number = len(session.turns) + 1
        turn_dir = self.store.turn_dir(session.session_id, turn_number)

        history = self._history_for_request(session, options)
        request = GenerationRequest(
            character=options.character,
            conversation_mode=options.conversation_mode,
            input_text=input_text,
            theme=theme,
            summary=session.summary,
            history=history,
            control_mode=options.control_mode,
            role_hint=role_hint,
            previous_speaker=previous_speaker,
            previous_text=previous_text,
        )

        provider = self.providers.get(options.llm_provider)
        overall_started = time.perf_counter()
        raw_result = None
        normalized = None
        retry_count = 0
        warnings: list[str] = []
        errors: list[str] = []

        for attempt in range(self.config.llm.max_retries + 1):
            raw_result = provider.generate(request)
            warnings.extend(raw_result.warnings)
            try:
                normalized, normalization_warnings = self.normalizer.normalize(
                    raw_result.raw_text, options.character
                )
                warnings.extend(normalization_warnings)
                break
            except NormalizationError as exc:
                retry_count = attempt + 1
                errors.append(str(exc))
                self.store.write_turn_artifact(turn_dir, "llm_raw.json", {"raw_text": raw_result.raw_text})
                self.store.write_turn_artifact(turn_dir, "errors.json", {"errors": errors})
                if attempt >= self.config.llm.max_retries:
                    raise RuntimeError(f"LLM response normalization failed: {exc}") from exc

        assert raw_result is not None and normalized is not None

        tts_backend = self.tts_factory.get(options.tts_backend)
        tts_started = time.perf_counter()
        tts_result = tts_backend.synthesize(normalized, options)
        tts_latency_ms = (time.perf_counter() - tts_started) * 1000
        warnings.extend(tts_result.warnings)

        metrics = TurnMetrics(
            llm_latency_ms=raw_result.latency_ms,
            tts_latency_ms=tts_latency_ms,
            total_latency_ms=(time.perf_counter() - overall_started) * 1000,
            json_validation_pass=True,
            retry_count=retry_count,
            style_id=tts_result.style_id,
            spoken_text_length=len(normalized.spoken_text),
            reading_override_count=len(normalized.reading_overrides),
            emphasis_count=len(normalized.emphasis),
            wav_duration_ms=tts_result.duration_ms,
            lip_sync_offset_ms=options.lip_sync_offset_ms,
            avatar_enabled=options.avatar_enabled,
            lip_sync_enabled=options.lip_sync_enabled,
            blink_enabled=options.blink_enabled,
            session_id=session.session_id,
            turn_id=f"{turn_number:04d}",
            speaker=options.character.value,
            conversation_mode=options.conversation_mode.value,
        )

        self._save_turn_artifacts(
            turn_dir=turn_dir,
            request=request,
            raw_result=raw_result,
            normalized=normalized.model_dump(mode="json"),
            tts_result=tts_result,
            metrics=metrics.model_dump(mode="json"),
            warnings=warnings,
            errors=errors,
            options=options,
        )

        turn = TurnRecord(
            turn_id=f"{turn_number:04d}",
            speaker=options.character.value,
            utterance_type=utterance_type,
            user_text=input_text,
            assistant_spoken_text=normalized.spoken_text,
            normalized_response=normalized.model_dump(mode="json"),
            llm_raw_response=raw_result.raw_text,
            output_wav_path=str(turn_dir / "output.wav"),
            output_lab_path=str(turn_dir / "output.lab"),
            viseme_timeline_path=str(turn_dir / "viseme_timeline_adjusted.json"),
            reply_to_turn_id=reply_to_turn_id,
            metrics=metrics.model_dump(mode="json"),
            timestamp=now_iso(),
            save_dir=str(turn_dir),
            warnings=warnings,
            errors=errors,
            role_hint=role_hint,
        )
        self.store.append_turn(session, turn)
        return session, turn

    def run_auto_dialogue(
        self,
        *,
        theme: str,
        options: RunOptions,
        session_id: str | None = None,
        input_text: str = "",
    ) -> tuple[SessionRecord, list[TurnRecord], str]:
        session: SessionRecord | None = None
        stop_reason = "max_turns"
        results: list[TurnRecord] = []
        for session, turn, current_stop_reason, _, _ in self.iter_auto_dialogue(
            theme=theme,
            options=options,
            session_id=session_id,
            input_text=input_text,
        ):
            results.append(turn)
            stop_reason = current_stop_reason
        assert session is not None
        return session, results, stop_reason

    def iter_auto_dialogue(
        self,
        *,
        theme: str,
        options: RunOptions,
        session_id: str | None = None,
        input_text: str = "",
    ) -> Iterator[tuple[SessionRecord, TurnRecord, str, int, int]]:
        auto_options = options.model_copy(update={"conversation_mode": ConversationMode.AUTO_DIALOGUE})
        session = self._get_or_create_session(session_id, auto_options, title=theme[:40] or "Auto Dialogue")
        characters = self.config.auto_dialogue.speaker_order
        stop_reason = "max_turns"
        results: list[TurnRecord] = []
        repeated_count = 0
        previous_text = ""

        for index in range(auto_options.max_turns):
            speaker = self._next_speaker(index, characters, auto_options.speaker_selection_mode)
            role_hint = self.config.auto_dialogue.roles.get(speaker)
            turn_options = auto_options.model_copy(
                update={
                    "character": speaker,
                    "style_id_override": self.config.style_id_for(speaker, auto_options.tts_backend),
                }
            )
            session, turn = self.run_turn(
                input_text=input_text,
                options=turn_options,
                session_id=session.session_id,
                reply_to_turn_id=results[-1].turn_id if results else None,
                utterance_type=UtteranceType.AUTO_CHARACTER,
                role_hint=role_hint,
                theme=theme,
                previous_speaker=getattr(results[-1], "speaker", None) if results else None,
                previous_text=results[-1].assistant_spoken_text if results else None,
            )
            results.append(turn)
            if previous_text and _similarity(previous_text, turn.assistant_spoken_text) >= 0.92:
                repeated_count += 1
            else:
                repeated_count = 0
            previous_text = turn.assistant_spoken_text
            if repeated_count >= self.config.auto_dialogue.repeated_similarity_stop_count:
                stop_reason = "repeated_similarity"
            elif index == auto_options.max_turns - 1:
                stop_reason = "max_turns"
            else:
                stop_reason = "in_progress"

            yield session, turn, stop_reason, index + 1, auto_options.max_turns

            if stop_reason != "in_progress":
                break

        final_stop_reason = stop_reason if stop_reason != "in_progress" else "max_turns"
        session.final_summary = self._auto_dialogue_summary(theme, results, final_stop_reason)
        if results:
            results[-1].stop_reason = final_stop_reason
        self.store.save_session(session)

        summary_path = Path(self.store.root / session.session_id / "summary.json")
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        payload["stop_reason"] = final_stop_reason
        payload["final_summary"] = session.final_summary
        summary_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def run_four_condition_compare(
        self, *, input_text: str, options: RunOptions, session_id: str | None = None
    ) -> list[tuple[SessionRecord, TurnRecord]]:
        combos = [
            ("A", LlmProviderKind.OPENAI, TtsBackendKind.ENGINE),
            ("B", LlmProviderKind.OPENAI, TtsBackendKind.CORE),
            ("C", LlmProviderKind.LOCAL, TtsBackendKind.ENGINE),
            ("D", LlmProviderKind.LOCAL, TtsBackendKind.CORE),
        ]
        base_session = self._get_or_create_session(session_id, options, title=f"Compare: {input_text[:30]}")
        results: list[tuple[SessionRecord, TurnRecord]] = []
        for label, provider_kind, backend_kind in combos:
            branch = self.store.duplicate_session(base_session.session_id)
            branch.title = f"{base_session.title} [{label}]"
            branch.llm_provider = provider_kind
            branch.tts_backend = backend_kind
            self.store.save_session(branch)
            turn_options = options.model_copy(
                update={"llm_provider": provider_kind, "tts_backend": backend_kind}
            )
            results.append(
                self.run_turn(
                    input_text=input_text,
                    options=turn_options,
                    session_id=branch.session_id,
                )
            )
        return results

    def _get_or_create_session(
        self, session_id: str | None, options: RunOptions, title: str | None = None
    ) -> SessionRecord:
        if session_id:
            return self.store.load_session(session_id)
        default_title = title or f"{character_label(options.character)} {options.conversation_mode.value}"
        character_set = (
            self.config.auto_dialogue.speaker_order
            if options.conversation_mode == ConversationMode.AUTO_DIALOGUE
            else [options.character]
        )
        return self.store.create_session(
            title=default_title,
            conversation_mode=options.conversation_mode,
            character_set=character_set,
            llm_provider=options.llm_provider,
            tts_backend=options.tts_backend,
        )

    def _history_for_request(self, session: SessionRecord, options: RunOptions) -> list[dict[str, str]]:
        if options.conversation_mode == ConversationMode.STATELESS:
            return []
        recent = self.config.conversation.recent_turns_for_context
        history: list[dict[str, str]] = []
        for turn in session.turns[-recent:]:
            if turn.user_text:
                history.append({"speaker": "user", "text": turn.user_text})
            if turn.assistant_spoken_text:
                history.append({"speaker": turn.speaker, "text": turn.assistant_spoken_text})
        return history

    def _save_turn_artifacts(
        self,
        *,
        turn_dir: Path,
        request: GenerationRequest,
        raw_result,
        normalized: dict,
        tts_result,
        metrics: dict,
        warnings: list[str],
        errors: list[str],
        options: RunOptions,
    ) -> None:
        self.store.write_turn_artifact(turn_dir, "request.json", request.model_dump(mode="json"))
        self.store.write_turn_artifact(
            turn_dir,
            "generation_info.json",
            {
                "character": request.character.value,
                "control_mode": request.control_mode.value,
                "llm_provider_used": raw_result.provider_used,
                "llm_model_name": raw_result.model_name,
                "tts_backend_requested": options.tts_backend.value,
                "tts_backend_used": tts_result.backend_used,
                "style_id": tts_result.style_id,
            },
        )
        self.store.write_turn_artifact(turn_dir, "llm_raw.json", {"raw_text": raw_result.raw_text})
        self.store.write_turn_artifact(turn_dir, "normalized_response.json", normalized)
        query_name = "engine_query.json" if options.tts_backend == TtsBackendKind.ENGINE else "core_query.json"
        self.store.write_turn_artifact(turn_dir, query_name, tts_result.query_payload)
        self.store.write_turn_artifact(turn_dir, "output.wav", tts_result.wav_bytes)
        self.store.write_turn_artifact(turn_dir, "output.lab", tts_result.lab_text)
        self.store.write_turn_artifact(turn_dir, "viseme_timeline.json", tts_result.viseme_timeline)
        self.store.write_turn_artifact(
            turn_dir, "viseme_timeline_adjusted.json", tts_result.viseme_timeline_adjusted
        )
        self.store.write_turn_artifact(
            turn_dir,
            "avatar_config.json",
            {
                "avatar_enabled": options.avatar_enabled,
                "lip_sync_enabled": options.lip_sync_enabled,
                "blink_enabled": options.blink_enabled,
                "lip_sync_offset_ms": options.lip_sync_offset_ms,
                "blink_timeline": tts_result.blink_timeline,
            },
        )
        self.store.write_turn_artifact(turn_dir, "metrics.json", metrics)
        self.store.write_turn_artifact(
            turn_dir,
            "summary.md",
            "\n".join(
                [
                    f"- spoken_text: {normalized['spoken_text']}",
                    f"- warnings: {len(warnings)}",
                    f"- errors: {len(errors)}",
                    f"- duration_ms: {metrics['wav_duration_ms']}",
                ]
            ),
        )
        if warnings:
            self.store.write_turn_artifact(turn_dir, "warnings.json", {"warnings": warnings})
        if errors:
            self.store.write_turn_artifact(turn_dir, "errors.json", {"errors": errors})

    def _next_speaker(
        self, turn_index: int, characters: list[Character], mode: SpeakerSelectionMode
    ) -> Character:
        if mode == SpeakerSelectionMode.RANDOM:
            import random

            return random.choice(characters)
        return characters[turn_index % len(characters)]

    def _auto_dialogue_summary(
        self, theme: str, turns: list[TurnRecord], stop_reason: str
    ) -> str:
        tail = " ".join(turn.assistant_spoken_text for turn in turns[-3:])
        return f"theme: {theme}\nstop_reason: {stop_reason}\nsummary: {tail}".strip()


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(a=left, b=right).ratio()
