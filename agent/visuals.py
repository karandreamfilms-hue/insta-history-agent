"""Step 3a: Free archival/news visual fetcher (Wikimedia Commons + optional Pollinations AI).

Zero paid APIs or API keys required:
- Wikipedia PageImages API
- Wikimedia Commons free public-domain / CC search
- Optional Pollinations.ai free image generation (if ENABLE_AI_IMAGES=true)
- Procedural 2D editorial backdrop fallback (always guaranteed to look crisp)
"""

from __future__ import annotations

import io
import math
import urllib.parse
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from agent.models import ReelStoryboard, Scene
from config import USER_AGENT, AgentConfig


def _make_procedural_backdrop(
    width: int,
    height: int,
    seed: int,
    accent: tuple[int, int, int],
    out_path: Path,
) -> Path:
    """Create a sleek dark 2D/2.5D editorial illustration backdrop with perspective grid & globe arcs."""
    rng = np.random.default_rng(seed)
    y_grid = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    x_grid = np.linspace(0, 1, width, dtype=np.float32)[None, :]

    # Deep radial cinematic gradient
    dx = (x_grid - 0.5) * 1.4
    dy = (y_grid - 0.38) * 1.2
    dist = np.sqrt(dx * dx + dy * dy)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2.2

    r = np.clip(12 + glow * accent[0] * 0.28 + rng.normal(0, 2.2, (height, width)), 0, 255)
    g = np.clip(15 + glow * accent[1] * 0.24 + rng.normal(0, 2.2, (height, width)), 0, 255)
    b = np.clip(26 + glow * accent[2] * 0.30 + rng.normal(0, 2.5, (height, width)), 0, 255)

    arr = np.stack([r, g, b], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle 2.5D horizon perspective grid
    horizon_y = int(height * 0.58)
    grid_col = (*accent, 34)
    for i in range(-10, 11):
        bx = int(width * 0.5 + i * width * 0.14)
        draw.line([(width // 2, horizon_y - 120), (bx, height)], fill=grid_col, width=2)
    for j in range(1, 10):
        t = (j / 10) ** 1.65
        yy = int(horizon_y + t * (height - horizon_y))
        draw.line([(0, yy), (width, yy)], fill=grid_col, width=2)

    # Wireframe globe / astrolabe arcs in upper center (history + global news vibe)
    cx, cy = width // 2, int(height * 0.36)
    rad = int(min(width, height) * 0.34)
    for scale in (1.0, 0.82, 0.58):
        rr = int(rad * scale)
        draw.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(*accent, 42), width=2)
    for angle in range(0, 180, 30):
        dx_e = int(rad * abs(math.cos(math.radians(angle))))
        if dx_e > 12:
            draw.ellipse((cx - dx_e, cy - rad, cx + dx_e, cy + rad), outline=(248, 244, 232, 22), width=1)
    for lat in (-0.55, -0.22, 0.18, 0.52):
        ly = int(cy + rad * lat)
        half = int(rad * math.sqrt(max(0.0, 1.0 - lat * lat)))
        draw.line([(cx - half, ly), (cx + half, ly)], fill=(248, 244, 232, 20), width=1)

    # Soft vignette bokeh rings
    for _ in range(14):
        px = int(rng.integers(40, width - 40))
        py = int(rng.integers(60, height - 100))
        pr = int(rng.integers(6, 26))
        alpha = int(rng.integers(14, 40))
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(*accent, alpha))

    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=1.0))
    combined = Image.alpha_composite(img, overlay).convert("RGB")
    combined.save(out_path, quality=92)
    return out_path


class VisualAssetFetcher:
    """Downloads free archival/news photos or generates clean procedural visuals."""

    def __init__(self, config: AgentConfig, timeout: int = 12) -> None:
        self.config = config
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._used_urls: set[str] = set()

    def _accent_rgb(self, name: str) -> tuple[int, int, int]:
        theme = self.config.theme
        return {
            "gold": theme.gold,
            "crimson": theme.crimson,
            "cyan": theme.cyan,
        }.get(name, theme.gold)

    def _search_wikimedia_image(self, query: str) -> str | None:
        if not query:
            return None
        # 1) Try Wikipedia page thumbnail first (high relevance for history/news topics)
        try:
            resp = self.session.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrlimit": 4,
                    "prop": "pageimages",
                    "piprop": "original|thumbnail",
                    "pithumbsize": 1200,
                    "format": "json",
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                img_url = (
                    page.get("thumbnail", {}).get("source")
                    or page.get("original", {}).get("source")
                )
                if not img_url or img_url in self._used_urls:
                    continue
                path_low = urllib.parse.urlparse(img_url).path.lower()
                if any(bad in path_low for bad in ("logo", "icon", "flag", "emblem", ".svg")):
                    continue
                if any(path_low.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
                    return img_url
        except Exception:
            pass

        # 2) Try Wikimedia Commons file search
        try:
            resp = self.session.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrsearch": query,
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 1200,
                    "format": "json",
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                info = (page.get("imageinfo") or [{}])[0]
                mime = info.get("mime", "")
                if mime not in {"image/jpeg", "image/webp"}:
                    continue
                if info.get("width", 0) < 420 or info.get("height", 0) < 300:
                    continue
                url = info.get("thumburl") or info.get("url")
                title_low = (page.get("title", "") + " " + (url or "")).lower()
                if any(bad in title_low for bad in ("logo", "icon", "flag", "diagram", "schematic", "chart", "coat_of_arms")):
                    continue
                if url and url not in self._used_urls:
                    return url
        except Exception:
            pass
        return None

    def _download_and_normalize(self, url: str, out_path: Path) -> bool:
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            img = Image.open(io.BytesIO(resp.content)).convert("RGB")
            # Reject tiny or extreme aspect-ratio banners
            w, h = img.size
            if w < 360 or h < 260 or (w / max(h, 1)) > 3.2 or (h / max(w, 1)) > 3.2:
                return False
            # Reject stark white-background diagrams/schematics (keep moody editorial photos!)
            gray = np.asarray(img.convert("L"), dtype=np.float32)
            white_ratio = float(np.mean(gray > 238))
            if white_ratio > 0.42:
                return False
            # Cap max dimension for fast rendering
            img.thumbnail((1440, 1440), Image.Resampling.LANCZOS)
            img.save(out_path, quality=92)
            self._used_urls.add(url)
            return True
        except Exception:
            return False

    def _fetch_pollinations_ai(self, query: str, out_path: Path, seed: int) -> bool:
        prompt = (
            f"cinematic 2D and 3D mix editorial documentary illustration of {query}, "
            "dramatic golden rim lighting, dark navy background, ultra detailed, no text, no watermark"
        )
        encoded = urllib.parse.quote(prompt)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=900&height=1200&seed={seed}&nologo=true"
        return self._download_and_normalize(url, out_path)

    def fetch_for_storyboard(self, storyboard: ReelStoryboard, work_dir: Path) -> ReelStoryboard:
        img_dir = work_dir / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        self._used_urls.clear()

        for scene in storyboard.scenes:
            out_path = img_dir / f"scene_{scene.scene_id:02d}.jpg"
            saved = False

            # Photo-heavy scenes try Wikimedia first (and optionally Pollinations AI)
            if scene.scene_type in {"hook", "image", "news_card"} and scene.image_query:
                if self.config.enable_ai_images:
                    saved = self._fetch_pollinations_ai(scene.image_query, out_path, seed=scene.scene_id * 137)
                if not saved:
                    img_url = self._search_wikimedia_image(scene.image_query)
                    if img_url:
                        saved = self._download_and_normalize(img_url, out_path)

            if not saved:
                _make_procedural_backdrop(
                    width=1080,
                    height=1350,
                    seed=1000 + scene.scene_id * 73,
                    accent=self._accent_rgb(scene.accent),
                    out_path=out_path,
                )

            scene.image_path = str(out_path)

        return storyboard
