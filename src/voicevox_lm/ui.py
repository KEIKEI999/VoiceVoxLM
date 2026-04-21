from __future__ import annotations

from datetime import datetime
from html import escape
import io
import json
import time
from pathlib import Path
import wave

import streamlit as st
from streamlit.components.v1 import html as component_html

from .avatar import (
    build_character_cast_payload,
    build_avatar_preview_data_url,
    build_session_timeline_player_html,
    build_session_stage_shell_html,
    build_stage_update_html,
    bytes_to_audio_data_url,
    ensure_avatar_assets,
    image_to_data_url,
)
from .config import AppConfig
from .user_dict import WORD_TYPE_LABELS, WORD_TYPES, UserDictEntry, UserDictManager
from .models import (
    CHARACTER_LABELS,
    Character,
    ControlMode,
    ConversationMode,
    LlmProviderKind,
    RunOptions,
    SessionRecord,
    SpeakerSelectionMode,
    TtsBackendKind,
    TurnRecord,
    style_catalog_for,
    style_label,
)
from .orchestrator import VoiceVoxLMSystem


HISTORY_BUBBLE_COLORS = {
    Character.SHIKOKU_METAN: "#f7ecfb",
    Character.ZUNDAMON: "#edf9df",
    Character.KASUKABE_TSUMUGI: "#fff1db",
}


def run_app() -> None:
    st.set_page_config(page_title="VoiceVoxLM", layout="wide")
    st.title("VoiceVoxLM")
    st.caption("LLM / VOICEVOX comparison workspace")
    # Prevent browser scroll-anchoring from moving the page on DOM updates
    st.markdown(
        "<style>"
        "html, body, .main .block-container, section[data-testid='stMain'] { overflow-anchor: none !important; }"
        "</style>",
        unsafe_allow_html=True,
    )
    component_html(_build_audio_bootstrap_html(), height=0)

    system = _get_system()
    sessions = system.store.list_sessions()
    session_map = {f"{session.title} ({session.session_id})": session.session_id for session in sessions}

    with st.sidebar:
        st.subheader("Sessions")
        if st.button("New Session"):
            session = system.store.create_session(
                title="New Session",
                conversation_mode=ConversationMode.CHAT,
                character_set=[Character.SHIKOKU_METAN],
                llm_provider=LlmProviderKind.OPENAI,
                tts_backend=TtsBackendKind.ENGINE,
            )
            st.session_state["selected_session_id"] = session.session_id
            st.rerun()

        selected_label = st.selectbox("Select", options=list(session_map.keys()) or ["(none)"], index=0)
        selected_session_id = session_map.get(selected_label)
        if selected_session_id:
            session = system.store.load_session(selected_session_id)
            st.session_state["selected_session_id"] = session.session_id
            new_title = st.text_input("Title", value=session.title)
            if st.button("Rename"):
                system.store.rename_session(session.session_id, new_title)
                st.rerun()
            if st.button("Reset"):
                system.store.reset_session(session.session_id)
                st.rerun()
            if st.button("Duplicate"):
                duplicate = system.store.duplicate_session(session.session_id)
                st.session_state["selected_session_id"] = duplicate.session_id
                st.rerun()
            if st.button("Delete"):
                system.store.delete_session(session.session_id)
                st.session_state["selected_session_id"] = None
                st.rerun()

    options = _build_options(system.config)
    _render_user_dict_expander(system.user_dict_manager, system.config.voicevox_engine_url)
    selected_session_id = st.session_state.get("selected_session_id")
    selected_session = system.store.load_session(selected_session_id) if selected_session_id else None
    top_left, top_right = st.columns([1.0, 2.4])

    with top_left:
        st.subheader("Input")
        text_input = st.text_area("Text", height=120, placeholder="おはよう")
        theme_input = st.text_input("Theme", value="OpenAI と local LLM の違い")
        send_clicked = st.button("Send", use_container_width=True)
        auto_clicked = st.button("Start Auto Dialogue", use_container_width=True)
        compare_clicked = st.button("Run 4-condition Compare", use_container_width=True)
        if options.conversation_mode == ConversationMode.AUTO_DIALOGUE:
            st.info("Auto Dialogue では話者ごとの既定スタイルを使います。")

    with top_right:
        st.subheader("Conversation")
        # Fixed-height container prevents the column from growing on each rerun.
        # A growing Conversation panel pushes Stage down, which causes the browser
        # to scroll-anchor toward Stage — the root cause of the scroll jump.
        with st.container(height=860, border=False):
            history_placeholder = st.empty()
            _render_history_panel(history_placeholder, system.config, selected_session)

    st.subheader("Stage")
    stage_placeholder = st.empty()
    if not auto_clicked:
        _render_stage_panel(stage_placeholder, system.config, selected_session)

    if send_clicked:
        if not text_input.strip():
            st.warning("Text 欄にメッセージを入力してください。")
        else:
            session, _ = system.run_turn(
                input_text=text_input,
                options=options,
                session_id=selected_session_id,
            )
            st.session_state["selected_session_id"] = session.session_id
            st.rerun()

    if auto_clicked and theme_input.strip():
        component_html(_build_audio_warmup_html(), height=0)
        time.sleep(0.12)
        auto_session_id = _auto_dialogue_session_id(system, selected_session_id)
        session = _run_auto_dialogue_live(
            system=system,
            theme=theme_input,
            input_text=text_input,
            options=options.model_copy(update={"conversation_mode": ConversationMode.AUTO_DIALOGUE}),
            session_id=auto_session_id,
            history_placeholder=history_placeholder,
            stage_placeholder=stage_placeholder,
        )
        if session is not None:
            st.session_state["selected_session_id"] = session.session_id
        st.rerun()

    if compare_clicked and text_input.strip():
        results = system.run_four_condition_compare(
            input_text=text_input,
            options=options,
            session_id=selected_session_id,
        )
        if results:
            st.session_state["selected_session_id"] = results[0][0].session_id
        st.rerun()


def _run_auto_dialogue_live(
    *,
    system: VoiceVoxLMSystem,
    theme: str,
    input_text: str,
    options: RunOptions,
    session_id: str | None,
    history_placeholder,
    stage_placeholder,
) -> SessionRecord | None:
    session: SessionRecord | None = None
    final_stop_reason = "max_turns"
    auto_iter = system.iter_auto_dialogue(
        theme=theme,
        input_text=input_text,
        options=options,
        session_id=session_id,
    )
    with st.status("Auto Dialogue is generating turns...", expanded=True) as status:
        try:
            session, turn, stop_reason, turn_index, total_turns = next(auto_iter)
        except StopIteration:
            status.update(label="Auto Dialogue did not produce any turns.", state="error")
            return None

        while True:
            final_stop_reason = stop_reason
            status.write(
                f"{turn_index}/{total_turns}: "
                f"{CHARACTER_LABELS[Character(turn.speaker)]} -> {turn.assistant_spoken_text}"
            )
            render_started = time.perf_counter()
            _render_history_panel(history_placeholder, system.config, session)
            _render_stage_panel(stage_placeholder, system.config, session, autoplay_latest=True)
            st.session_state["selected_session_id"] = session.session_id

            next_payload = None
            try:
                next_payload = next(auto_iter)
            except StopIteration:
                next_payload = None

            remaining = _turn_playback_wait_seconds(turn) - (time.perf_counter() - render_started)
            if remaining > 0:
                time.sleep(remaining)

            if next_payload is None:
                break

            session, turn, stop_reason, turn_index, total_turns = next_payload

        label = "Auto Dialogue finished." if final_stop_reason == "max_turns" else (
            f"Auto Dialogue stopped: {final_stop_reason}"
        )
        status.update(label=label, state="complete")
    return session


def _render_user_dict_expander(manager: UserDictManager, engine_url: str) -> None:
    with st.expander("ユーザー辞書"):
        # --- Import / Export ---
        col_import, col_export, col_sync = st.columns(3)
        with col_export:
            csv_bytes = manager.to_csv().encode("utf-8-sig")
            st.download_button(
                "CSVエクスポート",
                data=csv_bytes,
                file_name="user_dict.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with col_import:
            uploaded = st.file_uploader(
                "CSVインポート",
                type=["csv"],
                key="user_dict_csv_upload",
                label_visibility="collapsed",
            )
            if uploaded is not None:
                csv_text = io.TextIOWrapper(uploaded, encoding="utf-8-sig").read()
                count, warnings = manager.import_csv(csv_text)
                if count:
                    st.success(f"{count} 件インポートしました")
                for w in warnings:
                    st.warning(w)
                st.rerun()
        with col_sync:
            if st.button("Engine に同期", use_container_width=True):
                sync_warnings = manager.sync_to_engine(engine_url)
                if sync_warnings:
                    for w in sync_warnings:
                        st.warning(w)
                else:
                    st.success("同期完了")

        st.divider()

        # --- Add form ---
        with st.form("user_dict_add_form", clear_on_submit=True):
            fc1, fc2, fc3, fc4, fc5 = st.columns([2, 2, 2, 1, 1])
            with fc1:
                new_surface = st.text_input("表層形", placeholder="OpenAI")
            with fc2:
                new_reading = st.text_input("読み（カタカナ）", placeholder="オープンエーアイ")
            with fc3:
                new_word_type = st.selectbox(
                    "品詞",
                    options=WORD_TYPES,
                    format_func=lambda v: WORD_TYPE_LABELS.get(v, v),
                )
            with fc4:
                new_accent = st.number_input("アクセント型", min_value=0, value=0, step=1)
            with fc5:
                new_priority = st.number_input("優先度", min_value=0, max_value=10, value=10, step=1)
            submitted = st.form_submit_button("追加", use_container_width=True)
            if submitted:
                if new_surface.strip() and new_reading.strip():
                    manager.add(
                        UserDictEntry(
                            surface=new_surface.strip(),
                            reading=new_reading.strip(),
                            word_type=new_word_type,
                            accent_type=int(new_accent),
                            priority=int(new_priority),
                        )
                    )
                    st.rerun()
                else:
                    st.warning("表層形と読みは必須です")

        # --- Entry list ---
        entries = manager.entries()
        if not entries:
            st.caption("登録済みの単語はありません")
        else:
            header_cols = st.columns([2, 2, 2, 1, 1, 1])
            for label in ("表層形", "読み", "品詞", "アクセント", "優先度", ""):
                header_cols[["表層形", "読み", "品詞", "アクセント", "優先度", ""].index(label)].caption(label)
            for idx, entry in enumerate(entries):
                row = st.columns([2, 2, 2, 1, 1, 1])
                row[0].write(entry.surface)
                row[1].write(entry.reading)
                row[2].write(WORD_TYPE_LABELS.get(entry.word_type, entry.word_type))
                row[3].write(str(entry.accent_type))
                row[4].write(str(entry.priority))
                if row[5].button("削除", key=f"user_dict_del_{idx}"):
                    removed = manager.remove(idx)
                    if removed and removed.engine_uuid:
                        manager.remove_from_engine(engine_url, removed.engine_uuid)
                    st.rerun()


def _build_options(config: AppConfig) -> RunOptions:
    st.subheader("Conditions")
    col1, col2 = st.columns(2)
    with col1:
        character = Character(
            st.selectbox(
                "Character",
                options=[item.value for item in Character],
                format_func=lambda value: CHARACTER_LABELS[Character(value)],
            )
        )
        conversation_mode = ConversationMode(
            st.selectbox("Conversation Mode", options=[item.value for item in ConversationMode])
        )
        llm_provider = LlmProviderKind(
            st.selectbox("LLM Provider", options=[item.value for item in LlmProviderKind])
        )
        tts_backend = TtsBackendKind(
            st.selectbox("TTS Backend", options=[item.value for item in TtsBackendKind])
        )
        control_mode = ControlMode(
            st.selectbox("Control Mode", options=[item.value for item in ControlMode])
        )
    with col2:
        style_id_default = config.style_id_for(character, tts_backend)
        style_options = [style_id for style_id, _ in style_catalog_for(character)] or [style_id_default]
        default_index = style_options.index(style_id_default) if style_id_default in style_options else 0
        if conversation_mode == ConversationMode.AUTO_DIALOGUE:
            st.caption("Auto Dialogue は各キャラクターの既定スタイルを自動で使います。")
            style_id_override = None
        else:
            selected_style_id = st.selectbox(
                "Voice Style",
                options=style_options,
                index=default_index,
                format_func=lambda style_id: style_label(character, style_id),
                key=f"voice_style::{character.value}",
            )
            style_id_override = int(selected_style_id)
        avatar_enabled = st.checkbox("Avatar", value=config.avatar.enabled)
        lip_sync_enabled = st.checkbox("Lip Sync", value=config.avatar.lip_sync_enabled)
        blink_enabled = st.checkbox("Blink", value=config.avatar.blink_enabled)
        lip_sync_offset_ms = st.slider(
            "Lip Sync Offset (ms)", -300, 300, config.avatar.lip_sync_offset_ms, 10
        )
        speaker_selection_mode = SpeakerSelectionMode(
            st.selectbox(
                "Auto Speaker Selection",
                options=[item.value for item in SpeakerSelectionMode],
            )
        )
        max_turns = st.slider("Max Turns", 1, 20, config.auto_dialogue.max_turns)
    return RunOptions(
        character=character,
        conversation_mode=conversation_mode,
        llm_provider=llm_provider,
        tts_backend=tts_backend,
        control_mode=control_mode,
        style_id_override=style_id_override,
        avatar_enabled=avatar_enabled,
        lip_sync_enabled=lip_sync_enabled,
        blink_enabled=blink_enabled,
        lip_sync_offset_ms=lip_sync_offset_ms,
        speaker_selection_mode=speaker_selection_mode,
        max_turns=max_turns,
    )


def _turn_playback_wait_seconds(turn: TurnRecord) -> float:
    wav_seconds = _wav_duration_seconds(turn)
    if wav_seconds <= 0:
        return 1.2
    return min(max(wav_seconds + 2.15, 1.2), 12.0)


def _stage_component_height(session: SessionRecord) -> int:
    # Fixed height: prevents Streamlit from updating the iframe height attribute
    # on every rerun (which causes a layout shift and scroll jump).
    cast_count = max(len(session.character_set), 1)
    return max(1320, 980 + cast_count * 80)


def _render_history(config: AppConfig, session: SessionRecord) -> None:
    st.markdown(_build_history_timeline_html(config, session), unsafe_allow_html=True)


def _render_history_panel(history_placeholder, config: AppConfig, session: SessionRecord | None) -> None:
    with history_placeholder.container():
        if session:
            _render_history(config, session)
        else:
            st.info("Create or select a session to see the conversation.")


def _render_latest_turn(config: AppConfig, turn: TurnRecord) -> None:
    turn_dir = Path(turn.save_dir)
    st.write(f"speaker: `{turn.speaker}`")
    st.write(f"spoken_text: {turn.assistant_spoken_text}")
    st.write(f"save_dir: `{turn.save_dir}`")

    wav_path = turn_dir / "output.wav"
    if wav_path.exists():
        audio_data_url = bytes_to_audio_data_url(wav_path.read_bytes())
        st.markdown(
            f"<audio controls preload='none' tabindex='-1' style='width:100%;'>"
            f"<source src='{audio_data_url}' type='audio/wav' /></audio>",
            unsafe_allow_html=True,
        )

    normalized_path = turn_dir / "normalized_response.json"
    if normalized_path.exists():
        st.json(json.loads(normalized_path.read_text(encoding="utf-8")))

    metrics_path = turn_dir / "metrics.json"
    if metrics_path.exists():
        with st.expander("Metrics"):
            st.json(json.loads(metrics_path.read_text(encoding="utf-8")))

    raw_path = turn_dir / "llm_raw.json"
    if raw_path.exists():
        with st.expander("LLM Raw"):
            st.code(raw_path.read_text(encoding="utf-8"), language="json")

    lab_path = turn_dir / "output.lab"
    if lab_path.exists():
        with st.expander("LAB"):
            st.code(lab_path.read_text(encoding="utf-8"), language="text")


def _render_stage_panel(
    stage_placeholder,
    config: AppConfig,
    session: SessionRecord | None,
    *,
    autoplay_latest: bool = False,
) -> None:
    with stage_placeholder.container():
        if session and session.turns:
            stage_tab, detail_tab = st.tabs(["Timeline Replay", "Latest Turn"])
            with stage_tab:
                if autoplay_latest:
                    st.caption("Live replay is following the latest generated turn.")
                    replay_start_index = max(len(session.turns) - 1, 0)
                else:
                    replay_start_index = _render_replay_start_selector(session)

                # Shell (iframe) is regenerated only when session or cast composition changes.
                # On every other rerun we re-emit the SAME cached HTML so Streamlit's delta
                # diffing keeps the existing iframe alive — no reload, no layout shift.
                shell_key = _stage_shell_key(config, session)
                if st.session_state.get("_stage_shell_key") != shell_key:
                    st.session_state["_stage_shell_key"] = shell_key
                    shell_html = _build_session_stage_shell_html(config, session)
                    st.session_state["_stage_shell_html"] = shell_html
                else:
                    shell_html = st.session_state.get("_stage_shell_html") or _build_session_stage_shell_html(config, session)
                component_html(shell_html, height=_stage_component_height(session))

                # Always push updated turn data via a separate height=0 injector.
                turns_payload = _build_turns_payload(config, session)
                update_html = build_stage_update_html(turns_payload, autoplay_latest, replay_start_index)
                component_html(update_html, height=0)

            with detail_tab:
                _render_latest_turn(config, session.turns[-1])
        else:
            st.info("Generate at least one turn to open the stage player.")


def _stage_shell_key(config: AppConfig, session: SessionRecord) -> str:
    characters = _display_characters(config, session)
    return f"{session.session_id}::{','.join(c.value for c in characters)}"


def _build_cast_payload(config: AppConfig, session: SessionRecord) -> list[dict]:
    cast_entries: list[dict] = []
    seen: set[str] = set()
    for character in _display_characters(config, session):
        cast_entries.append(
            {
                "id": character.value,
                "label": CHARACTER_LABELS[character],
                "character": character,
                "layout": config.avatar_layout_for(character),
            }
        )
        seen.add(character.value)
    for turn in session.turns:
        if turn.speaker not in Character._value2member_map_ or turn.speaker in seen:
            continue
        character = Character(turn.speaker)
        cast_entries.append(
            {
                "id": turn.speaker,
                "label": CHARACTER_LABELS[character],
                "character": character,
                "layout": config.avatar_layout_for(character),
            }
        )
        seen.add(turn.speaker)
    return build_character_cast_payload(config.assets_dir, cast_entries)


def _build_turns_payload(config: AppConfig, session: SessionRecord) -> list[dict]:
    turns_payload: list[dict] = []
    for turn in session.turns:
        if turn.speaker not in Character._value2member_map_:
            continue
        turn_dir = Path(turn.save_dir)
        wav_path = turn_dir / "output.wav"
        viseme_path = turn_dir / "viseme_timeline_adjusted.json"
        avatar_config_path = turn_dir / "avatar_config.json"
        if not wav_path.exists() or not viseme_path.exists() or not avatar_config_path.exists():
            continue
        avatar_config = json.loads(avatar_config_path.read_text(encoding="utf-8"))
        turns_payload.append(
            {
                "speaker": turn.speaker,
                "text": turn.assistant_spoken_text or turn.user_text,
                "audio": bytes_to_audio_data_url(wav_path.read_bytes()),
                "visemes": json.loads(viseme_path.read_text(encoding="utf-8")),
                "blinks": avatar_config.get("blink_timeline", []),
            }
        )
    return turns_payload


def _build_session_stage_shell_html(config: AppConfig, session: SessionRecord) -> str:
    cast = _build_cast_payload(config, session)
    return build_session_stage_shell_html(
        cast,
        enabled=True,
        lip_sync_enabled=True,
        blink_enabled=True,
        show_turn_list=True,
    )


def _build_history_timeline_html(config: AppConfig, session: SessionRecord) -> str:
    characters = _display_characters(config, session)
    if not characters:
        return (
            "<div style='padding:18px;border:1px solid rgba(90,62,44,0.12);"
            "border-radius:22px;background:rgba(255,255,255,0.72);'>"
            "No turns yet."
            "</div>"
        )

    header_cells: list[str] = ["<div class='vv-history-corner'>Time</div>"]
    for character in characters:
        asset_dir = ensure_avatar_assets(config.assets_dir, character, config.avatar_layout_for(character))
        header_cells.append(
            (
                "<div class='vv-history-character'>"
                f"<img src='{build_avatar_preview_data_url(asset_dir)}' alt='' />"
                f"<div>{escape(CHARACTER_LABELS[character])}</div>"
                "</div>"
            )
        )

    rows: list[str] = []
    for turn in session.turns:
        if turn.speaker not in Character._value2member_map_:
            continue
        speaker = Character(turn.speaker)
        timestamp = _format_turn_timestamp(turn.timestamp)
        time_cell = (
            "<div class='vv-history-meta'>"
            f"<div class='vv-history-turn'>{escape(turn.turn_id)}</div>"
            f"<div class='vv-history-time'>{escape(timestamp)}</div>"
            "</div>"
        )
        row_cells: list[str] = [time_cell]
        for character in characters:
            if character == speaker:
                audio_html = ""
                wav_path = Path(turn.output_wav_path) if turn.output_wav_path else None
                if wav_path and wav_path.exists():
                    audio_html = (
                        "<audio controls preload='none' tabindex='-1' style='width:100%;margin-top:10px;'>"
                        f"<source src='{bytes_to_audio_data_url(wav_path.read_bytes())}' type='audio/wav' />"
                        "</audio>"
                    )
                metadata_html = _turn_metadata_html(session, turn)
                row_cells.append(
                    (
                        "<div class='vv-history-cell vv-history-cell-active'>"
                        f"<div class='vv-history-bubble' style='background:{HISTORY_BUBBLE_COLORS[character]};'>"
                        f"{metadata_html}"
                        f"{escape(turn.assistant_spoken_text or turn.user_text)}"
                        f"{audio_html}"
                        "</div>"
                        "</div>"
                    )
                )
            else:
                row_cells.append("<div class='vv-history-cell'></div>")
        rows.append(f"<div class='vv-history-row'>{''.join(row_cells)}</div>")

    return f"""
<style>
.vv-history-board {{
  display: grid;
  gap: 10px;
  max-height: 960px;
  overflow: auto;
  padding-right: 6px;
  overflow-anchor: none;
}}
.vv-history-row,
.vv-history-header {{
  display: grid;
  grid-template-columns: 86px repeat({len(characters)}, minmax(0, 1fr));
  gap: 10px;
  align-items: stretch;
}}
.vv-history-header {{
  position: sticky;
  top: 0;
  z-index: 2;
}}
.vv-history-corner,
.vv-history-character,
.vv-history-meta,
.vv-history-cell {{
  min-height: 74px;
}}
.vv-history-corner,
.vv-history-character {{
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 20px;
  background: rgba(255,255,255,0.82);
  border: 1px solid rgba(90, 62, 44, 0.12);
  color: #5a3e2c;
  font-size: 12px;
  font-weight: 700;
  text-align: center;
  padding: 12px 10px;
}}
.vv-history-character {{
  gap: 10px;
  justify-content: flex-start;
}}
.vv-history-character img {{
  width: 52px;
  height: 52px;
  object-fit: cover;
  border-radius: 16px;
  border: 1px solid rgba(90, 62, 44, 0.08);
}}
.vv-history-meta {{
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 4px;
  border-radius: 18px;
  background: rgba(248, 244, 238, 0.95);
  border: 1px solid rgba(90, 62, 44, 0.10);
  color: #7b6354;
  font-size: 11px;
}}
.vv-history-turn {{
  font-weight: 700;
  color: #5a3e2c;
}}
.vv-history-cell {{
  position: relative;
}}
.vv-history-cell-active {{
  display: flex;
  align-items: center;
}}
.vv-history-bubble {{
  position: relative;
  width: 100%;
  border-radius: 22px 22px 22px 8px;
  padding: 14px 16px;
  border: 1px solid rgba(90, 62, 44, 0.10);
  box-shadow: 0 12px 26px rgba(71, 52, 34, 0.08);
  color: #2d2017;
  line-height: 1.65;
  word-break: break-word;
}}
.vv-history-meta-badges {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}}
.vv-history-badge {{
  display: inline-flex;
  align-items: center;
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(255,255,255,0.74);
  border: 1px solid rgba(90, 62, 44, 0.10);
  color: #5a3e2c;
  font-size: 11px;
  line-height: 1.2;
}}
.vv-history-bubble::before {{
  content: "";
  position: absolute;
  left: 20px;
  bottom: -10px;
  width: 18px;
  height: 18px;
  background: inherit;
  border-right: 1px solid rgba(90, 62, 44, 0.10);
  border-bottom: 1px solid rgba(90, 62, 44, 0.10);
  transform: rotate(35deg);
  border-radius: 0 0 6px 0;
}}
</style>
<div class="vv-history-board">
  <div class="vv-history-header">{''.join(header_cells)}</div>
  {''.join(rows) if rows else "<div class='vv-history-row'><div class='vv-history-meta'>No turns</div></div>"}
</div>
"""


def _display_characters(config: AppConfig, session: SessionRecord) -> list[Character]:
    characters: list[Character] = []
    seen: set[Character] = set()
    seed_characters = (
        config.auto_dialogue.speaker_order
        if session.conversation_mode == ConversationMode.AUTO_DIALOGUE
        else session.character_set
    )
    for character in seed_characters:
        if character not in seen:
            characters.append(character)
            seen.add(character)
    for turn in session.turns:
        if turn.speaker in Character._value2member_map_:
            character = Character(turn.speaker)
            if character not in seen:
                characters.append(character)
                seen.add(character)
    return characters


def _turn_metadata_html(session: SessionRecord, turn: TurnRecord) -> str:
    request_path = Path(turn.save_dir) / "request.json" if turn.save_dir else None
    generation_info_path = Path(turn.save_dir) / "generation_info.json" if turn.save_dir else None
    control_mode = ""
    llm_provider = session.llm_provider.value
    llm_model = ""
    tts_backend = session.tts_backend.value
    style_id = (turn.metrics or {}).get("style_id")
    actual_backend = ""
    if request_path and request_path.exists():
        try:
            payload = json.loads(request_path.read_text(encoding="utf-8"))
            control_mode = str(payload.get("control_mode") or "")
        except json.JSONDecodeError:
            control_mode = ""
    if generation_info_path and generation_info_path.exists():
        try:
            payload = json.loads(generation_info_path.read_text(encoding="utf-8"))
            llm_provider = str(payload.get("llm_provider_used") or llm_provider)
            llm_model = str(payload.get("llm_model_name") or "")
            tts_backend = str(payload.get("tts_backend_requested") or tts_backend)
            actual_backend = str(payload.get("tts_backend_used") or "")
            style_id = payload.get("style_id", style_id)
            control_mode = str(payload.get("control_mode") or control_mode)
        except json.JSONDecodeError:
            pass
    badges = [
        f"LLM: {llm_provider}",
        f"Mode: {control_mode or '?'}",
        f"TTS: {tts_backend}",
    ]
    if llm_model:
        badges.append(f"Model: {llm_model}")
    if actual_backend and actual_backend != tts_backend:
        badges.append(f"Actual: {actual_backend}")
    if style_id is not None:
        badges.append(f"Style: {style_id}")
    return (
        "<div class='vv-history-meta-badges'>"
        + "".join(f"<span class='vv-history-badge'>{escape(str(badge))}</span>" for badge in badges)
        + "</div>"
    )


def _render_replay_start_selector(session: SessionRecord) -> int:
    if not session.turns:
        return 0
    options = list(range(len(session.turns)))
    key = f"replay_start::{session.session_id}"
    latest_index = len(options) - 1
    if key not in st.session_state or st.session_state[key] not in options:
        st.session_state[key] = latest_index
    selected = st.selectbox(
        "Replay Start",
        options=options,
        index=options.index(int(st.session_state[key])),
        key=key,
        format_func=lambda value: _replay_turn_label(session.turns[value]),
    )
    return int(selected)


def _replay_turn_label(turn: TurnRecord) -> str:
    speaker_label = CHARACTER_LABELS.get(Character(turn.speaker), turn.speaker) if turn.speaker in Character._value2member_map_ else turn.speaker
    text = (turn.assistant_spoken_text or turn.user_text or "").strip()
    preview = text[:18] + ("..." if len(text) > 18 else "")
    return f"{turn.turn_id} | {speaker_label} | {preview or '(blank)'}"


def _wav_duration_seconds(turn: TurnRecord) -> float:
    wav_path = Path(turn.output_wav_path) if turn.output_wav_path else None
    if wav_path and wav_path.exists():
        try:
            with wave.open(str(wav_path), "rb") as handle:
                frames = handle.getnframes()
                rate = handle.getframerate()
                if rate > 0:
                    return frames / rate
        except (wave.Error, OSError):
            pass
    wav_duration_ms = int((turn.metrics or {}).get("wav_duration_ms", 0) or 0)
    return max(wav_duration_ms / 1000.0, 0.0)


def _build_hidden_autoplay_audio_html(payload: bytes) -> str:
    data_url = bytes_to_audio_data_url(payload)
    return f"""
<script>
const host = window.top || window.parent || window;
const enqueue = () => {{
  if (!host.__vvEnqueueLiveAudio) {{
    window.setTimeout(enqueue, 120);
    return;
  }}
  if (host.__vvUnlockAudio) {{
    Promise.resolve(host.__vvUnlockAudio()).finally(() => {{
      window.setTimeout(() => host.__vvEnqueueLiveAudio("{data_url}"), 60);
    }});
    return;
  }}
  host.__vvEnqueueLiveAudio("{data_url}");
}};
enqueue();
</script>
"""


def _build_audio_warmup_html() -> str:
    return """
<script>
const host = window.top || window.parent || window;
const tryWarmup = () => {
  if (!host.__vvUnlockAudio) {
    window.setTimeout(tryWarmup, 80);
    return;
  }
  Promise.resolve(host.__vvUnlockAudio()).catch(() => undefined);
};
tryWarmup();
</script>
"""


def _build_audio_bootstrap_html() -> str:
    return """
<script>
// Clean up legacy scroll-lock patches that may survive across hot-reloads.
try {
  var _par = window.parent;
  if (_par && _par.__vvScrollPatchInstalled) {
    // Restore original WebSocket if it was saved
    if (_par.__vvOrigWebSocket) {
      try { _par.WebSocket = _par.__vvOrigWebSocket; } catch(_e) {}
      delete _par.__vvOrigWebSocket;
    }
    // Restore original scrollTo / scrollBy
    if (_par.__vvOrigScrollTo) {
      try { _par.scrollTo = _par.__vvOrigScrollTo; } catch(_e) {}
      delete _par.__vvOrigScrollTo;
    }
    if (_par.__vvOrigScrollBy) {
      try { _par.scrollBy = _par.__vvOrigScrollBy; } catch(_e) {}
      delete _par.__vvOrigScrollBy;
    }
    delete _par.__vvScrollPatchInstalled;
  }
} catch(_e) {}

const host = window.top || window.parent || window;
if (!host.__vvAudioBootstrapInstalled) {
  host.__vvAudioBootstrapInstalled = true;
  host.__vvLiveAudioQueue = [];
  host.__vvLiveAudioPlaying = false;
  host.__vvLiveAudioUnlocked = false;
  host.__vvLiveAudioElement = host.document.getElementById("vv-live-audio");
  if (!host.__vvLiveAudioElement) {
    host.__vvLiveAudioElement = host.document.createElement("audio");
    host.__vvLiveAudioElement.id = "vv-live-audio";
    host.__vvLiveAudioElement.preload = "auto";
    host.__vvLiveAudioElement.playsInline = true;
    host.__vvLiveAudioElement.autoplay = false;
    host.__vvLiveAudioElement.style.display = "none";
    host.__vvLiveAudioElement.setAttribute("aria-hidden", "true");
    host.document.body.appendChild(host.__vvLiveAudioElement);
  }
  host.__vvUnlockAudio = async () => {
    const audio = host.__vvLiveAudioElement;
    if (!audio) {
      return;
    }
    try {
      audio.muted = true;
      await audio.play().catch(() => undefined);
      audio.pause();
      audio.currentTime = 0;
      audio.muted = false;
      host.__vvLiveAudioUnlocked = true;
    } catch (error) {
    }
  };
  host.__vvDrainLiveAudioQueue = () => {
    const audio = host.__vvLiveAudioElement;
    if (!audio || host.__vvLiveAudioPlaying) {
      return;
    }
    const nextSrc = host.__vvLiveAudioQueue.shift();
    if (!nextSrc) {
      return;
    }
    host.__vvLiveAudioPlaying = true;
    const finish = () => {
      audio.removeEventListener("ended", finish);
      audio.removeEventListener("error", finish);
      host.__vvLiveAudioPlaying = false;
      host.__vvDrainLiveAudioQueue();
    };
    audio.pause();
    audio.currentTime = 0;
    audio.removeAttribute("src");
    audio.src = nextSrc;
    audio.load();
    audio.addEventListener("ended", finish, { once: true });
    audio.addEventListener("error", finish, { once: true });
    const playResult = audio.play();
    if (playResult && typeof playResult.then === "function") {
      playResult.catch(() => {
        host.__vvLiveAudioPlaying = false;
        host.__vvLiveAudioQueue.unshift(nextSrc);
        window.setTimeout(() => {
          Promise.resolve(host.__vvUnlockAudio?.()).finally(() => host.__vvDrainLiveAudioQueue());
        }, 120);
      });
    }
  };
  host.__vvEnqueueLiveAudio = (src) => {
    if (!src) {
      return;
    }
    host.__vvLiveAudioQueue.push(src);
    host.__vvDrainLiveAudioQueue();
  };
  const unlock = () => {
    host.__vvUnlockAudio();
  };
  host.document.addEventListener("pointerdown", unlock, true);
  host.document.addEventListener("keydown", unlock, true);
}
</script>
"""


def _format_turn_timestamp(timestamp: str) -> str:
    try:
        return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).strftime("%H:%M:%S")
    except ValueError:
        return timestamp


def _auto_dialogue_session_id(system: VoiceVoxLMSystem, session_id: str | None) -> str | None:
    if not session_id:
        return None
    session = system.store.load_session(session_id)
    if session.conversation_mode == ConversationMode.AUTO_DIALOGUE:
        return session.session_id
    return None


@st.cache_resource
def _get_system() -> VoiceVoxLMSystem:
    return VoiceVoxLMSystem(AppConfig.load())
