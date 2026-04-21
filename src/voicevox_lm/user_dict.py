from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import requests
from pydantic import BaseModel, field_validator

WORD_TYPES = ["PROPER_NOUN", "COMMON_NOUN", "VERB", "ADJECTIVE", "SUFFIX"]

WORD_TYPE_LABELS: dict[str, str] = {
    "PROPER_NOUN": "固有名詞",
    "COMMON_NOUN": "普通名詞",
    "VERB": "動詞",
    "ADJECTIVE": "形容詞",
    "SUFFIX": "語尾",
}


class UserDictEntry(BaseModel):
    surface: str
    reading: str
    word_type: str = "PROPER_NOUN"
    accent_type: int = 0
    priority: int = 10
    engine_uuid: str | None = None

    @field_validator("word_type")
    @classmethod
    def validate_word_type(cls, v: str) -> str:
        if v not in WORD_TYPES:
            return "PROPER_NOUN"
        return v

    @field_validator("priority")
    @classmethod
    def clamp_priority(cls, v: int) -> int:
        return max(0, min(10, v))

    @field_validator("accent_type")
    @classmethod
    def clamp_accent(cls, v: int) -> int:
        return max(0, v)


class UserDictManager:
    """Manages the shared user dictionary for Engine and Core backends."""

    def __init__(self, dict_path: Path) -> None:
        self._path = dict_path
        self._entries: list[UserDictEntry] = []
        self._engine_synced: bool = False
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self._entries = [UserDictEntry.model_validate(item) for item in data]
        except Exception:
            self._entries = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(
                [e.model_dump() for e in self._entries],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        self._engine_synced = False

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def entries(self) -> list[UserDictEntry]:
        return list(self._entries)

    def add(self, entry: UserDictEntry) -> None:
        self._entries.append(entry)
        self._save()

    def remove(self, index: int) -> UserDictEntry | None:
        if 0 <= index < len(self._entries):
            removed = self._entries.pop(index)
            self._save()
            return removed
        return None

    def update(self, index: int, entry: UserDictEntry) -> None:
        if 0 <= index < len(self._entries):
            self._entries[index] = entry
            self._save()

    # ------------------------------------------------------------------
    # CSV import / export
    # ------------------------------------------------------------------

    def to_csv(self) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["surface", "reading", "word_type", "accent_type", "priority"])
        for entry in self._entries:
            writer.writerow(
                [
                    entry.surface,
                    entry.reading,
                    entry.word_type,
                    entry.accent_type,
                    entry.priority,
                ]
            )
        return output.getvalue()

    def import_csv(self, csv_text: str) -> tuple[int, list[str]]:
        """Import from CSV text. Returns (count_added, warnings)."""
        warnings: list[str] = []
        new_entries: list[UserDictEntry] = []
        try:
            reader = csv.DictReader(io.StringIO(csv_text))
            for i, row in enumerate(reader):
                surface = (row.get("surface") or "").strip()
                reading = (row.get("reading") or "").strip()
                if not surface or not reading:
                    warnings.append(f"行 {i + 2}: surface または reading が空のためスキップしました")
                    continue
                try:
                    entry = UserDictEntry(
                        surface=surface,
                        reading=reading,
                        word_type=(row.get("word_type") or "PROPER_NOUN").strip(),
                        accent_type=int(row.get("accent_type") or 0),
                        priority=int(row.get("priority") or 10),
                    )
                    new_entries.append(entry)
                except Exception as exc:
                    warnings.append(f"行 {i + 2}: {exc}")
        except Exception as exc:
            return 0, [f"CSV 解析エラー: {exc}"]

        self._entries.extend(new_entries)
        if new_entries:
            self._save()
        return len(new_entries), warnings

    # ------------------------------------------------------------------
    # Engine sync
    # ------------------------------------------------------------------

    def ensure_engine_sync(self, engine_url: str) -> list[str]:
        """Sync to engine only if the local dict has changed since last sync."""
        if self._engine_synced:
            return []
        warnings = self.sync_to_engine(engine_url)
        self._engine_synced = True
        return warnings

    def sync_to_engine(self, engine_url: str) -> list[str]:
        """Force-sync all entries to VOICEVOX Engine. Returns warnings."""
        warnings: list[str] = []
        base = engine_url.rstrip("/")

        try:
            resp = requests.get(f"{base}/user_dict", timeout=10)
            resp.raise_for_status()
            engine_dict: dict[str, Any] = resp.json()
        except Exception as exc:
            return [f"Engine ユーザー辞書の取得に失敗: {exc}"]

        engine_uuids = set(engine_dict.keys())
        changed = False

        for entry in self._entries:
            payload: dict[str, Any] = {
                "surface": entry.surface,
                "pronunciation": entry.reading,
                "accent_type": entry.accent_type,
                "word_type": entry.word_type,
                "priority": entry.priority,
            }

            if entry.engine_uuid and entry.engine_uuid in engine_uuids:
                existing = engine_dict[entry.engine_uuid]
                needs_update = (
                    existing.get("surface") != entry.surface
                    or existing.get("pronunciation") != entry.reading
                    or existing.get("accent_type") != entry.accent_type
                    or existing.get("word_type") != entry.word_type
                    or existing.get("priority") != entry.priority
                )
                if needs_update:
                    try:
                        r = requests.put(
                            f"{base}/user_dict_word/{entry.engine_uuid}",
                            params=payload,
                            timeout=10,
                        )
                        r.raise_for_status()
                        changed = True
                    except Exception as exc:
                        warnings.append(f"'{entry.surface}' の更新に失敗: {exc}")
            else:
                try:
                    r = requests.post(
                        f"{base}/user_dict_word",
                        params=payload,
                        timeout=10,
                    )
                    r.raise_for_status()
                    entry.engine_uuid = r.text.strip().strip('"')
                    changed = True
                except Exception as exc:
                    warnings.append(f"'{entry.surface}' の登録に失敗: {exc}")

        if changed:
            self._save()
            self._engine_synced = True

        return warnings

    def remove_from_engine(self, engine_url: str, uuid: str) -> list[str]:
        """Delete a single word from the Engine by UUID."""
        try:
            r = requests.delete(
                f"{engine_url.rstrip('/')}/user_dict_word/{uuid}",
                timeout=10,
            )
            r.raise_for_status()
            return []
        except Exception as exc:
            return [f"Engine からの削除に失敗 ({uuid}): {exc}"]

    # ------------------------------------------------------------------
    # Core user dict
    # ------------------------------------------------------------------

    def build_core_user_dict(self) -> Any | None:
        """Build a voicevox_core.UserDict from current entries. Returns None if empty or unavailable."""
        if not self._entries:
            return None
        try:
            from voicevox_core import UserDict, UserDictWord, UserDictWordType
        except ImportError:
            return None

        word_type_map: dict[str, Any] = {
            "PROPER_NOUN": UserDictWordType.PROPER_NOUN,
            "COMMON_NOUN": UserDictWordType.COMMON_NOUN,
            "VERB": UserDictWordType.VERB,
            "ADJECTIVE": UserDictWordType.ADJECTIVE,
            "SUFFIX": UserDictWordType.SUFFIX,
        }

        user_dict = UserDict()
        for entry in self._entries:
            try:
                word = UserDictWord(
                    surface=entry.surface,
                    pronunciation=entry.reading,
                    accent_type=entry.accent_type,
                    word_type=word_type_map.get(entry.word_type, UserDictWordType.PROPER_NOUN),
                    priority=entry.priority,
                )
                user_dict.add_word(word)
            except Exception:
                pass
        return user_dict
