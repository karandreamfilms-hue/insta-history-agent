"""Step 3b: Free Hindi neural voiceover (edge-tts) + Hinglish caption timing.

Uses Microsoft Edge Neural TTS (100% FREE, no API key required):
- hi-IN-MadhurNeural (Hindi male, documentary/explainer tone)
- hi-IN-SwaraNeural  (Hindi female, crisp explainer tone)
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from agent.models import ReelStoryboard, Scene
from config import AgentConfig


def probe_audio_duration(audio_path: Path) -> float:
    """Measure exact audio duration in seconds via ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(audio_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        return max(1.5, float(data["format"]["duration"]))
    except Exception:
        return 5.0


def build_hinglish_word_timings(caption_text: str, start_sec: float, end_sec: float) -> list[dict[str, Any]]:
    """Distribute Roman Hinglish words across the spoken Hindi window for crisp highlights."""
    words = [w for w in caption_text.split() if w.strip()]
    if not words:
        return []
    span = max(0.5, end_sec - start_sec)
    # Weight word durations lightly by character count (longer words take slightly longer to speak)
    weights = [max(2.0, float(len(w.strip(".,!?:;\"'")))) for w in words]
    total_w = sum(weights)
    timings: list[dict[str, Any]] = []
    cursor = start_sec
    for word, w in zip(words, weights):
        dur = span * (w / total_w)
        timings.append({
            "word": word,
            "start": round(cursor, 3),
            "end": round(cursor + dur, 3),
        })
        cursor += dur
    return timings


async def _synthesize_edge_tts(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_path: Path,
) -> tuple[float, float]:
    """Generate MP3 via edge-tts and return (speech_start, speech_end) bounds."""
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    first_start: float | None = None
    last_end: float | None = None

    with out_path.open("wb") as f:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype in {"WordBoundary", "SentenceBoundary"}:
                offset_s = chunk.get("offset", 0) / 10_000_000.0
                dur_s = chunk.get("duration", 0) / 10_000_000.0
                if first_start is None or offset_s < first_start:
                    first_start = offset_s
                end_s = offset_s + dur_s
                if last_end is None or end_s > last_end:
                    last_end = end_s

    total = probe_audio_duration(out_path)
    return (first_start if first_start is not None else 0.08, min(total, last_end) if last_end else max(0.5, total - 0.12))


def _create_fallback_audio(out_path: Path, duration: float) -> None:
    """Create a silent MP3 fallback so offline rendering tests still succeed."""
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
        "-t", f"{duration:.2f}", "-q:a", "9", "-acodec", "libmp3lame", str(out_path),
    ]
    subprocess.run(cmd, capture_output=True, check=True)


class HindiVoiceover:
    """Synthesizes Hindi narration per scene and attaches Hinglish caption timings."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def generate_for_storyboard(self, storyboard: ReelStoryboard, work_dir: Path) -> ReelStoryboard:
        audio_dir = work_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        used_fallback = False

        for scene in storyboard.scenes:
            out_path = audio_dir / f"scene_{scene.scene_id:02d}.mp3"
            spoken = scene.narration_hindi.strip() or scene.caption_hinglish.strip() or scene.headline
            caption = scene.caption_hinglish.strip() or scene.headline

            try:
                s_start, s_end = asyncio.run(
                    _synthesize_edge_tts(
                        text=spoken,
                        voice=self.config.tts_voice,
                        rate=self.config.tts_rate,
                        pitch=self.config.tts_pitch,
                        out_path=out_path,
                    )
                )
                duration = probe_audio_duration(out_path)
            except Exception as exc:
                if not used_fallback:
                    print(f"[voiceover] edge-tts unavailable ({exc}); using timed silent fallback for offline test.")
                    used_fallback = True
                # Estimate natural Hindi reading speed (~2.4 words/sec)
                est_words = max(8, len(caption.split()))
                duration = round(max(4.0, min(8.5, est_words / 2.4 + 0.8)), 2)
                _create_fallback_audio(out_path, duration)
                s_start, s_end = 0.15, duration - 0.25

            # Add slight visual breathing tail (0.35s) between beats
            scene.audio_path = str(out_path)
            scene.duration_sec = round(duration + 0.35, 3)
            scene.word_timings = build_hinglish_word_timings(caption, s_start, max(s_start + 0.6, s_end))

        return storyboard
