from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from .config import CharacterAvatarLayout
from .models import Character


CHARACTER_COLORS = {
    Character.SHIKOKU_METAN: (225, 190, 235),
    Character.ZUNDAMON: (177, 227, 148),
    Character.KASUKABE_TSUMUGI: (255, 209, 135),
}


def ensure_avatar_assets(root: Path, character: Character, layout: CharacterAvatarLayout) -> Path:
    base_dir = root / "avatar" / character.value
    eyes_dir = base_dir / "eyes"
    mouths_dir = base_dir / "mouths"
    mouths_dir.mkdir(parents=True, exist_ok=True)
    eyes_dir.mkdir(parents=True, exist_ok=True)

    layout_manifest = _layout_manifest(layout)
    manifest_path = base_dir / "layout.json"
    needs_refresh = (not manifest_path.exists()) or (
        json.loads(manifest_path.read_text(encoding="utf-8")) != layout_manifest
    )

    if needs_refresh or not (base_dir / "base.png").exists():
        _create_base_image(base_dir / "base.png", CHARACTER_COLORS[character])
    for name in ["open", "half", "close"]:
        path = eyes_dir / f"{name}.png"
        if needs_refresh or not path.exists():
            _create_eye_image(path, name, layout)
    for name in ["A", "I", "U", "E", "O", "CLOSE"]:
        path = mouths_dir / f"{name}.png"
        if needs_refresh or not path.exists():
            _create_mouth_image(path, name, layout)
    manifest_path.write_text(json.dumps(layout_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return base_dir


def build_avatar_player_html(
    asset_dir: Path,
    wav_bytes: bytes,
    visemes: list[dict[str, Any]],
    blinks: list[dict[str, Any]],
    *,
    enabled: bool,
    lip_sync_enabled: bool,
    blink_enabled: bool,
) -> str:
    cast = [
        {
            "id": "speaker",
            "label": "Latest Turn",
            "accent": "#d26a8c",
            "images": _build_image_map(asset_dir),
        }
    ]
    turns = [
        {
            "speaker": "speaker",
            "text": "Latest turn preview",
            "audio": _bytes_to_audio_data_url(wav_bytes),
            "visemes": visemes,
            "blinks": blinks,
        }
    ]
    return build_session_timeline_player_html(
        cast,
        turns,
        enabled=enabled,
        lip_sync_enabled=lip_sync_enabled,
        blink_enabled=blink_enabled,
        autoplay_on_load=False,
        start_index=0,
        mute_autoplay=False,
    )


def build_session_timeline_player_html(
    cast: list[dict[str, Any]],
    turns: list[dict[str, Any]],
    *,
    enabled: bool,
    lip_sync_enabled: bool,
    blink_enabled: bool,
    autoplay_on_load: bool = False,
    start_index: int = 0,
    mute_autoplay: bool = False,
    show_turn_list: bool = True,
    interactive_turn_list: bool = True,
) -> str:
    if not enabled:
        return "<div style='padding:16px;border:1px solid #d8d8d8;border-radius:16px;'>Avatar disabled</div>"

    template = """
<div class="vv-stage-shell">
  <div class="vv-toolbar">
    <div class="vv-toolbar-left">
      <button id="vv-play-all" class="vv-btn vv-btn-primary">Play Timeline</button>
      <button id="vv-pause" class="vv-btn">Pause</button>
      <button id="vv-prev" class="vv-btn">Prev</button>
      <button id="vv-next" class="vv-btn">Next</button>
    </div>
    <div id="vv-status" class="vv-status">Ready</div>
  </div>
  __TURN_PANEL_HTML__
  <div id="vv-stage" class="vv-stage"></div>
  <audio id="vv-audio" preload="auto" style="display:none"></audio>
</div>
<style>
.vv-stage-shell {
  font-family: "Segoe UI", sans-serif;
  color: #1f2937;
  display: grid;
  grid-template-rows: __STAGE_ROWS__;
  background:
    radial-gradient(circle at top left, rgba(255,255,255,0.95), rgba(248,240,232,0.86)),
    linear-gradient(180deg, #fff8f1 0%, #f4efe7 100%);
  border: 1px solid #ead8c8;
  border-radius: 28px;
  padding: 20px;
  overflow-x: auto;
  overflow-y: hidden;
  overflow-anchor: none;
}
.vv-toolbar {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.vv-toolbar-left {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.vv-btn {
  border: 1px solid #d7c1aa;
  background: rgba(255,255,255,0.82);
  color: #5a3e2c;
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 12px;
  cursor: pointer;
}
.vv-btn-primary {
  background: #5a3e2c;
  color: #fffaf6;
}
.vv-status {
  font-size: 12px;
  color: #7b6354;
}
.vv-turns {
  display: grid;
  gap: 10px;
  height: 250px;
  overflow: auto;
  overscroll-behavior: contain;
  overflow-anchor: none;
  padding-right: 4px;
  margin-bottom: 20px;
}
.vv-turn {
  padding: 12px 14px;
  border-radius: 18px;
  background: rgba(255,255,255,0.72);
  border: 1px solid rgba(90, 62, 44, 0.08);
  font-size: 13px;
  cursor: __TURN_CURSOR__;
}
.vv-turn.active {
  background: rgba(255,255,255,0.84);
  border-color: rgba(90, 62, 44, 0.16);
  box-shadow: none;
}
.vv-turn-label {
  font-weight: 700;
  margin-bottom: 4px;
  color: #5a3e2c;
}
.vv-stage {
  display: grid;
  grid-template-columns: repeat(__CAST_COUNT__, minmax(0, 1fr));
  gap: 18px;
  align-items: end;
  min-width: 0;
  min-width: __STAGE_MIN_WIDTH__px;
}
.vv-card {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  min-height: 620px;
  max-width: 420px;
  width: 100%;
  margin: 0 auto;
  transition: transform 160ms ease, opacity 160ms ease;
  opacity: 0.86;
}
.vv-card.active {
  transform: translateY(-10px) scale(1.02);
  opacity: 1;
}
.vv-bubble {
  position: relative;
  min-height: 120px;
  margin: 0 8px 14px;
  padding: 16px 18px;
  border-radius: 24px 24px 24px 10px;
  background: rgba(255,255,255,0.94);
  border: 1px solid rgba(90, 62, 44, 0.10);
  box-shadow: 0 12px 30px rgba(71, 52, 34, 0.08);
  font-size: 14px;
  line-height: 1.65;
}
.vv-bubble::after {
  content: "";
  position: absolute;
  left: 24px;
  bottom: -10px;
  width: 20px;
  height: 20px;
  background: inherit;
  border-right: 1px solid rgba(90, 62, 44, 0.10);
  border-bottom: 1px solid rgba(90, 62, 44, 0.10);
  transform: rotate(35deg);
  border-radius: 0 0 8px 0;
}
.vv-bubble-empty {
  visibility: hidden;
}
.vv-avatar-wrap {
  position: relative;
  aspect-ratio: 1 / 1;
  width: 100%;
  border-radius: 28px;
  overflow: hidden;
  border: 1px solid rgba(0,0,0,0.06);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.7), 0 20px 36px rgba(71, 52, 34, 0.10);
  background: linear-gradient(180deg, #fffaf0, #efe6db);
}
.vv-avatar-wrap img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.vv-name {
  margin-top: 12px;
  margin-bottom: 4px;
  font-size: 13px;
  font-weight: 700;
  text-align: center;
}
.vv-name span {
  display: inline-block;
  padding: 7px 14px;
  border-radius: 999px;
  background: rgba(255,255,255,0.92);
}
@media (max-width: 900px) {
  .vv-stage-shell {
    grid-template-rows: auto 220px minmax(700px, 1fr);
  }
}
</style>
<script>
const cast = __CAST__;
const turns = __TURNS__;
const lipSyncEnabled = __LIP_SYNC_ENABLED__;
const blinkEnabled = __BLINK_ENABLED__;
const autoplayOnLoad = __AUTOPLAY_ON_LOAD__;
const startIndex = __START_INDEX__;
const muteAutoplay = __MUTE_AUTOPLAY__;
const castCount = __CAST_COUNT__;
const audio = document.getElementById("vv-audio");
const stage = document.getElementById("vv-stage");
const turnsRoot = document.getElementById("vv-turns");
const status = document.getElementById("vv-status");
let currentIndex = 0;
let playAll = false;
const bubbleState = Object.fromEntries(cast.map((member) => [member.id, ""]));
const blinkState = Object.fromEntries(
  cast.map((member) => [
    member.id,
    {
      frame: "OPEN",
      step: 0,
      nextAt: performance.now() + 1200 + Math.random() * 2000,
    },
  ])
);
const blinkSequence = ["HALF", "CLOSE", "HALF", "OPEN"];

function currentFrame(timeline, currentMs, key, defaultValue) {
  for (const item of timeline || []) {
    if (currentMs >= item.start_ms && currentMs < item.end_ms) {
      return item[key];
    }
  }
  return defaultValue;
}

function render() {
  stage.innerHTML = cast.map((member) => `
    <div class="vv-card" id="card-${member.id}">
      <div class="vv-bubble vv-bubble-empty" id="bubble-${member.id}"></div>
      <div class="vv-avatar-wrap" style="background:linear-gradient(180deg, rgba(255,255,255,0.96), ${member.accent}22);">
        <img src="${member.images.base}" alt="" />
        <img id="eyes-${member.id}" src="${member.images.eyes_open}" alt="" />
        <img id="mouth-${member.id}" src="${member.images.mouth_CLOSE}" alt="" />
      </div>
      <div class="vv-name"><span style="border:1px solid ${member.accent}66;color:${member.accent};">${member.label}</span></div>
    </div>
  `).join("");

  if (turnsRoot) {
    turnsRoot.innerHTML = turns.map((turn, index) => {
      const member = cast.find((item) => item.id === turn.speaker);
      return `
        <div class="vv-turn" id="turn-${index}" ${__TURN_ITEM_ATTR__}>
          <div class="vv-turn-label">${index + 1}. ${member ? member.label : turn.speaker}</div>
          <div>${turn.text}</div>
        </div>
      `;
    }).join("");
    turnsRoot.scrollTop = turnsRoot.scrollHeight;
  }
}

function setBubbleText(memberId, text) {
  bubbleState[memberId] = text;
  const bubble = document.getElementById(`bubble-${memberId}`);
  if (!bubble) return;
  bubble.textContent = text || "";
  bubble.classList.toggle("vv-bubble-empty", !(text || "").trim());
}

function hydrateLatestBubbles() {
  turns.forEach((turn) => {
    bubbleState[turn.speaker] = turn.text;
  });
  cast.forEach((member) => setBubbleText(member.id, bubbleState[member.id]));
}

function resetVisualState() {
  cast.forEach((member) => {
    const mouth = document.getElementById(`mouth-${member.id}`);
    const card = document.getElementById(`card-${member.id}`);
    if (mouth) mouth.src = member.images.mouth_CLOSE;
    if (card) card.classList.remove("active");
  });
}

function updateBlinkFrames(now) {
  if (!blinkEnabled) return;
  cast.forEach((member) => {
    const state = blinkState[member.id];
    const eyes = document.getElementById(`eyes-${member.id}`);
    if (!state || !eyes) return;
    if (now >= state.nextAt) {
      if (state.step >= blinkSequence.length) {
        state.step = 0;
        state.frame = "OPEN";
        state.nextAt = now + 1800 + Math.random() * 2600;
      } else {
        state.frame = blinkSequence[state.step];
        state.step += 1;
        state.nextAt = now + 70;
      }
    }
    eyes.src = member.images[`eyes_${state.frame.toLowerCase()}`] || member.images.eyes_open;
  });
}

function applyTimelineFrame(turn, currentMs) {
  const member = cast.find((item) => item.id === turn.speaker);
  if (!member) return;
  const mouth = document.getElementById(`mouth-${member.id}`);
  if (lipSyncEnabled && mouth) {
    mouth.src = member.images[`mouth_${currentFrame(turn.visemes, currentMs, "mouth", "CLOSE")}`] || member.images.mouth_CLOSE;
  }
}

function updateActiveCard(turn) {
  resetVisualState();
  const member = cast.find((item) => item.id === turn.speaker);
  if (!member) return;
  const card = document.getElementById(`card-${member.id}`);
  setBubbleText(member.id, turn.text);
  if (card) card.classList.add("active");
  status.textContent = `${currentIndex + 1} / ${turns.length} : ${member.label}`;
}

function tick() {
  updateBlinkFrames(performance.now());
  const turn = turns[currentIndex];
  if (turn && !audio.paused && !audio.ended) {
    applyTimelineFrame(turn, audio.currentTime * 1000);
  }
  if (!audio.paused && !audio.ended) {
    requestAnimationFrame(tick);
  }
}

function activateTurn(index, autoplay, mutedPlayback = false) {
  if (!turns.length) return;
  currentIndex = Math.max(0, Math.min(index, turns.length - 1));
  const turn = turns[currentIndex];
  updateActiveCard(turn);
  audio.src = turn.audio;
  audio.currentTime = 0;
  audio.muted = mutedPlayback;
  if (autoplay) {
    audio.play().then(() => {
      audio.blur();
    }).catch(() => {
      playAll = false;
      status.textContent = "Press Play Timeline to start replay";
    });
  }
}

window.__vvActivateTurn = activateTurn;
window.__vvReleaseFocus = () => {
  if (document.activeElement && typeof document.activeElement.blur === "function") {
    document.activeElement.blur();
  }
};

document.getElementById("vv-play-all").addEventListener("click", () => {
  if (!turns.length) return;
  playAll = true;
  activateTurn(currentIndex, true, false);
  window.__vvReleaseFocus();
});

document.getElementById("vv-pause").addEventListener("click", () => {
  playAll = false;
  audio.pause();
  window.__vvReleaseFocus();
});

document.getElementById("vv-prev").addEventListener("click", () => {
  playAll = false;
  activateTurn(currentIndex - 1, false, false);
  window.__vvReleaseFocus();
});

document.getElementById("vv-next").addEventListener("click", () => {
  playAll = false;
  activateTurn(currentIndex + 1, false, false);
  window.__vvReleaseFocus();
});

function blinkLoop() {
  updateBlinkFrames(performance.now());
  requestAnimationFrame(blinkLoop);
}

audio.addEventListener("play", () => requestAnimationFrame(tick));
audio.addEventListener("ended", () => {
  if (playAll && currentIndex < turns.length - 1) {
    activateTurn(currentIndex + 1, true, false);
    return;
  }
  playAll = false;
  resetVisualState();
  if (turns[currentIndex]) {
    updateActiveCard(turns[currentIndex]);
  }
});

render();
hydrateLatestBubbles();
if (turns.length) {
  activateTurn(startIndex, autoplayOnLoad, autoplayOnLoad && muteAutoplay);
} else {
  status.textContent = "No turns yet";
}
requestAnimationFrame(blinkLoop);
</script>
"""
    return (
        template.replace("__CAST__", json.dumps(cast, ensure_ascii=False))
        .replace("__TURNS__", json.dumps(turns, ensure_ascii=False))
        .replace("__LIP_SYNC_ENABLED__", str(lip_sync_enabled).lower())
        .replace("__BLINK_ENABLED__", str(blink_enabled).lower())
        .replace("__AUTOPLAY_ON_LOAD__", str(autoplay_on_load).lower())
        .replace("__START_INDEX__", str(start_index))
        .replace("__MUTE_AUTOPLAY__", str(mute_autoplay).lower())
        .replace("__CAST_COUNT__", str(max(len(cast), 1)))
        .replace("__STAGE_MIN_WIDTH__", str(max(len(cast), 1) * 260 + max(len(cast) - 1, 0) * 18))
        .replace(
            "__TURN_PANEL_HTML__",
            "<div id='vv-turns' class='vv-turns'></div>" if show_turn_list else "",
        )
        .replace("__STAGE_ROWS__", "auto 260px minmax(780px, 1fr)" if show_turn_list else "auto minmax(860px, 1fr)")
        .replace(
            "__TURN_ITEM_ATTR__",
            '"onclick=\\"window.__vvActivateTurn(${index}, false); window.__vvReleaseFocus();\\""'
            if interactive_turn_list
            else '""',
        )
        .replace("__TURN_CURSOR__", "pointer" if interactive_turn_list else "default")
    )


def build_session_stage_shell_html(
    cast: list[dict[str, Any]],
    *,
    enabled: bool,
    lip_sync_enabled: bool,
    blink_enabled: bool,
    show_turn_list: bool = True,
) -> str:
    """Persistent stage shell: cast images only, no turn data.
    Receives turn data via 'vv-stage-update' CustomEvent dispatched on window.parent.document.
    The shell HTML is stable across turns so the iframe is never reloaded by Streamlit diffing."""
    if not enabled:
        return "<div style='padding:16px;border:1px solid #d8d8d8;border-radius:16px;'>Avatar disabled</div>"

    cast_count = max(len(cast), 1)
    stage_min_width = cast_count * 260 + max(cast_count - 1, 0) * 18
    stage_rows = "auto 260px minmax(780px, 1fr)" if show_turn_list else "auto minmax(860px, 1fr)"
    turn_panel_html = "<div id='vv-turns' class='vv-turns'></div>" if show_turn_list else ""

    # Reuse the same CSS/HTML as build_session_timeline_player_html; JS is modified to
    # receive updates via CustomEvent instead of having turns baked in.
    shell = f"""
<div class="vv-stage-shell">
  <div class="vv-toolbar">
    <div class="vv-toolbar-left">
      <button id="vv-play-all" class="vv-btn vv-btn-primary">Play Timeline</button>
      <button id="vv-pause" class="vv-btn">Pause</button>
      <button id="vv-prev" class="vv-btn">Prev</button>
      <button id="vv-next" class="vv-btn">Next</button>
    </div>
    <div id="vv-status" class="vv-status">Ready</div>
  </div>
  {turn_panel_html}
  <div id="vv-stage" class="vv-stage"></div>
  <audio id="vv-audio" preload="auto" style="display:none"></audio>
</div>
<style>
.vv-stage-shell {{
  font-family: "Segoe UI", sans-serif;
  color: #1f2937;
  display: grid;
  grid-template-rows: {stage_rows};
  background:
    radial-gradient(circle at top left, rgba(255,255,255,0.95), rgba(248,240,232,0.86)),
    linear-gradient(180deg, #fff8f1 0%, #f4efe7 100%);
  border: 1px solid #ead8c8;
  border-radius: 28px;
  padding: 20px;
  overflow-x: auto;
  overflow-y: hidden;
  overflow-anchor: none;
}}
.vv-toolbar {{
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
}}
.vv-toolbar-left {{
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}}
.vv-btn {{
  border: 1px solid #d7c1aa;
  background: rgba(255,255,255,0.82);
  color: #5a3e2c;
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 12px;
  cursor: pointer;
}}
.vv-btn-primary {{
  background: #5a3e2c;
  color: #fffaf6;
}}
.vv-status {{
  font-size: 12px;
  color: #7b6354;
}}
.vv-turns {{
  display: grid;
  gap: 10px;
  height: 250px;
  overflow: auto;
  overscroll-behavior: contain;
  overflow-anchor: none;
  padding-right: 4px;
  margin-bottom: 20px;
}}
.vv-turn {{
  padding: 12px 14px;
  border-radius: 18px;
  background: rgba(255,255,255,0.72);
  border: 1px solid rgba(90, 62, 44, 0.08);
  font-size: 13px;
  cursor: default;
}}
.vv-turn.active {{
  background: rgba(255,255,255,0.84);
  border-color: rgba(90, 62, 44, 0.16);
  box-shadow: none;
}}
.vv-turn-label {{
  font-weight: 700;
  margin-bottom: 4px;
  color: #5a3e2c;
}}
.vv-stage {{
  display: grid;
  grid-template-columns: repeat({cast_count}, minmax(0, 1fr));
  gap: 18px;
  align-items: end;
  min-width: 0;
  min-width: {stage_min_width}px;
}}
.vv-card {{
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  min-height: 620px;
  max-width: 420px;
  width: 100%;
  margin: 0 auto;
  transition: transform 160ms ease, opacity 160ms ease;
  opacity: 0.86;
}}
.vv-card.active {{
  transform: translateY(-10px) scale(1.02);
  opacity: 1;
}}
.vv-bubble {{
  position: relative;
  min-height: 120px;
  margin: 0 8px 14px;
  padding: 16px 18px;
  border-radius: 24px 24px 24px 10px;
  background: rgba(255,255,255,0.94);
  border: 1px solid rgba(90, 62, 44, 0.10);
  box-shadow: 0 12px 30px rgba(71, 52, 34, 0.08);
  font-size: 14px;
  line-height: 1.65;
}}
.vv-bubble::after {{
  content: "";
  position: absolute;
  left: 24px;
  bottom: -10px;
  width: 20px;
  height: 20px;
  background: inherit;
  border-right: 1px solid rgba(90, 62, 44, 0.10);
  border-bottom: 1px solid rgba(90, 62, 44, 0.10);
  transform: rotate(35deg);
  border-radius: 0 0 8px 0;
}}
.vv-bubble-empty {{
  visibility: hidden;
}}
.vv-avatar-wrap {{
  position: relative;
  aspect-ratio: 1 / 1;
  width: 100%;
  border-radius: 28px;
  overflow: hidden;
  border: 1px solid rgba(0,0,0,0.06);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.7), 0 20px 36px rgba(71, 52, 34, 0.10);
  background: linear-gradient(180deg, #fffaf0, #efe6db);
}}
.vv-avatar-wrap img {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}}
.vv-name {{
  margin-top: 12px;
  margin-bottom: 4px;
  font-size: 13px;
  font-weight: 700;
  text-align: center;
}}
.vv-name span {{
  display: inline-block;
  padding: 7px 14px;
  border-radius: 999px;
  background: rgba(255,255,255,0.92);
}}
@media (max-width: 900px) {{
  .vv-stage-shell {{
    grid-template-rows: auto 220px minmax(700px, 1fr);
  }}
}}
</style>
<script>
const cast = {json.dumps(cast, ensure_ascii=False)};
let turns = [];
const lipSyncEnabled = {str(lip_sync_enabled).lower()};
const blinkEnabled = {str(blink_enabled).lower()};
const castCount = {cast_count};
const audio = document.getElementById("vv-audio");
const stage = document.getElementById("vv-stage");
const turnsRoot = document.getElementById("vv-turns");
const status = document.getElementById("vv-status");
let currentIndex = 0;
let playAll = false;
const bubbleState = Object.fromEntries(cast.map((member) => [member.id, ""]));
const blinkState = Object.fromEntries(
  cast.map((member) => [
    member.id,
    {{
      frame: "OPEN",
      step: 0,
      nextAt: performance.now() + 1200 + Math.random() * 2000,
    }},
  ])
);
const blinkSequence = ["HALF", "CLOSE", "HALF", "OPEN"];

function currentFrame(timeline, currentMs, key, defaultValue) {{
  for (const item of timeline || []) {{
    if (currentMs >= item.start_ms && currentMs < item.end_ms) {{
      return item[key];
    }}
  }}
  return defaultValue;
}}

function render() {{
  stage.innerHTML = cast.map((member) => `
    <div class="vv-card" id="card-${{member.id}}">
      <div class="vv-bubble vv-bubble-empty" id="bubble-${{member.id}}"></div>
      <div class="vv-avatar-wrap" style="background:linear-gradient(180deg, rgba(255,255,255,0.96), ${{member.accent}}22);">
        <img src="${{member.images.base}}" alt="" />
        <img id="eyes-${{member.id}}" src="${{member.images.eyes_open}}" alt="" />
        <img id="mouth-${{member.id}}" src="${{member.images.mouth_CLOSE}}" alt="" />
      </div>
      <div class="vv-name"><span style="border:1px solid ${{member.accent}}66;color:${{member.accent}};">${{member.label}}</span></div>
    </div>
  `).join("");

  if (turnsRoot) {{
    turnsRoot.innerHTML = turns.map((turn, index) => {{
      const member = cast.find((item) => item.id === turn.speaker);
      return `
        <div class="vv-turn" id="turn-${{index}}">
          <div class="vv-turn-label">${{index + 1}}. ${{member ? member.label : turn.speaker}}</div>
          <div>${{turn.text}}</div>
        </div>
      `;
    }}).join("");
    turnsRoot.scrollTop = turnsRoot.scrollHeight;
  }}
}}

function setBubbleText(memberId, text) {{
  bubbleState[memberId] = text;
  const bubble = document.getElementById(`bubble-${{memberId}}`);
  if (!bubble) return;
  bubble.textContent = text || "";
  bubble.classList.toggle("vv-bubble-empty", !(text || "").trim());
}}

function hydrateLatestBubbles() {{
  turns.forEach((turn) => {{ bubbleState[turn.speaker] = turn.text; }});
  cast.forEach((member) => setBubbleText(member.id, bubbleState[member.id]));
}}

function resetVisualState() {{
  cast.forEach((member) => {{
    const mouth = document.getElementById(`mouth-${{member.id}}`);
    const card = document.getElementById(`card-${{member.id}}`);
    if (mouth) mouth.src = member.images.mouth_CLOSE;
    if (card) card.classList.remove("active");
  }});
}}

function updateBlinkFrames(now) {{
  if (!blinkEnabled) return;
  cast.forEach((member) => {{
    const state = blinkState[member.id];
    const eyes = document.getElementById(`eyes-${{member.id}}`);
    if (!state || !eyes) return;
    if (now >= state.nextAt) {{
      if (state.step >= blinkSequence.length) {{
        state.step = 0;
        state.frame = "OPEN";
        state.nextAt = now + 1800 + Math.random() * 2600;
      }} else {{
        state.frame = blinkSequence[state.step];
        state.step += 1;
        state.nextAt = now + 70;
      }}
    }}
    eyes.src = member.images[`eyes_${{state.frame.toLowerCase()}}`] || member.images.eyes_open;
  }});
}}

function applyTimelineFrame(turn, currentMs) {{
  const member = cast.find((item) => item.id === turn.speaker);
  if (!member) return;
  const mouth = document.getElementById(`mouth-${{member.id}}`);
  if (lipSyncEnabled && mouth) {{
    mouth.src = member.images[`mouth_${{currentFrame(turn.visemes, currentMs, "mouth", "CLOSE")}}`] || member.images.mouth_CLOSE;
  }}
}}

function updateActiveCard(turn) {{
  resetVisualState();
  const member = cast.find((item) => item.id === turn.speaker);
  if (!member) return;
  const card = document.getElementById(`card-${{member.id}}`);
  setBubbleText(member.id, turn.text);
  if (card) card.classList.add("active");
  status.textContent = `${{currentIndex + 1}} / ${{turns.length}} : ${{member.label}}`;
}}

function tick() {{
  updateBlinkFrames(performance.now());
  const turn = turns[currentIndex];
  if (turn && !audio.paused && !audio.ended) {{
    applyTimelineFrame(turn, audio.currentTime * 1000);
  }}
  if (!audio.paused && !audio.ended) {{
    requestAnimationFrame(tick);
  }}
}}

function activateTurn(index, autoplay, mutedPlayback) {{
  if (!turns.length) return;
  currentIndex = Math.max(0, Math.min(index, turns.length - 1));
  const turn = turns[currentIndex];
  updateActiveCard(turn);
  audio.src = turn.audio;
  audio.currentTime = 0;
  audio.muted = !!mutedPlayback;
  if (autoplay) {{
    audio.play().then(() => {{ audio.blur(); }}).catch(() => {{
      playAll = false;
      status.textContent = "Press Play Timeline to start replay";
    }});
  }}
}}

function applyUpdate(data) {{
  if (!data || !data.turns) return;
  const wasEmpty = turns.length === 0;
  turns = data.turns;
  // Reset bubbleState so stale text from previous turns (e.g. after Reset) is not shown
  cast.forEach((member) => {{ bubbleState[member.id] = ""; }});
  render();
  hydrateLatestBubbles();
  if (turns.length) {{
    const idx = (data.startIndex != null)
      ? Math.max(0, Math.min(data.startIndex, turns.length - 1))
      : turns.length - 1;
    // Only autoplay when explicitly requested; on manual rerun (no autoplay) preserve position
    if (data.autoplay) {{
      activateTurn(idx, true, false);
    }} else if (wasEmpty) {{
      activateTurn(idx, false, false);
    }} else {{
      // Just update the display to reflect new currentIndex without restarting audio
      currentIndex = Math.max(0, Math.min(idx, turns.length - 1));
      updateActiveCard(turns[currentIndex]);
    }}
  }} else {{
    status.textContent = "No turns yet";
  }}
}}

window.__vvActivateTurn = activateTurn;
window.__vvReleaseFocus = () => {{
  if (document.activeElement && typeof document.activeElement.blur === "function") {{
    document.activeElement.blur();
  }}
}};

document.getElementById("vv-play-all").addEventListener("click", () => {{
  if (!turns.length) return;
  playAll = true;
  activateTurn(currentIndex, true, false);
  window.__vvReleaseFocus();
}});
document.getElementById("vv-pause").addEventListener("click", () => {{
  playAll = false;
  audio.pause();
  window.__vvReleaseFocus();
}});
document.getElementById("vv-prev").addEventListener("click", () => {{
  playAll = false;
  activateTurn(currentIndex - 1, false, false);
  window.__vvReleaseFocus();
}});
document.getElementById("vv-next").addEventListener("click", () => {{
  playAll = false;
  activateTurn(currentIndex + 1, false, false);
  window.__vvReleaseFocus();
}});

function blinkLoop() {{
  updateBlinkFrames(performance.now());
  requestAnimationFrame(blinkLoop);
}}

audio.addEventListener("play", () => requestAnimationFrame(tick));
audio.addEventListener("ended", () => {{
  if (playAll && currentIndex < turns.length - 1) {{
    activateTurn(currentIndex + 1, true, false);
    return;
  }}
  playAll = false;
  resetVisualState();
  if (turns[currentIndex]) updateActiveCard(turns[currentIndex]);
}});

render();
requestAnimationFrame(blinkLoop);

// Receive turn data updates from the injector (height=0) component
try {{
  window.parent.document.addEventListener("vv-stage-update", (e) => {{
    applyUpdate(e.detail);
  }});
  // Apply any update that arrived before this iframe finished loading
  const pending = window.parent.__vvPendingStageUpdate;
  if (pending) applyUpdate(pending);
}} catch(_e) {{}}
</script>
"""
    return shell


def build_stage_update_html(
    turns: list[dict[str, Any]],
    autoplay: bool,
    start_index: int,
) -> str:
    """Lightweight height=0 snippet that pushes turn data to the persistent stage shell iframe."""
    data = json.dumps(
        {"turns": turns, "autoplay": autoplay, "startIndex": start_index},
        ensure_ascii=False,
    )
    return f"""<script>
(function() {{
  var data = {data};
  try {{
    window.parent.__vvPendingStageUpdate = data;
    window.parent.document.dispatchEvent(new CustomEvent("vv-stage-update", {{ detail: data }}));
  }} catch(_e) {{}}
}})();
</script>"""


def build_character_cast_payload(asset_root: Path, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for entry in entries:
        character = entry["character"]
        layout = entry["layout"]
        asset_dir = ensure_avatar_assets(asset_root, character, layout)
        payload.append(
            {
                "id": entry["id"],
                "label": entry["label"],
                "accent": _hex_color(CHARACTER_COLORS[character]),
                "images": _build_image_map(asset_dir),
            }
        )
    return payload


def _build_image_map(asset_dir: Path) -> dict[str, str]:
    return {
        "base": _to_data_url(asset_dir / "base.png"),
        "eyes_open": _to_data_url(asset_dir / "eyes" / "open.png"),
        "eyes_half": _to_data_url(asset_dir / "eyes" / "half.png"),
        "eyes_close": _to_data_url(asset_dir / "eyes" / "close.png"),
        "mouth_A": _to_data_url(asset_dir / "mouths" / "A.png"),
        "mouth_I": _to_data_url(asset_dir / "mouths" / "I.png"),
        "mouth_U": _to_data_url(asset_dir / "mouths" / "U.png"),
        "mouth_E": _to_data_url(asset_dir / "mouths" / "E.png"),
        "mouth_O": _to_data_url(asset_dir / "mouths" / "O.png"),
        "mouth_CLOSE": _to_data_url(asset_dir / "mouths" / "CLOSE.png"),
    }


def build_avatar_preview_data_url(asset_dir: Path) -> str:
    base = Image.open(asset_dir / "base.png").convert("RGBA")
    eyes = Image.open(asset_dir / "eyes" / "open.png").convert("RGBA")
    mouth = Image.open(asset_dir / "mouths" / "A.png").convert("RGBA")
    preview = Image.alpha_composite(base, eyes)
    preview = Image.alpha_composite(preview, mouth)
    return _image_to_data_url(preview)


def _create_base_image(path: Path, color: tuple[int, int, int]) -> None:
    image = Image.new("RGBA", (640, 640), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((30, 30, 610, 610), radius=80, fill=(255, 248, 238, 255))
    draw.ellipse((130, 80, 510, 430), fill=color + (255,))
    draw.rectangle((220, 390, 420, 590), fill=(90, 90, 110, 255))
    draw.ellipse((190, 140, 450, 360), fill=(255, 236, 214, 255))
    image.save(path)


def _create_eye_image(path: Path, eye_name: str, layout: CharacterAvatarLayout) -> None:
    image = Image.new("RGBA", (640, 640), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    left_eye = _box(layout.left_eye)
    right_eye = _box(layout.right_eye)
    if eye_name == "open":
        draw.ellipse(left_eye, fill=(40, 40, 40, 255))
        draw.ellipse(right_eye, fill=(40, 40, 40, 255))
    elif eye_name == "half":
        draw.rounded_rectangle(_half_eye_box(layout.left_eye), radius=5, fill=(40, 40, 40, 255))
        draw.rounded_rectangle(_half_eye_box(layout.right_eye), radius=5, fill=(40, 40, 40, 255))
    else:
        draw.line(_closed_eye_line(layout.left_eye), fill=(40, 40, 40, 255), width=6)
        draw.line(_closed_eye_line(layout.right_eye), fill=(40, 40, 40, 255), width=6)
    image.save(path)


def _create_mouth_image(path: Path, mouth_name: str, layout: CharacterAvatarLayout) -> None:
    image = Image.new("RGBA", (640, 640), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    mouth_box = _box(layout.mouth)
    mouth_line = _closed_mouth_line(layout.mouth)
    if mouth_name == "CLOSE":
        draw.line(mouth_line, fill=(160, 80, 90, 255), width=10)
    elif mouth_name == "I":
        draw.rounded_rectangle(_mouth_i_box(layout.mouth), radius=14, fill=(180, 70, 90, 255))
    elif mouth_name == "U":
        draw.ellipse(_mouth_u_box(layout.mouth), fill=(180, 70, 90, 255))
    elif mouth_name == "O":
        draw.ellipse(mouth_box, fill=(180, 70, 90, 255))
    elif mouth_name == "E":
        draw.rounded_rectangle(_mouth_e_box(layout.mouth), radius=20, fill=(180, 70, 90, 255))
    else:
        draw.ellipse(mouth_box, fill=(180, 70, 90, 255))
    image.save(path)


def _layout_manifest(layout: CharacterAvatarLayout) -> dict[str, Any]:
    return layout.model_dump(mode="json")


def _box(feature) -> tuple[int, int, int, int]:
    return (
        feature.left,
        feature.top,
        feature.left + feature.width,
        feature.top + feature.height,
    )


def _half_eye_box(feature) -> tuple[int, int, int, int]:
    top = feature.top + int(feature.height * 0.33)
    bottom = top + max(8, int(feature.height * 0.34))
    return (feature.left, top, feature.left + feature.width, bottom)


def _closed_eye_line(feature) -> tuple[int, int, int, int]:
    y = feature.top + feature.height // 2
    return (feature.left, y, feature.left + feature.width, y)


def _closed_mouth_line(feature) -> tuple[int, int, int, int]:
    y = feature.top + feature.height // 2
    left = feature.left + int(feature.width * 0.1)
    right = feature.left + int(feature.width * 0.9)
    return (left, y, right, y)


def _mouth_i_box(feature) -> tuple[int, int, int, int]:
    center_x = feature.left + feature.width // 2
    width = max(28, int(feature.width * 0.2))
    return (
        center_x - width // 2,
        feature.top,
        center_x + width // 2,
        feature.top + feature.height,
    )


def _mouth_u_box(feature) -> tuple[int, int, int, int]:
    left = feature.left + int(feature.width * 0.2)
    top = feature.top + int(feature.height * 0.05)
    right = feature.left + int(feature.width * 0.8)
    bottom = feature.top + int(feature.height * 0.65)
    return (left, top, right, bottom)


def _mouth_e_box(feature) -> tuple[int, int, int, int]:
    left = feature.left + int(feature.width * 0.07)
    top = feature.top + int(feature.height * 0.1)
    right = feature.left + int(feature.width * 0.93)
    bottom = feature.top + int(feature.height * 0.6)
    return (left, top, right, bottom)


def _hex_color(color: tuple[int, int, int]) -> str:
    return "#" + "".join(f"{value:02x}" for value in color)


def _to_data_url(path: Path) -> str:
    return f"data:image/png;base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _image_to_data_url(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return f"data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode('ascii')}"


def _bytes_to_audio_data_url(payload: bytes) -> str:
    return f"data:audio/wav;base64,{base64.b64encode(payload).decode('ascii')}"


def image_to_data_url(path: Path) -> str:
    return _to_data_url(path)


def bytes_to_audio_data_url(payload: bytes) -> str:
    return _bytes_to_audio_data_url(payload)
