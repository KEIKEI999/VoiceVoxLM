from __future__ import annotations

import json
import os
import stat
import shutil
import time
from pathlib import Path

from .config import AppConfig
from .models import (
    Character,
    ConversationMode,
    LlmProviderKind,
    SessionRecord,
    TurnRecord,
    TtsBackendKind,
    now_iso,
)


class SessionStore:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.root = config.output_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def list_sessions(self) -> list[SessionRecord]:
        sessions: list[SessionRecord] = []
        for path in sorted(self.root.glob("session_*")):
            session_file = path / "session.json"
            if not session_file.exists():
                continue
            sessions.append(SessionRecord.model_validate_json(session_file.read_text(encoding="utf-8")))
        sessions.sort(key=lambda item: item.updated_at, reverse=True)
        return sessions

    def create_session(
        self,
        *,
        title: str,
        conversation_mode: ConversationMode,
        character_set: list[Character],
        llm_provider: LlmProviderKind,
        tts_backend: TtsBackendKind,
    ) -> SessionRecord:
        session_id = self._next_session_id()
        now = now_iso()
        session = SessionRecord(
            session_id=session_id,
            title=title,
            conversation_mode=conversation_mode,
            character_set=character_set,
            llm_provider=llm_provider,
            tts_backend=tts_backend,
            created_at=now,
            updated_at=now,
            summary="",
            turns=[],
        )
        self.save_session(session)
        return session

    def load_session(self, session_id: str) -> SessionRecord:
        session_file = self.root / session_id / "session.json"
        return SessionRecord.model_validate_json(session_file.read_text(encoding="utf-8"))

    def save_session(self, session: SessionRecord) -> None:
        session_dir = self.root / session.session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / "turns").mkdir(exist_ok=True)
        session.updated_at = now_iso()
        self._write_json(session_dir / "session.json", session.model_dump(mode="json"))
        self._write_json(session_dir / "summary.json", {"summary": session.summary, "final_summary": session.final_summary})

    def append_turn(self, session: SessionRecord, turn: TurnRecord) -> None:
        session.turns.append(turn)
        session.summary = self._build_summary(session)
        self.save_session(session)

    def turn_dir(self, session_id: str, turn_number: int) -> Path:
        path = self.root / session_id / "turns" / f"{turn_number:04d}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def rename_session(self, session_id: str, title: str) -> SessionRecord:
        session = self.load_session(session_id)
        session.title = title.strip() or session.title
        self.save_session(session)
        return session

    def delete_session(self, session_id: str) -> None:
        target = self.root / session_id
        if target.exists():
            self._remove_tree_best_effort(target)

    def reset_session(self, session_id: str) -> SessionRecord:
        session = self.load_session(session_id)
        turns_dir = self.root / session_id / "turns"
        self._reset_turn_storage(session_id, turns_dir)
        session.turns = []
        session.summary = ""
        session.final_summary = ""
        self.save_session(session)
        return session

    def duplicate_session(self, session_id: str) -> SessionRecord:
        source = self.load_session(session_id)
        duplicate = source.model_copy(deep=True)
        duplicate.session_id = self._next_session_id()
        duplicate.title = f"{source.title} (copy)"
        duplicate.created_at = now_iso()
        duplicate.updated_at = duplicate.created_at

        source_dir = self.root / source.session_id
        duplicate_dir = self.root / duplicate.session_id
        shutil.copytree(source_dir, duplicate_dir)

        for index, turn in enumerate(duplicate.turns, start=1):
            turn.save_dir = str(self.turn_dir(duplicate.session_id, index))
        self.save_session(duplicate)
        return duplicate

    def write_turn_artifact(self, turn_dir: Path, name: str, content) -> Path:
        path = turn_dir / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        elif isinstance(content, (dict, list)):
            path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def _next_session_id(self) -> str:
        existing = sorted(self.root.glob("session_*"))
        index = len(existing) + 1
        while (self.root / f"session_{index:03d}").exists():
            index += 1
        return f"session_{index:03d}"

    def _build_summary(self, session: SessionRecord) -> str:
        recent = self.config.conversation.recent_turns_for_context
        old_turns = session.turns[:-recent] if len(session.turns) > recent else []
        if not old_turns:
            return session.summary
        summary_lines = [
            f"{turn.speaker}: {turn.assistant_spoken_text or turn.user_text}"
            for turn in old_turns[-6:]
            if (turn.assistant_spoken_text or turn.user_text)
        ]
        return "\n".join(summary_lines)

    def _write_json(self, path: Path, payload: dict) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _reset_turn_storage(self, session_id: str, turns_dir: Path) -> None:
        if not turns_dir.exists():
            turns_dir.mkdir(parents=True, exist_ok=True)
            return

        archived_dir = self._archive_turns_dir(session_id, turns_dir)
        if archived_dir is not None:
            turns_dir.mkdir(parents=True, exist_ok=True)
            self._remove_tree_best_effort(archived_dir)
            return

        self._remove_tree_best_effort(turns_dir)
        turns_dir.mkdir(parents=True, exist_ok=True)

    def _archive_turns_dir(self, session_id: str, turns_dir: Path) -> Path | None:
        archive_root = self.root / "_trash" / session_id
        archive_root.mkdir(parents=True, exist_ok=True)
        archived_dir = archive_root / f"turns_{int(time.time() * 1000)}"
        try:
            return turns_dir.replace(archived_dir)
        except OSError:
            return None

    def _remove_tree_best_effort(self, path: Path) -> bool:
        if not path.exists():
            return True
        for attempt in range(3):
            try:
                shutil.rmtree(path, onexc=self._retry_remove_with_write_access)
                return True
            except FileNotFoundError:
                return True
            except OSError:
                time.sleep(0.15 * (attempt + 1))
        return False

    def _retry_remove_with_write_access(
        self,
        func,
        path: str,
        excinfo: tuple[type[BaseException], BaseException, object],
    ) -> None:
        del excinfo
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        func(path)
