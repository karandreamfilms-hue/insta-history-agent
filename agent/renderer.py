"""Step 4: 2D + 2.5D Mix Instagram Reel renderer (1080x1920, 30fps, H.264/AAC).

Streams Pillow/NumPy composited frames directly into FFmpeg (fast, zero temp-PNG bloat):
- Smooth 2.5D Ken Burns zoom/pan on archival/news images
- Floating dust particles & subtle cinematic lighting sweeps
- Distinct animated 2D card layouts: hook, news_card, image, timeline, fact, cta
- Word-by-word highlighted Roman Hinglish Reels-style captions
- Copyright-free background score mixed under crisp Hindi voiceover
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from agent.models import ReelStoryboard, RenderResult, Scene
from agent.music import generate_background_score
from config import AgentConfig


# ---------------------------------------------------------------------------
# Font discovery (uses crisp bold Latin fonts for Hinglish & display text)
# ---------------------------------------------------------------------------

FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

FONT_CANDIDATES_REG = [
    "/usr/share/fonts/truetype/lato/Lato-Semibold.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Medium.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REG
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _fit_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Scale and center-crop an image to completely cover (target_w, target_h)."""
    sw, sh = img.size
    scale = max(target_w / max(sw, 1), target_h / max(sh, 1))
    nw, nh = int(math.ceil(sw * scale)), int(math.ceil(sh * scale))
    resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _ken_burns_crop(img: Image.Image, out_w: int, out_h: int, progress: float, motion: str) -> Image.Image:
    """Apply smooth 2.5D Ken Burns zoom/pan across the source image."""
    p = _ease_in_out(progress)
    sw, sh = img.size

    if motion == "zoom_out":
        zoom = 1.18 - 0.14 * p
        cx, cy = 0.5, 0.5
    elif motion == "pan_left":
        zoom = 1.16
        cx, cy = 0.56 - 0.12 * p, 0.5
    elif motion == "pan_right":
        zoom = 1.16
        cx, cy = 0.44 + 0.12 * p, 0.5
    elif motion == "tilt_up":
        zoom = 1.16
        cx, cy = 0.5, 0.56 - 0.12 * p
    else:  # zoom_in
        zoom = 1.03 + 0.15 * p
        cx, cy = 0.5, 0.48 - 0.03 * p

    target_aspect = out_w / out_h
    if sw / max(sh, 1) > target_aspect:
        base_h = sh
        base_w = sh * target_aspect
    else:
        base_w = sw
        base_h = sw / target_aspect

    crop_w = base_w / zoom
    crop_h = base_h / zoom
    left = max(0.0, min(sw - crop_w, cx * sw - crop_w / 2.0))
    top = max(0.0, min(sh - crop_h, cy * sh - crop_h / 2.0))

    box = (int(left), int(top), int(left + crop_w), int(top + crop_h))
    return img.crop(box).resize((out_w, out_h), Image.Resampling.BILINEAR)


def _rounded_mask(w: int, h: int, radius: int) -> Image.Image:
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, w, h), radius=radius, fill=255)
    return mask


class ReelRenderer:
    """Renders a complete 1080x1920 2D + 2.5D mix Reel video with Hinglish captions."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.w = config.video_width
        self.h = config.video_height
        self.fps = config.video_fps
        self.theme = config.theme

        # Preload fonts at clean proportional sizes for 1080x1920
        sx = self.w / 1080.0
        self.f_badge = _load_font(max(18, int(28 * sx)), bold=True)
        self.f_brand = _load_font(max(16, int(26 * sx)), bold=True)
        self.f_headline_xl = _load_font(max(36, int(76 * sx)), bold=True)
        self.f_headline = _load_font(max(28, int(58 * sx)), bold=True)
        self.f_sub = _load_font(max(18, int(33 * sx)), bold=False)
        self.f_year_big = _load_font(max(44, int(118 * sx)), bold=True)
        self.f_stat = _load_font(max(44, int(108 * sx)), bold=True)
        self.f_tl_year = _load_font(max(22, int(40 * sx)), bold=True)
        self.f_tl_lbl = _load_font(max(18, int(30 * sx)), bold=False)
        self.f_caption = _load_font(max(24, int(46 * sx)), bold=True)
        self.f_cta = _load_font(max(22, int(40 * sx)), bold=True)

        # Deterministic floating particle seeds
        rng = np.random.default_rng(2026)
        self.particles = [
            {
                "x": float(rng.uniform(0.05, 0.95)),
                "y": float(rng.uniform(0.0, 1.0)),
                "speed": float(rng.uniform(0.015, 0.045)),
                "r": int(rng.integers(2, 6)),
                "alpha": int(rng.integers(45, 130)),
            }
            for _ in range(28)
        ]

        # Reusable vignette overlay & per-box caches (massive speedup!)
        self._vignette = self._build_vignette()
        self._mask_cache: dict[tuple[int, int, int], Image.Image] = {}
        self._shadow_cache: dict[tuple[int, int, int], Image.Image] = {}

    def _accent(self, name: str) -> tuple[int, int, int]:
        return {
            "gold": self.theme.gold,
            "crimson": self.theme.crimson,
            "cyan": self.theme.cyan,
        }.get(name, self.theme.gold)

    def _build_vignette(self) -> Image.Image:
        yy, xx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
        nx = (xx - self.w * 0.5) / (self.w * 0.55)
        ny = (yy - self.h * 0.48) / (self.h * 0.62)
        dist = np.sqrt(nx * nx + ny * ny)
        alpha = np.clip((dist - 0.35) * 180.0, 0, 185).astype(np.uint8)
        rgba = np.zeros((self.h, self.w, 4), dtype=np.uint8)
        rgba[..., 0] = 6
        rgba[..., 1] = 8
        rgba[..., 2] = 14
        rgba[..., 3] = alpha
        return Image.fromarray(rgba, mode="RGBA")

    def _prepare_bg(self, img_path: str) -> Image.Image:
        try:
            src = Image.open(img_path).convert("RGB")
        except Exception:
            src = Image.new("RGB", (self.w, self.h), self.theme.bg_deep)
        bg = _fit_cover(src, self.w, self.h)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=22))
        bg = ImageEnhance.Brightness(bg).enhance(0.28)
        bg = ImageEnhance.Color(bg).enhance(0.7)
        bg_rgba = bg.convert("RGBA")
        bg_rgba.alpha_composite(self._vignette)
        return bg_rgba

    def _draw_particles(self, draw: ImageDraw.ImageDraw, global_t: float, accent: tuple[int, int, int]) -> None:
        for p in self.particles:
            px = int((p["x"] + 0.015 * math.sin(global_t * 0.9 + p["y"] * 12)) * self.w)
            py = int(((p["y"] - global_t * p["speed"]) % 1.0) * self.h)
            r = p["r"]
            col = (*accent, p["alpha"]) if r >= 4 else (248, 244, 232, p["alpha"] // 2)
            draw.ellipse((px - r, py - r, px + r, py + r), fill=col)

    def _draw_chrome(
        self,
        draw: ImageDraw.ImageDraw,
        scene: Scene,
        global_progress: float,
        accent: tuple[int, int, int],
        scene_t: float,
    ) -> None:
        # Thin top glowing progress bar
        bar_h = max(6, int(self.h * 0.0055))
        draw.rectangle((0, 0, self.w, bar_h), fill=(255, 255, 255, 40))
        fill_w = int(self.w * max(0.0, min(1.0, global_progress)))
        draw.rectangle((0, 0, fill_w, bar_h), fill=(*accent, 255))

        # Top-left channel pill
        margin_x = int(self.w * 0.055)
        top_y = int(self.h * 0.045)
        ch_text = self.config.channel_name.upper()
        bbox = draw.textbbox((0, 0), ch_text, font=self.f_brand)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.rounded_rectangle(
            (margin_x, top_y, margin_x + tw + 46, top_y + th + 24),
            radius=28,
            fill=(12, 16, 28, 200),
            outline=(*accent, 140),
            width=2,
        )
        # Pulsing live dot
        dot_r = 6
        pulse = 1.0 if int(scene_t * 3) % 2 == 0 else 0.45
        dot_col = (*self.theme.crimson, int(255 * pulse))
        cx = margin_x + 20
        cy = top_y + (th + 24) // 2
        draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=dot_col)
        draw.text((margin_x + 34, top_y + 10), ch_text, font=self.f_brand, fill=(*self.theme.cream, 240))

        # Top-right year pill if present
        if scene.year_tag:
            yt = scene.year_tag.upper()
            ybox = draw.textbbox((0, 0), yt, font=self.f_brand)
            yw, yh = ybox[2] - ybox[0], ybox[3] - ybox[1]
            rx = self.w - margin_x
            draw.rounded_rectangle(
                (rx - yw - 36, top_y, rx, top_y + yh + 24),
                radius=28,
                fill=(*accent, 235),
            )
            draw.text((rx - yw - 18, top_y + 10), yt, font=self.f_brand, fill=(10, 12, 20, 255))

    def _draw_badge(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        x: int,
        y: int,
        accent: tuple[int, int, int],
        centered: bool = False,
    ) -> int:
        txt = text.upper().strip()
        bbox = draw.textbbox((0, 0), txt, font=self.f_badge)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pw, ph = tw + 38, th + 20
        bx = x - pw // 2 if centered else x
        draw.rounded_rectangle((bx, y, bx + pw, y + ph), radius=12, fill=(*accent, 240))
        draw.text((bx + 19, y + 8), txt, font=self.f_badge, fill=(10, 12, 20, 255))
        return ph

    def _draw_hinglish_captions(
        self,
        draw: ImageDraw.ImageDraw,
        scene: Scene,
        scene_t: float,
        accent: tuple[int, int, int],
    ) -> None:
        timings = scene.word_timings
        if not timings:
            return

        # Group words into crisp 4-word chunks for Reels readability
        chunk_size = 4
        chunks = [timings[i:i + chunk_size] for i in range(0, len(timings), chunk_size)]
        active_chunk = chunks[-1]
        active_word_idx = -1
        for chunk in chunks:
            if scene_t <= chunk[-1]["end"] + 0.25:
                active_chunk = chunk
                break

        for idx, item in enumerate(active_chunk):
            if item["start"] - 0.08 <= scene_t <= item["end"] + 0.12:
                active_word_idx = idx
                break

        # Measure total width of the chunk (wrap to 2 lines if wider than safe box)
        safe_max_w = int(self.w * 0.86)
        space_w = draw.textbbox((0, 0), " ", font=self.f_caption)[2]
        lines: list[list[tuple[int, str, int]]] = [[]]
        cur_w = 0
        for idx, item in enumerate(active_chunk):
            w_txt = item["word"]
            wb = draw.textbbox((0, 0), w_txt, font=self.f_caption)
            ww = wb[2] - wb[0]
            if lines[-1] and cur_w + space_w + ww > safe_max_w:
                lines.append([])
                cur_w = 0
            if lines[-1]:
                cur_w += space_w
            lines[-1].append((idx, w_txt, ww))
            cur_w += ww

        line_h = int(self.h * 0.036)
        total_h = len(lines) * line_h + 44
        max_line_w = max(
            sum(w for _, _, w in ln) + space_w * max(0, len(ln) - 1)
            for ln in lines
        )
        box_w = min(int(self.w * 0.92), max_line_w + 68)
        # Position safely above Instagram Reels bottom UI overlay
        box_bottom = int(self.h * 0.845)
        box_top = box_bottom - total_h
        box_left = (self.w - box_w) // 2

        draw.rounded_rectangle(
            (box_left, box_top, box_left + box_w, box_bottom),
            radius=26,
            fill=self.theme.caption_bg,
            outline=(255, 255, 255, 36),
            width=2,
        )

        y = box_top + 20
        for ln in lines:
            lw = sum(w for _, _, w in ln) + space_w * max(0, len(ln) - 1)
            x = (self.w - lw) // 2
            for idx, w_txt, ww in ln:
                is_active = idx == active_word_idx
                if is_active:
                    draw.rounded_rectangle(
                        (x - 10, y - 4, x + ww + 10, y + line_h - 4),
                        radius=12,
                        fill=(*accent, 250),
                    )
                    draw.text((x, y), w_txt, font=self.f_caption, fill=(10, 12, 20, 255))
                else:
                    # Drop shadow for extra crispness
                    draw.text((x + 2, y + 3), w_txt, font=self.f_caption, fill=(0, 0, 0, 200))
                    draw.text((x, y), w_txt, font=self.f_caption, fill=(255, 255, 255, 250))
                x += ww + space_w
            y += line_h

    def _draw_image_card(
        self,
        canvas: Image.Image,
        draw: ImageDraw.ImageDraw,
        src_img: Image.Image,
        box: tuple[int, int, int, int],
        progress: float,
        motion: str,
        accent: tuple[int, int, int],
        radius: int = 34,
    ) -> None:
        x0, y0, x1, y1 = box
        cw, ch = x1 - x0, y1 - y0
        cropped = _ken_burns_crop(src_img, cw, ch, progress, motion)

        # Soft cached shadow behind framed visual (avoids per-frame GaussianBlur!)
        key = (cw, ch, radius)
        shadow = self._shadow_cache.get(key)
        if shadow is None:
            shadow = Image.new("RGBA", (cw + 24, ch + 24), (0, 0, 0, 0))
            sdraw = ImageDraw.Draw(shadow)
            sdraw.rounded_rectangle((12, 18, cw + 12, ch + 18), radius=radius, fill=(0, 0, 0, 150))
            shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14))
            self._shadow_cache[key] = shadow
        canvas.alpha_composite(shadow, (x0 - 12, y0 - 8))

        mask = self._mask_cache.get(key)
        if mask is None:
            mask = _rounded_mask(cw, ch, radius)
            self._mask_cache[key] = mask
        canvas.paste(cropped, (x0, y0), mask)

        # Editorial frame border + sleek glowing corner brackets
        draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=(255, 255, 255, 55), width=3)
        bl = 38
        bw = 5
        col = (*accent, 235)
        draw.line([(x0 + 18, y0 + 18 + bl), (x0 + 18, y0 + 18), (x0 + 18 + bl, y0 + 18)], fill=col, width=bw)
        draw.line([(x1 - 18 - bl, y0 + 18), (x1 - 18, y0 + 18), (x1 - 18, y0 + 18 + bl)], fill=col, width=bw)
        draw.line([(x0 + 18, y1 - 18 - bl), (x0 + 18, y1 - 18), (x0 + 18 + bl, y1 - 18)], fill=col, width=bw)
        draw.line([(x1 - 18 - bl, y1 - 18), (x1 - 18, y1 - 18), (x1 - 18, y1 - 18 - bl)], fill=col, width=bw)

    def _render_scene_frame(
        self,
        scene: Scene,
        bg_rgba: Image.Image,
        src_img: Image.Image,
        scene_t: float,
        scene_p: float,
        global_p: float,
        global_t: float,
    ) -> Image.Image:
        accent = self._accent(scene.accent)
        canvas = bg_rgba.copy()

        # Full-bleed faint Ken Burns backdrop for hook scenes
        if scene.scene_type == "hook":
            hero = _ken_burns_crop(src_img, self.w, self.h, scene_p, scene.camera_motion)
            hero = ImageEnhance.Brightness(hero).enhance(0.46)
            hero = ImageEnhance.Contrast(hero).enhance(1.12)
            canvas = hero.convert("RGBA")
            canvas.alpha_composite(self._vignette)
        overlay = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # Animated subtle particles
        self._draw_particles(draw, global_t, accent)

        enter = _ease_out_cubic(min(1.0, scene_t / 0.55))
        slide_y = int((1.0 - enter) * 44)
        mx = int(self.w * 0.065)

        if scene.scene_type == "hook":
            # Dramatic centered editorial hook layout
            cy = int(self.h * 0.34) + slide_y
            # Subtle animated target ring behind hook
            ring_r = int(200 + 28 * math.sin(global_t * 2.2))
            draw.ellipse(
                (self.w // 2 - ring_r, cy - 60 - ring_r, self.w // 2 + ring_r, cy - 60 + ring_r),
                outline=(*accent, 85),
                width=4,
            )
            bh = self._draw_badge(draw, scene.badge, self.w // 2, cy - 110, accent, centered=True)
            lines = _wrap_text(draw, scene.headline.upper(), self.f_headline_xl, int(self.w * 0.86))
            ty = cy - 110 + bh + 38
            for ln in lines[:3]:
                lb = draw.textbbox((0, 0), ln, font=self.f_headline_xl)
                lw = lb[2] - lb[0]
                lx = (self.w - lw) // 2
                draw.text((lx + 4, ty + 5), ln, font=self.f_headline_xl, fill=(0, 0, 0, 210))
                draw.text((lx, ty), ln, font=self.f_headline_xl, fill=(*self.theme.cream, 255))
                ty += int(self.h * 0.048)

            # Growing accent divider line
            div_w = int(self.w * 0.42 * enter)
            draw.rounded_rectangle(
                (self.w // 2 - div_w // 2, ty + 18, self.w // 2 + div_w // 2, ty + 26),
                radius=4,
                fill=(*accent, 255),
            )
            if scene.subtext:
                sub_lines = _wrap_text(draw, scene.subtext, self.f_sub, int(self.w * 0.80))
                sy = ty + 48
                for ln in sub_lines[:2]:
                    sb = draw.textbbox((0, 0), ln, font=self.f_sub)
                    sw = sb[2] - sb[0]
                    draw.text(((self.w - sw) // 2, sy), ln, font=self.f_sub, fill=(*self.theme.muted, 245))
                    sy += int(self.h * 0.025)

        elif scene.scene_type == "news_card":
            # Framed top photo + broadcast news card below
            img_box = (mx, int(self.h * 0.13), self.w - mx, int(self.h * 0.48))
            self._draw_image_card(canvas, draw, src_img, img_box, scene_p, scene.camera_motion, accent)

            card_y0 = int(self.h * 0.515) + slide_y
            card_y1 = int(self.h * 0.695) + slide_y
            draw.rounded_rectangle(
                (mx, card_y0, self.w - mx, card_y1),
                radius=28,
                fill=self.theme.card_bg,
                outline=(*accent, 175),
                width=3,
            )
            # Crimson left ticker stripe
            draw.rounded_rectangle((mx, card_y0, mx + 14, card_y1), radius=6, fill=(*accent, 255))
            self._draw_badge(draw, scene.badge, mx + 40, card_y0 + 28, accent)
            lines = _wrap_text(draw, scene.headline.upper(), self.f_headline, int(self.w * 0.76))
            ty = card_y0 + 96
            for ln in lines[:2]:
                draw.text((mx + 40, ty), ln, font=self.f_headline, fill=(*self.theme.cream, 255))
                ty += int(self.h * 0.036)
            if scene.subtext:
                sub_lines = _wrap_text(draw, scene.subtext, self.f_sub, int(self.w * 0.76))
                for ln in sub_lines[:2]:
                    draw.text((mx + 40, ty + 10), ln, font=self.f_sub, fill=(*self.theme.muted, 240))
                    ty += int(self.h * 0.024)

        elif scene.scene_type == "timeline":
            # Animated vertical history timeline with sequential glowing nodes
            ty_top = int(self.h * 0.145) + slide_y
            bh = self._draw_badge(draw, scene.badge, mx, ty_top, accent)
            draw.text((mx, ty_top + bh + 20), scene.headline.upper(), font=self.f_headline, fill=(*self.theme.cream, 255))
            if scene.subtext:
                draw.text((mx, ty_top + bh + 92), scene.subtext, font=self.f_sub, fill=(*self.theme.muted, 230))

            points = scene.timeline_points[:4]
            if points:
                line_x = mx + 52
                y_start = int(self.h * 0.285)
                y_end = int(self.h * 0.675)
                step = (y_end - y_start) / max(1, len(points) - 1) if len(points) > 1 else 0

                # Animated vertical spine grows with scene progress
                spine_p = _ease_out_cubic(min(1.0, scene_p * 1.4))
                cur_y_end = int(y_start + (y_end - y_start) * spine_p)
                draw.line([(line_x, y_start), (line_x, cur_y_end)], fill=(*accent, 210), width=6)

                for i, pt in enumerate(points):
                    appear_at = i * 0.14
                    node_p = _ease_out_cubic(max(0.0, min(1.0, (scene_p - appear_at) / 0.20)))
                    if node_p <= 0.01:
                        continue
                    ny = int(y_start + i * step)
                    nr = int(16 * node_p)
                    draw.ellipse((line_x - nr - 8, ny - nr - 8, line_x + nr + 8, ny + nr + 8), fill=(*accent, int(70 * node_p)))
                    draw.ellipse((line_x - nr, ny - nr, line_x + nr, ny + nr), fill=(*accent, 255))

                    cx0 = line_x + 48 + int((1.0 - node_p) * 35)
                    cx1 = self.w - mx
                    card_h = 112
                    draw.rounded_rectangle(
                        (cx0, ny - card_h // 2, cx1, ny + card_h // 2),
                        radius=22,
                        fill=(18, 22, 34, int(225 * node_p)),
                        outline=(*accent, int(130 * node_p)),
                        width=2,
                    )
                    draw.text((cx0 + 26, ny - 40), pt.year, font=self.f_tl_year, fill=(*accent, int(255 * node_p)))
                    lbl_lines = _wrap_text(draw, pt.label, self.f_tl_lbl, cx1 - cx0 - 200)
                    ly = ny - 32 if len(lbl_lines) > 1 else ny - 18
                    for ln in lbl_lines[:2]:
                        draw.text((cx0 + 165, ly), ln, font=self.f_tl_lbl, fill=(*self.theme.cream, int(245 * node_p)))
                        ly += 34

        elif scene.scene_type == "fact":
            # High-impact editorial stat / turning point card
            cx0, cx1 = mx, self.w - mx
            cy0 = int(self.h * 0.24) + slide_y
            cy1 = int(self.h * 0.62) + slide_y
            # Ambient radial glow
            draw.ellipse(
                (self.w // 2 - 260, cy0 + 60, self.w // 2 + 260, cy0 + 420),
                fill=(*accent, 34),
            )
            draw.rounded_rectangle(
                (cx0, cy0, cx1, cy1),
                radius=38,
                fill=self.theme.card_bg,
                outline=(*accent, 210),
                width=4,
            )
            bh = self._draw_badge(draw, scene.badge, self.w // 2, cy0 + 56, accent, centered=True)

            big_val = scene.stat_value or scene.year_tag or "KEY"
            vb = draw.textbbox((0, 0), big_val, font=self.f_stat)
            vw = vb[2] - vb[0]
            draw.text(((self.w - vw) // 2, cy0 + 56 + bh + 60), big_val, font=self.f_stat, fill=(*accent, 255))

            if scene.stat_label:
                slb = draw.textbbox((0, 0), scene.stat_label.upper(), font=self.f_brand)
                slw = slb[2] - slb[0]
                draw.text(((self.w - slw) // 2, cy0 + 56 + bh + 195), scene.stat_label.upper(), font=self.f_brand, fill=(*self.theme.cream, 220))

            div_w = int(self.w * 0.45 * enter)
            dy = cy0 + 56 + bh + 250
            draw.rounded_rectangle((self.w // 2 - div_w // 2, dy, self.w // 2 + div_w // 2, dy + 6), radius=3, fill=(*accent, 220))

            h_lines = _wrap_text(draw, scene.headline.upper(), self.f_headline, int(self.w * 0.74))
            ty = dy + 38
            for ln in h_lines[:2]:
                hb = draw.textbbox((0, 0), ln, font=self.f_headline)
                hw = hb[2] - hb[0]
                draw.text(((self.w - hw) // 2, ty), ln, font=self.f_headline, fill=(*self.theme.cream, 255))
                ty += int(self.h * 0.036)

            if scene.subtext:
                sub_lines = _wrap_text(draw, scene.subtext, self.f_sub, int(self.w * 0.72))
                for ln in sub_lines[:2]:
                    sb = draw.textbbox((0, 0), ln, font=self.f_sub)
                    sw = sb[2] - sb[0]
                    draw.text(((self.w - sw) // 2, ty + 14), ln, font=self.f_sub, fill=(*self.theme.muted, 240))
                    ty += int(self.h * 0.025)

        elif scene.scene_type == "cta":
            # High-retention outro follow card
            cy0 = int(self.h * 0.23) + slide_y
            cy1 = int(self.h * 0.64) + slide_y
            draw.rounded_rectangle(
                (mx, cy0, self.w - mx, cy1),
                radius=40,
                fill=self.theme.card_bg,
                outline=(*accent, 190),
                width=4,
            )
            bh = self._draw_badge(draw, scene.badge, self.w // 2, cy0 + 62, accent, centered=True)
            lines = _wrap_text(draw, scene.headline.upper(), self.f_headline_xl, int(self.w * 0.76))
            ty = cy0 + 62 + bh + 60
            for ln in lines[:2]:
                lb = draw.textbbox((0, 0), ln, font=self.f_headline_xl)
                lw = lb[2] - lb[0]
                draw.text(((self.w - lw) // 2, ty), ln, font=self.f_headline_xl, fill=(*self.theme.cream, 255))
                ty += int(self.h * 0.046)

            sub = scene.subtext or "Daily Trending News + History in Hinglish"
            sb = draw.textbbox((0, 0), sub, font=self.f_sub)
            sw = sb[2] - sb[0]
            draw.text(((self.w - sw) // 2, ty + 16), sub, font=self.f_sub, fill=(*self.theme.muted, 240))

            # Pulsing FOLLOW button sized dynamically to text width with generous padding
            cta_txt = f"FOLLOW {self.config.channel_handle}"
            cb = draw.textbbox((0, 0), cta_txt, font=self.f_cta)
            cw_t, ch_t = cb[2] - cb[0], cb[3] - cb[1]
            pulse_pad = int(10 * (0.5 + 0.5 * math.sin(global_t * 6.0)))
            btn_w = min(int(self.w * 0.76), cw_t + 110 + pulse_pad)
            btn_h = max(98, ch_t + 54)
            bx = (self.w - btn_w) // 2
            by = cy1 - btn_h - 68
            draw.rounded_rectangle((bx, by, bx + btn_w, by + btn_h), radius=btn_h // 2, fill=(*accent, 255))
            draw.text(((self.w - cw_t) // 2, by + (btn_h - ch_t) // 2 - cb[1]), cta_txt, font=self.f_cta, fill=(10, 12, 20, 255))

        else:  # "image" documentary archival scene
            ty_top = int(self.h * 0.125) + slide_y
            bh = self._draw_badge(draw, scene.badge, mx, ty_top, accent)
            lines = _wrap_text(draw, scene.headline.upper(), self.f_headline, int(self.w * 0.86))
            ty = ty_top + bh + 18
            for ln in lines[:2]:
                draw.text((mx, ty), ln, font=self.f_headline, fill=(*self.theme.cream, 255))
                ty += int(self.h * 0.036)

            img_box = (mx, ty + 20, self.w - mx, int(self.h * 0.63))
            self._draw_image_card(canvas, draw, src_img, img_box, scene_p, scene.camera_motion, accent)

            if scene.subtext:
                draw.text((mx + 8, int(self.h * 0.648)), scene.subtext, font=self.f_sub, fill=(*self.theme.muted, 240))

        # Top chrome bar & live Hinglish word-by-word captions
        self._draw_chrome(draw, scene, global_p, accent, scene_t)
        self._draw_hinglish_captions(draw, scene, scene_t, accent)

        # Quick cinematic fade-in / fade-out between scenes
        fade = 1.0
        fade_len = 0.22
        if scene_t < fade_len:
            fade = scene_t / fade_len
        elif scene.duration_sec - scene_t < fade_len:
            fade = max(0.0, (scene.duration_sec - scene_t) / fade_len)

        canvas.alpha_composite(overlay)
        rgb = canvas.convert("RGB")
        if fade < 0.99:
            rgb = ImageEnhance.Brightness(rgb).enhance(0.25 + 0.75 * fade)
        return rgb

    def _build_master_audio(
        self,
        storyboard: ReelStoryboard,
        work_dir: Path,
        transition_times: list[float],
    ) -> Path:
        total_dur = sum(s.duration_sec for s in storyboard.scenes)
        bg_music_wav = work_dir / "bg_score.wav"
        generate_background_score(bg_music_wav, total_dur + 0.5, transition_times=transition_times)

        # Pad each scene's TTS MP3 to exact scene.duration_sec so video/audio stay frame-accurate
        padded_clips: list[Path] = []
        concat_list = work_dir / "audio_concat.txt"
        for scene in storyboard.scenes:
            padded = work_dir / "audio" / f"padded_{scene.scene_id:02d}.wav"
            cmd = [
                "ffmpeg", "-y", "-i", scene.audio_path,
                "-af", f"apad=whole_dur={scene.duration_sec:.3f}",
                "-t", f"{scene.duration_sec:.3f}",
                "-ar", "44100", "-ac", "2", str(padded),
            ]
            subprocess.run(cmd, capture_output=True, check=True)
            padded_clips.append(padded)

        concat_list.write_text(
            "\n".join(f"file '{p.resolve()}'" for p in padded_clips),
            encoding="utf-8",
        )
        voice_wav = work_dir / "voice_full.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(voice_wav)],
            capture_output=True,
            check=True,
        )

        # Mix voiceover (loud, crisp) + copyright-free background score (subtle)
        master_m4a = work_dir / "master_audio.m4a"
        vol = max(0.0, min(0.5, self.config.bg_music_volume))
        cmd = [
            "ffmpeg", "-y",
            "-i", str(voice_wav),
            "-i", str(bg_music_wav),
            "-filter_complex",
            f"[0:a]volume=1.12,dynaudnorm=f=150:g=11[v];"
            f"[1:a]volume={vol:.3f}[m];"
            f"[v][m]amix=inputs=2:duration=first:dropout_transition=2[out]",
            "-map", "[out]",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            str(master_m4a),
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        return master_m4a

    def render(self, storyboard: ReelStoryboard, work_dir: Path) -> RenderResult:
        """Render final 1080x1920 MP4 Reel, cover image, and storyboard JSON."""
        work_dir.mkdir(parents=True, exist_ok=True)
        total_dur = sum(s.duration_sec for s in storyboard.scenes)

        transition_times: list[float] = []
        elapsed = 0.0
        for s in storyboard.scenes[:-1]:
            elapsed += s.duration_sec
            transition_times.append(elapsed)

        master_audio = self._build_master_audio(storyboard, work_dir, transition_times)

        video_path = work_dir / "reel.mp4"
        cover_path = work_dir / "cover.jpg"
        storyboard_path = work_dir / "storyboard.json"
        ffmpeg_log_path = work_dir / "ffmpeg.log"
        storyboard_path.write_text(json.dumps(storyboard.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

        ffmpeg_cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{self.w}x{self.h}",
            "-pix_fmt", "rgb24",
            "-r", str(self.fps),
            "-i", "-",
            "-i", str(master_audio),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-shortest",
            "-movflags", "+faststart",
            str(video_path),
        ]

        global_t = 0.0
        cover_saved = False
        with ffmpeg_log_path.open("wb") as log_file:
            proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=log_file)
            assert proc.stdin is not None
            try:
                total_scenes = len(storyboard.scenes)
                for s_idx, scene in enumerate(storyboard.scenes, start=1):
                    print(f"  [render] Scene {s_idx}/{total_scenes} ({scene.scene_type}, {scene.duration_sec:.1f}s)...", flush=True)
                    bg_rgba = self._prepare_bg(scene.image_path)
                    try:
                        src_img = Image.open(scene.image_path).convert("RGB")
                    except Exception:
                        src_img = Image.new("RGB", (self.w, self.h), self.theme.bg_mid)

                    n_frames = max(1, int(round(scene.duration_sec * self.fps)))
                    for f_idx in range(n_frames):
                        scene_t = f_idx / self.fps
                        scene_p = f_idx / max(1, n_frames - 1)
                        global_p = global_t / max(0.01, total_dur)

                        frame = self._render_scene_frame(
                            scene=scene,
                            bg_rgba=bg_rgba,
                            src_img=src_img,
                            scene_t=scene_t,
                            scene_p=scene_p,
                            global_p=global_p,
                            global_t=global_t,
                        )
                        if not cover_saved and f_idx == min(n_frames - 1, int(self.fps * 0.9)):
                            frame.save(cover_path, quality=93)
                            cover_saved = True

                        proc.stdin.write(frame.tobytes())
                        global_t += 1.0 / self.fps

                proc.stdin.close()
                ret = proc.wait()
                if ret != 0:
                    err_txt = ffmpeg_log_path.read_text(encoding="utf-8", errors="ignore")[-800:]
                    raise RuntimeError(f"FFmpeg encode failed (code {ret}): {err_txt}")
            finally:
                if proc.poll() is None:
                    proc.kill()

        size_mb = round(video_path.stat().st_size / (1024 * 1024), 2)
        return RenderResult(
            video_path=str(video_path),
            cover_path=str(cover_path),
            storyboard_path=str(storyboard_path),
            duration_sec=round(total_dur, 2),
            width=self.w,
            height=self.h,
            fps=self.fps,
            file_size_mb=size_mb,
        )
