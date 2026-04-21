from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from voicevox_lm.avatar import build_avatar_preview_data_url, ensure_avatar_assets
from voicevox_lm.config import AppConfig
from voicevox_lm.models import (
    Character,
    ControlMode,
    ConversationMode,
    GenerationRequest,
    LlmProviderKind,
    NormalizedResponse,
    Persona,
    PersonaStyle,
    Prosody,
    RunOptions,
    SessionRecord,
    SpeakerSelectionMode,
    TtsBackendKind,
    TurnRecord,
)
from voicevox_lm.normalization import ResponseNormalizer
from voicevox_lm.orchestrator import VoiceVoxLMSystem
from voicevox_lm.prosody import adapt_response_for_mode
from voicevox_lm.providers import _build_messages
from voicevox_lm.tts import (
    _resolve_style_id,
    _select_core_vvm_path,
    build_fallback_audio_query,
    build_fallback_wav,
)
from voicevox_lm.ui import (
    _auto_dialogue_session_id,
    _build_audio_bootstrap_html,
    _build_hidden_autoplay_audio_html,
    _build_history_timeline_html,
    _build_session_stage_html,
    _display_characters,
    _turn_playback_wait_seconds,
    _wav_duration_seconds,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def load_cases() -> list[dict]:
    return json.loads((REPO_ROOT / "tests" / "fixtures" / "test_cases.json").read_text(encoding="utf-8"))


def make_config(tmp_path: Path) -> AppConfig:
    config = AppConfig.load(REPO_ROOT)
    config.project_root = str(tmp_path)
    config.app_output_dir = "sessions"
    config.openai_api_key = ""
    config.openai_model = ""
    config.local_llm_base_url = ""
    config.local_llm_model = ""
    config.tts.allow_mock_fallback = True
    config.llm.allow_mock_fallback = True
    return config


def test_fixture_has_20_cases() -> None:
    cases = load_cases()
    assert len(cases) == 20


def test_normalizer_repairs_partial_payload() -> None:
    normalizer = ResponseNormalizer()
    response, warnings = normalizer.normalize(
        {
            "text": "OpenAI API を軽く試すのが早いよ。",
            "prosody": {"speed_scale": 9.9, "interrogative": "true"},
            "reading_overrides": [{"surface": "OpenAI", "reading": "オープンエーアイ"}],
        },
        Character.KASUKABE_TSUMUGI,
    )
    assert response.persona.character == Character.KASUKABE_TSUMUGI
    assert response.prosody.speed_scale == 1.40
    assert response.prosody.interrogative is True
    assert response.reading_overrides[0].surface == "OpenAI"
    assert warnings


def test_normalizer_replaces_mismatched_persona_character() -> None:
    response, warnings = ResponseNormalizer().normalize(
        {
            "spoken_text": "test line",
            "persona": {"character": Character.SHIKOKU_METAN.value, "style": "logical_calm"},
        },
        Character.ZUNDAMON,
    )

    assert response.persona.character == Character.ZUNDAMON
    assert any("differed from the requested character" in warning for warning in warnings)


def test_normalizer_truncates_and_sanitizes_spoken_text() -> None:
    response, warnings = ResponseNormalizer().normalize(
        {
            "spoken_text": "OpenAI と local LLM （比較 用） 〔補足〕 " * 12,
            "persona": {"character": Character.SHIKOKU_METAN.value, "style": "logical_calm"},
        },
        Character.SHIKOKU_METAN,
    )

    assert len(response.spoken_text) <= 120
    assert " " not in response.spoken_text
    assert "(" not in response.spoken_text
    assert ")" not in response.spoken_text
    assert "（" not in response.spoken_text
    assert "）" not in response.spoken_text
    assert "〔" not in response.spoken_text
    assert "〕" not in response.spoken_text
    assert response.spoken_text[-1] in "。！？!?"
    assert any("truncated" in warning for warning in warnings)


def test_openai_api_key_prefers_environment_variable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "env-api-key")
    temp_root = tmp_path / "repo"
    temp_root.mkdir()
    (temp_root / ".env").write_text("OPENAI_API_KEY=dotenv-api-key\n", encoding="utf-8")

    config = AppConfig.load(temp_root)

    assert config.openai_api_key == "env-api-key"


def test_prompt_includes_katakana_pronunciation_constraint() -> None:
    request = GenerationRequest(
        character=Character.SHIKOKU_METAN,
        conversation_mode=ConversationMode.CHAT,
        input_text="OpenAI API と OVMS の接続",
        control_mode=ControlMode.M3,
    )

    messages = _build_messages(request)
    system_prompt = messages[0]["content"]

    assert "Katakana" in system_prompt
    assert "reading_overrides" in system_prompt


def test_prompt_includes_character_speech_constraints() -> None:
    zundamon_prompt = _build_messages(
        GenerationRequest(
            character=Character.ZUNDAMON,
            conversation_mode=ConversationMode.CHAT,
            input_text="テスト",
            control_mode=ControlMode.M3,
        )
    )[0]["content"]
    tsumugi_prompt = _build_messages(
        GenerationRequest(
            character=Character.KASUKABE_TSUMUGI,
            conversation_mode=ConversationMode.CHAT,
            input_text="テスト",
            control_mode=ControlMode.M3,
        )
    )[0]["content"]
    metan_prompt = _build_messages(
        GenerationRequest(
            character=Character.SHIKOKU_METAN,
            conversation_mode=ConversationMode.CHAT,
            input_text="テスト",
            control_mode=ControlMode.M3,
        )
    )[0]["content"]

    assert "[tone: zundamon_nanoda]" in zundamon_prompt
    assert "[tone: tsumugi_aashi]" in tsumugi_prompt
    assert "[tone: metan_plain]" in metan_prompt
    assert "[tone: tsumugi_aashi]" in tsumugi_prompt

    tsumugi_auto_prompt = _build_messages(
        GenerationRequest(
            character=Character.KASUKABE_TSUMUGI,
            conversation_mode=ConversationMode.AUTO_DIALOGUE,
            input_text="テスト",
            control_mode=ControlMode.M3,
            previous_speaker=Character.ZUNDAMON.value,
            previous_text="ずんだもんはよく分からないのだ。なのだなのだ！",
        )
    )[0]["content"]

    assert "[dialogue: reply_previous_first]" in tsumugi_auto_prompt
    assert "[dialogue: no_monologue]" in tsumugi_auto_prompt
    assert "Do not restate the user instruction as spoken content." in tsumugi_auto_prompt


def test_auto_dialogue_user_prompt_contains_previous_turn_context() -> None:
    messages = _build_messages(
        GenerationRequest(
            character=Character.SHIKOKU_METAN,
            conversation_mode=ConversationMode.AUTO_DIALOGUE,
            input_text="OpenAI と local LLM の違い",
            control_mode=ControlMode.M2,
            previous_speaker=Character.ZUNDAMON.value,
            previous_text="ずんだもんはよく分からないのだ。なのだなのだ！",
        )
    )

    user_prompt = messages[1]["content"]

    assert "zundamon" in user_prompt
    assert "OpenAI と local LLM" in user_prompt
    assert "Important behavior:" in user_prompt
    assert "Do not output Q:/A: labels" in user_prompt
def test_fallback_tts_generates_artifacts() -> None:
    response, _ = ResponseNormalizer().normalize(
        {
            "spoken_text": "OpenAI API is handy.",
            "persona": {"character": "shikoku_metan", "style": "logical_calm"},
            "prosody": {
                "speed_scale": 1.0,
                "pitch_scale": 0.04,
                "intonation_scale": 1.0,
                "volume_scale": 1.0,
                "pre_phoneme_length": 0.08,
                "post_phoneme_length": 0.1,
                "interrogative": False,
            },
        },
        Character.SHIKOKU_METAN,
    )
    query = build_fallback_audio_query(response.spoken_text, response.prosody, engine_style=True)
    wav = build_fallback_wav(query, 24000)
    assert query["accent_phrases"]
    assert wav.startswith(b"RIFF")


def test_run_turn_saves_artifacts_for_all_cases(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    cases = load_cases()
    last_session_id = None
    for case in cases:
        options = RunOptions(
            character=Character.ZUNDAMON,
            conversation_mode=ConversationMode.CHAT,
            llm_provider=LlmProviderKind.OPENAI,
            tts_backend=TtsBackendKind.ENGINE,
            control_mode=ControlMode.M3,
        )
        session, turn = system.run_turn(
            input_text=case["text"],
            options=options,
            session_id=last_session_id,
        )
        last_session_id = session.session_id
        turn_dir = Path(turn.save_dir)
        assert (turn_dir / "request.json").exists()
        assert (turn_dir / "normalized_response.json").exists()
        assert (turn_dir / "output.wav").exists()
        assert (turn_dir / "output.lab").exists()
        assert (turn_dir / "viseme_timeline_adjusted.json").exists()
    assert len(system.store.load_session(last_session_id).turns) == 20


def test_four_condition_compare_creates_four_results(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    options = RunOptions(
        character=Character.SHIKOKU_METAN,
        conversation_mode=ConversationMode.CHAT,
        llm_provider=LlmProviderKind.OPENAI,
        tts_backend=TtsBackendKind.ENGINE,
        control_mode=ControlMode.M2,
    )
    results = system.run_four_condition_compare(
        input_text="比較条件を整理して",
        options=options,
    )
    assert len(results) == 4
    assert {session.tts_backend for session, _ in results} == {
        TtsBackendKind.ENGINE,
        TtsBackendKind.CORE,
    }
    assert {session.llm_provider for session, _ in results} == {
        LlmProviderKind.OPENAI,
        LlmProviderKind.LOCAL,
    }


def test_auto_dialogue_runs_and_saves_summary(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    options = RunOptions(
        character=Character.SHIKOKU_METAN,
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        control_mode=ControlMode.M3,
        speaker_selection_mode=SpeakerSelectionMode.FIXED_ORDER,
        max_turns=5,
    )
    session, turns, stop_reason = system.run_auto_dialogue(
        theme="OpenAI とローカル LLM の違い",
        options=options,
    )
    assert len(turns) >= 1
    assert stop_reason in {"max_turns", "repeated_similarity"}
    assert session.final_summary
    summary_path = Path(system.store.root / session.session_id / "summary.json")
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert payload["final_summary"]


def test_auto_dialogue_preserves_text_instruction_separately_from_theme(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    options = RunOptions(
        character=Character.SHIKOKU_METAN,
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        control_mode=ControlMode.M3,
        speaker_selection_mode=SpeakerSelectionMode.FIXED_ORDER,
        max_turns=1,
    )

    session, turns, _ = system.run_auto_dialogue(
        theme="AIの自由度について",
        input_text="けんか腰で議論して",
        options=options,
    )

    request_payload = json.loads(
        (Path(turns[0].save_dir) / "request.json").read_text(encoding="utf-8")
    )
    assert session.turns
    assert request_payload["input_text"] == "けんか腰で議論して"
    assert request_payload["theme"] == "AIの自由度について"


def test_normalizer_strips_double_quotes_and_accepts_spoken_kana() -> None:
    response, warnings = ResponseNormalizer().normalize(
        {
            "spoken_text": 'OpenAIと"local"の"自由度"',
            "spoken_kana": 'オープンエーアイト"ローカル"ノ"ジユウド"',
            "persona": {"character": Character.SHIKOKU_METAN.value, "style": "logical_calm"},
        },
        Character.SHIKOKU_METAN,
    )

    assert '"' not in response.spoken_text
    assert '"' not in response.spoken_kana
    assert response.spoken_kana
    assert any("quotes" in warning for warning in warnings)


def test_prompt_mentions_spoken_kana_and_conversation_instruction() -> None:
    messages = _build_messages(
        GenerationRequest(
            character=Character.SHIKOKU_METAN,
            conversation_mode=ConversationMode.AUTO_DIALOGUE,
            input_text="けんか腰で議論して",
            theme="OpenAIとlocalの違い",
            control_mode=ControlMode.M3,
        )
    )

    assert "spoken_kana" in messages[0]["content"]
    assert "Treat user instructions as behavioral guidance" in messages[0]["content"]
    assert "User instruction: けんか腰で議論して" in messages[1]["content"]
    assert "Theme: OpenAIとlocalの違い" in messages[1]["content"]

def test_config_default_lip_sync_offset_is_minus_40(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    assert config.avatar.lip_sync_offset_ms == -40


def test_core_vvm_path_can_be_character_specific(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    config.voicevox_core_vvm_path = "./tools/voicevox_core/models/vvms/0.vvm"
    config.tts.characters[Character.ZUNDAMON].core_vvm_path = "./tools/voicevox_core/models/vvms/5.vvm"

    assert config.core_vvm_path_for(Character.SHIKOKU_METAN) == "./tools/voicevox_core/models/vvms/0.vvm"
    assert config.core_vvm_path_for(Character.ZUNDAMON) == "./tools/voicevox_core/models/vvms/5.vvm"


def test_avatar_layout_can_be_character_specific(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    config.avatar_layout.characters[Character.ZUNDAMON].mouth.left = 280

    assert config.avatar_layout_for(Character.SHIKOKU_METAN).mouth.left == 245
    assert config.avatar_layout_for(Character.ZUNDAMON).mouth.left == 280


def test_ensure_avatar_assets_refreshes_layout_manifest(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    layout = config.avatar_layout_for(Character.SHIKOKU_METAN).model_copy(deep=True)

    asset_dir = ensure_avatar_assets(tmp_path / "assets", Character.SHIKOKU_METAN, layout)
    first_manifest = json.loads((asset_dir / "layout.json").read_text(encoding="utf-8"))
    assert first_manifest["mouth"]["left"] == 245

    layout.mouth.left = 280
    ensure_avatar_assets(tmp_path / "assets", Character.SHIKOKU_METAN, layout)
    second_manifest = json.loads((asset_dir / "layout.json").read_text(encoding="utf-8"))
    assert second_manifest["mouth"]["left"] == 280


def test_build_avatar_preview_data_url_overlays_face_parts(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    asset_dir = ensure_avatar_assets(
        tmp_path / "assets",
        Character.SHIKOKU_METAN,
        config.avatar_layout_for(Character.SHIKOKU_METAN),
    )

    preview_url = build_avatar_preview_data_url(asset_dir)

    assert preview_url.startswith("data:image/png;base64,")


def test_select_core_vvm_path_switches_to_matching_sibling(tmp_path: Path) -> None:
    vvms_dir = tmp_path / "tools" / "voicevox_core" / "models" / "vvms"
    vvms_dir.mkdir(parents=True)
    first = vvms_dir / "0.vvm"
    second = vvms_dir / "5.vvm"
    first.write_bytes(b"first")
    second.write_bytes(b"second")

    class _Style:
        def __init__(self, style_id: int) -> None:
            self.id = style_id

    class _Meta:
        def __init__(self, style_ids: list[int]) -> None:
            self.styles = [_Style(style_id) for style_id in style_ids]

    class _Model:
        def __init__(self, style_ids: list[int]) -> None:
            self.metas = [_Meta(style_ids)]

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class _VoiceModelFile:
        STYLE_MAP = {str(first.resolve()): [2], str(second.resolve()): [22]}

        @classmethod
        def open(cls, path: str):
            return _Model(cls.STYLE_MAP[path])

    selected, warning = _select_core_vvm_path(str(tmp_path), str(first), 22, _VoiceModelFile)

    assert selected == second.resolve()
    assert warning is not None
    assert "0.vvm -> 5.vvm" in warning


def test_invalid_style_override_falls_back_to_character_default(tmp_path: Path) -> None:
    config = make_config(tmp_path)

    style_id, warning = _resolve_style_id(
        config,
        Character.ZUNDAMON,
        TtsBackendKind.CORE,
        2,
    )

    assert style_id == 3
    assert warning is not None
    assert "fell back to default style_id=3" in warning


def test_auto_dialogue_ui_creates_new_session_from_chat_selection(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    chat_options = RunOptions(conversation_mode=ConversationMode.CHAT)
    chat_session, _ = system.run_turn(input_text="hello", options=chat_options)

    assert _auto_dialogue_session_id(system, chat_session.session_id) is None

    auto_options = RunOptions(conversation_mode=ConversationMode.AUTO_DIALOGUE)
    auto_session, _, _ = system.run_auto_dialogue(theme="theme", options=auto_options)

    assert _auto_dialogue_session_id(system, auto_session.session_id) == auto_session.session_id


def test_auto_dialogue_uses_per_character_default_style_ids(monkeypatch, tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    captured: list[tuple[Character, int | None]] = []

    def fake_run_turn(**kwargs):
        options = kwargs["options"]
        session_id = kwargs.get("session_id")
        session = (
            system.store.load_session(session_id)
            if session_id
            else system.store.create_session(
                title="Auto Dialogue",
                conversation_mode=ConversationMode.AUTO_DIALOGUE,
                character_set=system.config.auto_dialogue.speaker_order,
                llm_provider=options.llm_provider,
                tts_backend=options.tts_backend,
            )
        )
        captured.append((options.character, options.style_id_override))
        turn_index = len(captured)
        turn = SimpleNamespace(
            turn_id=f"{turn_index:04d}",
            assistant_spoken_text=f"turn {turn_index}",
            stop_reason=None,
        )
        return session, turn

    monkeypatch.setattr(system, "run_turn", fake_run_turn)

    session, turns, stop_reason = system.run_auto_dialogue(
        theme="theme",
        options=RunOptions(
            character=Character.SHIKOKU_METAN,
            conversation_mode=ConversationMode.AUTO_DIALOGUE,
            tts_backend=TtsBackendKind.CORE,
            style_id_override=2,
            max_turns=3,
        ),
    )

    del session, turns, stop_reason
    assert captured == [
        (Character.SHIKOKU_METAN, 2),
        (Character.ZUNDAMON, 3),
        (Character.KASUKABE_TSUMUGI, 8),
    ]


def test_iter_auto_dialogue_yields_progress_turn_by_turn(monkeypatch, tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    system.config.auto_dialogue.repeated_similarity_stop_count = 99

    def fake_run_turn(**kwargs):
        options = kwargs["options"]
        session_id = kwargs.get("session_id")
        session = (
            system.store.load_session(session_id)
            if session_id
            else system.store.create_session(
                title="Auto Dialogue",
                conversation_mode=ConversationMode.AUTO_DIALOGUE,
                character_set=system.config.auto_dialogue.speaker_order,
                llm_provider=options.llm_provider,
                tts_backend=options.tts_backend,
            )
        )
        turn_index = len(session.turns) + 1
        utterances = {
            1: "first unique line",
            2: "second distant reply",
            3: "third separate summary",
        }
        turn = SimpleNamespace(
            turn_id=f"{turn_index:04d}",
            speaker=options.character.value,
            assistant_spoken_text=utterances[turn_index],
            stop_reason=None,
        )
        session.turns.append(turn)
        return session, turn

    monkeypatch.setattr(system, "run_turn", fake_run_turn)

    steps = list(
        system.iter_auto_dialogue(
            theme="theme",
            options=RunOptions(
                character=Character.SHIKOKU_METAN,
                conversation_mode=ConversationMode.AUTO_DIALOGUE,
                max_turns=3,
            ),
        )
    )

    assert [step[3] for step in steps] == [1, 2, 3]
    assert [step[2] for step in steps] == ["in_progress", "in_progress", "max_turns"]


def test_reset_session_tolerates_locked_turn_directory(monkeypatch, tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    session = system.store.create_session(
        title="Reset Test",
        conversation_mode=ConversationMode.CHAT,
        character_set=[Character.SHIKOKU_METAN],
        llm_provider=LlmProviderKind.OPENAI,
        tts_backend=TtsBackendKind.ENGINE,
    )
    session.summary = "old summary"
    session.final_summary = "old final summary"
    system.store.save_session(session)

    stale_turn_dir = system.store.turn_dir(session.session_id, 1)
    (stale_turn_dir / "output.wav").write_bytes(b"locked")

    monkeypatch.setattr(system.store, "_archive_turns_dir", lambda *args, **kwargs: None)
    monkeypatch.setattr(system.store, "_remove_tree_best_effort", lambda *args, **kwargs: False)

    reset_session = system.store.reset_session(session.session_id)

    assert reset_session.turns == []
    assert reset_session.summary == ""
    assert reset_session.final_summary == ""
    assert (system.store.root / session.session_id / "turns").exists()


def test_m2_m3_stabilize_high_pitch_prosody() -> None:
    response = NormalizedResponse(
        spoken_text="Test response",
        persona=Persona(character=Character.ZUNDAMON, style=PersonaStyle.FRIENDLY_BRIGHT),
        prosody=Prosody(
            speed_scale=1.35,
            pitch_scale=0.25,
            intonation_scale=1.8,
            volume_scale=1.45,
            pre_phoneme_length=0.24,
            post_phoneme_length=0.34,
            interrogative=False,
        ),
    )

    m2_response, m2_warnings = adapt_response_for_mode(response, ControlMode.M2)
    m3_response, m3_warnings = adapt_response_for_mode(response, ControlMode.M3)

    assert m2_response.prosody.pitch_scale <= 0.095
    assert m3_response.prosody.pitch_scale <= 0.095
    assert m2_response.prosody.intonation_scale <= 1.34
    assert m3_response.prosody.intonation_scale <= 1.34
    assert "control mode M2 ignored reading overrides and emphasis" in m2_warnings
    assert any("natural voice rendering" in warning for warning in m3_warnings)


def test_stage_html_keeps_three_character_slots_and_autoplay_flag(tmp_path: Path) -> None:
    system = VoiceVoxLMSystem(make_config(tmp_path))
    session = system.store.create_session(
        title="Auto Dialogue",
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        character_set=[
            Character.SHIKOKU_METAN,
            Character.ZUNDAMON,
            Character.KASUKABE_TSUMUGI,
        ],
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
    )
    options = RunOptions(
        character=Character.SHIKOKU_METAN,
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        control_mode=ControlMode.M3,
    )
    session, _ = system.run_turn(
        input_text="first line",
        options=options,
        session_id=session.session_id,
    )

    html = _build_session_stage_html(system.config, session, autoplay_latest=True)

    assert '"id": "shikoku_metan"' in html
    assert '"id": "zundamon"' in html
    assert '"id": "kasukabe_tsumugi"' in html
    assert "grid-template-columns: repeat(3, minmax(0, 1fr));" in html
    assert "min-width: 816px;" in html
    assert "const autoplayOnLoad = true;" in html
    assert "const muteAutoplay = false;" in html
    assert "const startIndex = 0;" in html
    assert "activateTurn(currentIndex, true, false);" in html
    assert "window.__vvReleaseFocus();" in html
    assert "id='vv-turns'" in html
    assert 'onclick="window.__vvActivateTurn(${index}, false); window.__vvReleaseFocus();"' not in html
    assert 'turnRow.classList.add("active")' not in html
    assert "{{" not in html


def test_history_html_uses_character_columns_in_time_order(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    session = SessionRecord(
        session_id="session_001",
        title="timeline",
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        character_set=[
            Character.SHIKOKU_METAN,
            Character.ZUNDAMON,
            Character.KASUKABE_TSUMUGI,
        ],
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        created_at="2026-04-17T06:00:00+00:00",
        updated_at="2026-04-17T06:00:00+00:00",
        turns=[
            TurnRecord(
                turn_id="0001",
                speaker=Character.ZUNDAMON.value,
                utterance_type="auto_character",
                assistant_spoken_text="line one",
                timestamp="2026-04-17T06:00:01+00:00",
            ),
            TurnRecord(
                turn_id="0002",
                speaker=Character.KASUKABE_TSUMUGI.value,
                utterance_type="auto_character",
                assistant_spoken_text="line two",
                timestamp="2026-04-17T06:00:02+00:00",
            ),
        ],
    )

    html = _build_history_timeline_html(config, session)

    assert "grid-template-columns: 86px repeat(3, minmax(0, 1fr));" in html
    assert "line one" in html
    assert "line two" in html
    assert html.index("0001") < html.index("0002")


def test_history_html_embeds_audio_controls_when_wav_exists(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    wav_path = tmp_path / "turn.wav"
    wav_path.write_bytes(b"RIFFtest")
    turn_dir = tmp_path / "turn_0001"
    turn_dir.mkdir()
    (turn_dir / "generation_info.json").write_text(
        json.dumps(
            {
                "control_mode": "M2",
                "llm_provider_used": "openai",
                "llm_model_name": "gpt-4.1-mini",
                "tts_backend_requested": "core",
                "tts_backend_used": "core",
                "style_id": 2,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    session = SessionRecord(
        session_id="session_003",
        title="timeline-audio",
        conversation_mode=ConversationMode.CHAT,
        character_set=[Character.SHIKOKU_METAN],
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        created_at="2026-04-17T06:00:00+00:00",
        updated_at="2026-04-17T06:00:00+00:00",
        turns=[
            TurnRecord(
                turn_id="0001",
                speaker=Character.SHIKOKU_METAN.value,
                utterance_type="assistant",
                assistant_spoken_text="line with audio",
                output_wav_path=str(wav_path),
                save_dir=str(turn_dir),
                timestamp="2026-04-17T06:00:01+00:00",
            )
        ],
    )

    html = _build_history_timeline_html(config, session)

    assert "<audio controls" in html
    assert "LLM: openai" in html
    assert "TTS: core" in html
    assert "Mode: M2" in html
    assert "Model: gpt-4.1-mini" in html
    assert "Style: 2" in html
    assert "max-height: 960px;" in html


def test_turn_playback_wait_seconds_uses_wav_duration() -> None:
    short_turn = TurnRecord(
        turn_id="0001",
        speaker=Character.SHIKOKU_METAN.value,
        utterance_type="assistant",
        assistant_spoken_text="short",
        metrics={"wav_duration_ms": 1200},
        timestamp="2026-04-17T06:00:01+00:00",
    )
    missing_metrics_turn = TurnRecord(
        turn_id="0002",
        speaker=Character.ZUNDAMON.value,
        utterance_type="assistant",
        assistant_spoken_text="fallback",
        timestamp="2026-04-17T06:00:02+00:00",
    )

    assert _turn_playback_wait_seconds(short_turn) > 3.3
    assert _turn_playback_wait_seconds(missing_metrics_turn) == 1.2


def test_display_characters_uses_auto_dialogue_speaker_order(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    session = SessionRecord(
        session_id="session_002",
        title="legacy auto",
        conversation_mode=ConversationMode.AUTO_DIALOGUE,
        character_set=[Character.SHIKOKU_METAN],
        llm_provider=LlmProviderKind.LOCAL,
        tts_backend=TtsBackendKind.CORE,
        created_at="2026-04-17T06:00:00+00:00",
        updated_at="2026-04-17T06:00:00+00:00",
    )

    characters = _display_characters(config, session)

    assert characters == [
        Character.SHIKOKU_METAN,
        Character.ZUNDAMON,
        Character.KASUKABE_TSUMUGI,
    ]


def test_hidden_autoplay_audio_html_has_no_controls() -> None:
    html = _build_hidden_autoplay_audio_html(b"RIFFtest")

    assert "__vvEnqueueLiveAudio" in html
    assert 'host.__vvEnqueueLiveAudio("data:audio/wav;base64,' in html
    assert "controls" not in html
    assert "__vvAudioPlaybackQueue" not in html
 

def test_audio_bootstrap_html_installs_unlock_hooks() -> None:
    html = _build_audio_bootstrap_html()

    assert "__vvAudioBootstrapInstalled" in html
    assert "__vvEnqueueLiveAudio" in html
    assert "__vvDrainLiveAudioQueue" in html
    assert "__vvLiveAudioQueue" in html
    assert 'id = "vv-live-audio"' in html
    assert 'addEventListener("pointerdown"' in html
    assert 'addEventListener("keydown"' in html


def test_wav_duration_seconds_reads_wave_file(tmp_path: Path) -> None:
    wav_path = tmp_path / "sample.wav"
    import wave

    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x00" * 24000)

    turn = TurnRecord(
        turn_id="0009",
        speaker=Character.SHIKOKU_METAN.value,
        utterance_type="assistant",
        output_wav_path=str(wav_path),
        timestamp="2026-04-17T06:00:09+00:00",
    )

    assert _wav_duration_seconds(turn) == 1.0
