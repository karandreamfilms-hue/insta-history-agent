"""Central configuration loaded from environment variables and defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

OUTPUT_DIR = BASE_DIR / "output"
STATE_DIR = BASE_DIR / "state"
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
POSTED_TOPICS_FILE = STATE_DIR / "posted_topics.json"

for _d in (OUTPUT_DIR, STATE_DIR, ASSETS_DIR, FONTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ThemePalette:
    """Dark editorial history + breaking news palette tailored for Reels."""
    bg_deep: tuple[int, int, int] = (10, 12, 20)
    bg_mid: tuple[int, int, int] = (22, 26, 40)
    card_bg: tuple[int, int, int, int] = (18, 22, 34, 225)
    gold: tuple[int, int, int] = (245, 190, 65)
    crimson: tuple[int, int, int] = (228, 62, 62)
    cyan: tuple[int, int, int] = (72, 202, 228)
    cream: tuple[int, int, int] = (248, 244, 232)
    muted: tuple[int, int, int] = (176, 184, 200)
    caption_bg: tuple[int, int, int, int] = (8, 10, 18, 205)


@dataclass
class AgentConfig:
    channel_name: str = field(default_factory=lambda: os.getenv("CHANNEL_NAME", "ItihasXNews"))
    channel_handle: str = field(default_factory=lambda: os.getenv("CHANNEL_HANDLE", "@itihasxnews"))
    default_mode: str = field(default_factory=lambda: os.getenv("DEFAULT_MODE", "mix"))
    language_region: str = field(default_factory=lambda: os.getenv("LANGUAGE_REGION", "IN"))

    # Voiceover
    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", "hi-IN-MadhurNeural"))
    tts_rate: str = field(default_factory=lambda: os.getenv("TTS_RATE", "+6%"))
    tts_pitch: str = field(default_factory=lambda: os.getenv("TTS_PITCH", "+0Hz"))

    # Video
    video_width: int = field(default_factory=lambda: int(os.getenv("VIDEO_WIDTH", "1080")))
    video_height: int = field(default_factory=lambda: int(os.getenv("VIDEO_HEIGHT", "1920")))
    video_fps: int = field(default_factory=lambda: int(os.getenv("VIDEO_FPS", "30")))
    enable_ai_images: bool = field(default_factory=lambda: _env_bool("ENABLE_AI_IMAGES", False))
    bg_music_volume: float = field(default_factory=lambda: float(os.getenv("BG_MUSIC_VOLUME", "0.14")))

    # LLMs (Free Tiers)
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip())

    # Cloudinary Free Tier
    cloudinary_cloud_name: str = field(default_factory=lambda: os.getenv("CLOUDINARY_CLOUD_NAME", "").strip())
    cloudinary_api_key: str = field(default_factory=lambda: os.getenv("CLOUDINARY_API_KEY", "").strip())
    cloudinary_api_secret: str = field(default_factory=lambda: os.getenv("CLOUDINARY_API_SECRET", "").strip())
    cloudinary_delete_after_publish: bool = field(
        default_factory=lambda: _env_bool("CLOUDINARY_DELETE_AFTER_PUBLISH", True)
    )

    # Meta Instagram Graph API
    ig_user_id: str = field(default_factory=lambda: os.getenv("IG_USER_ID", "").strip())
    ig_access_token: str = field(default_factory=lambda: os.getenv("IG_ACCESS_TOKEN", "").strip())
    graph_api_version: str = field(default_factory=lambda: os.getenv("GRAPH_API_VERSION", "v22.0").strip())

    # Automation
    auto_upload: bool = field(default_factory=lambda: _env_bool("AUTO_UPLOAD", False))
    max_posted_history: int = field(default_factory=lambda: int(os.getenv("MAX_POSTED_HISTORY", "200")))

    theme: ThemePalette = field(default_factory=ThemePalette)

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def has_groq(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def has_cloudinary(self) -> bool:
        return bool(self.cloudinary_cloud_name and self.cloudinary_api_key and self.cloudinary_api_secret)

    @property
    def has_instagram(self) -> bool:
        return bool(self.ig_user_id and self.ig_access_token)


USER_AGENT = (
    "ItihasXNewsAgent/1.0 (Free Educational History & News Explainer Bot; "
    "https://github.com/example/insta-history-agent)"
)
