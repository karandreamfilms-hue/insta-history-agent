"""Shared data models passed across research, script, render, and upload stages."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TrendCandidate:
    """A trending news or historical topic discovered by the researcher."""
    topic_id: str
    title: str
    category: str  # "history" | "news" | "news_history"
    summary: str
    source: str
    url: str = ""
    year: str = ""
    score: float = 0.0
    extra_context: list[str] = field(default_factory=list)


@dataclass
class TimelinePoint:
    year: str
    label: str


@dataclass
class ResearchPacket:
    """Complete factual research gathered for one Reel."""
    topic: TrendCandidate
    key_facts: list[str]
    historical_context: str
    news_angle: str
    timeline_points: list[TimelinePoint]
    image_queries: list[str]
    sources: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Scene:
    """One visual beat in the 2D + 2.5D mix Reel."""
    scene_id: int
    scene_type: str  # "hook" | "image" | "timeline" | "fact" | "news_card" | "cta"
    badge: str
    headline: str
    subtext: str
    narration_hindi: str
    caption_hinglish: str
    image_query: str = ""
    stat_value: str = ""
    stat_label: str = ""
    year_tag: str = ""
    timeline_points: list[TimelinePoint] = field(default_factory=list)
    accent: str = "gold"  # "gold" | "crimson" | "cyan"
    camera_motion: str = "zoom_in"  # "zoom_in" | "zoom_out" | "pan_left" | "pan_right" | "tilt_up"
    # Populated during asset generation / TTS:
    image_path: str = ""
    audio_path: str = ""
    duration_sec: float = 5.0
    word_timings: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ReelStoryboard:
    """Full script, visuals, captions, and Instagram post metadata."""
    topic_id: str
    title: str
    category: str
    hook_text: str
    scenes: list[Scene]
    ig_caption: str
    hashtags: list[str]
    sources: list[str]
    generator: str = "template"  # "gemini" | "groq" | "template"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def full_ig_caption(self) -> str:
        tags = " ".join(h if h.startswith("#") else f"#{h}" for h in self.hashtags)
        src_line = ""
        if self.sources:
            src_line = "\n\nSources: " + ", ".join(self.sources[:3])
        return f"{self.ig_caption.strip()}{src_line}\n\n{tags}".strip()


@dataclass
class RenderResult:
    video_path: str
    cover_path: str
    storyboard_path: str
    duration_sec: float
    width: int
    height: int
    fps: int
    file_size_mb: float
