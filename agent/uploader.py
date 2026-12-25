"""Step 5: Official Meta Instagram Graph API Reels auto-uploader (100% FREE, ban-safe).

Flow:
1. Upload local reel.mp4 (+ cover.jpg) temporarily to Cloudinary Free Tier -> public HTTPS URL.
2. Create Instagram Reels media container via Graph API.
3. Poll processing status until FINISHED.
4. Publish Reel to Instagram Feed + Reels tab.
5. Delete temporary Cloudinary files so free storage stays clean forever.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import requests

from config import AgentConfig


@dataclass
class UploadResult:
    media_id: str
    creation_id: str
    video_url: str
    permalink: str = ""


class InstagramUploader:
    """Publishes rendered Reels safely via the official Instagram Graph API."""

    def __init__(self, config: AgentConfig, timeout: int = 30) -> None:
        self.config = config
        self.timeout = timeout
        self.api_base = f"https://graph.facebook.com/{config.graph_api_version}"

    def _check_ready(self) -> None:
        missing: list[str] = []
        if not self.config.has_cloudinary:
            missing.append("CLOUDINARY_CLOUD_NAME / CLOUDINARY_API_KEY / CLOUDINARY_API_SECRET")
        if not self.config.has_instagram:
            missing.append("IG_USER_ID / IG_ACCESS_TOKEN")
        if missing:
            raise RuntimeError(
                "Auto-upload credentials missing in .env / Secrets: " + ", ".join(missing)
                + ". See SETUP_FREE_INSTAGRAM.md for the 100% free setup guide."
            )

    def _configure_cloudinary(self) -> None:
        import cloudinary

        cloudinary.config(
            cloud_name=self.config.cloudinary_cloud_name,
            api_key=self.config.cloudinary_api_key,
            api_secret=self.config.cloudinary_api_secret,
            secure=True,
        )

    def _upload_temp_media(self, video_path: Path, cover_path: Path | None) -> tuple[str, str, str, str]:
        """Upload video and optional cover to Cloudinary, returning (video_url, video_pub_id, cover_url, cover_pub_id)."""
        import cloudinary.uploader

        self._configure_cloudinary()
        stamp = int(time.time())
        vid_res = cloudinary.uploader.upload(
            str(video_path),
            resource_type="video",
            public_id=f"insta_agent/reel_{stamp}",
            overwrite=True,
        )
        video_url = vid_res["secure_url"]
        video_pub_id = vid_res["public_id"]

        cover_url = ""
        cover_pub_id = ""
        if cover_path and cover_path.exists():
            try:
                cov_res = cloudinary.uploader.upload(
                    str(cover_path),
                    resource_type="image",
                    public_id=f"insta_agent/cover_{stamp}",
                    overwrite=True,
                )
                cover_url = cov_res["secure_url"]
                cover_pub_id = cov_res["public_id"]
            except Exception as exc:
                print(f"[uploader] Cover upload skipped ({exc})")

        return video_url, video_pub_id, cover_url, cover_pub_id

    def _cleanup_cloudinary(self, video_pub_id: str, cover_pub_id: str) -> None:
        import cloudinary.uploader

        try:
            cloudinary.uploader.destroy(video_pub_id, resource_type="video", invalidate=True)
            if cover_pub_id:
                cloudinary.uploader.destroy(cover_pub_id, resource_type="image", invalidate=True)
            print("[uploader] Cleaned up temporary Cloudinary assets.")
        except Exception as exc:
            print(f"[uploader] Cleanup warning (safe to ignore): {exc}")

    def _create_reel_container(self, video_url: str, caption: str, cover_url: str = "") -> str:
        payload: dict[str, str] = {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "share_to_feed": "true",
            "access_token": self.config.ig_access_token,
        }
        if cover_url:
            payload["cover_url"] = cover_url

        resp = requests.post(
            f"{self.api_base}/{self.config.ig_user_id}/media",
            data=payload,
            timeout=self.timeout,
        )
        data = resp.json()
        if "id" not in data:
            raise RuntimeError(f"Instagram container creation failed: {data}")
        return str(data["id"])

    def _wait_for_processing(self, creation_id: str, max_wait_sec: int = 240, poll_sec: int = 6) -> None:
        deadline = time.time() + max_wait_sec
        while time.time() < deadline:
            resp = requests.get(
                f"{self.api_base}/{creation_id}",
                params={
                    "fields": "status_code,status",
                    "access_token": self.config.ig_access_token,
                },
                timeout=self.timeout,
            )
            data = resp.json()
            code = str(data.get("status_code", "")).upper()
            print(f"[uploader] Processing status: {code or data}")
            if code == "FINISHED":
                return
            if code in {"ERROR", "EXPIRED"}:
                raise RuntimeError(f"Instagram video processing failed: {data}")
            time.sleep(poll_sec)
        raise TimeoutError(f"Instagram container {creation_id} did not finish within {max_wait_sec}s")

    def _publish_container(self, creation_id: str) -> str:
        resp = requests.post(
            f"{self.api_base}/{self.config.ig_user_id}/media_publish",
            data={
                "creation_id": creation_id,
                "access_token": self.config.ig_access_token,
            },
            timeout=self.timeout,
        )
        data = resp.json()
        if "id" not in data:
            raise RuntimeError(f"Instagram publish failed: {data}")
        return str(data["id"])

    def _fetch_permalink(self, media_id: str) -> str:
        try:
            resp = requests.get(
                f"{self.api_base}/{media_id}",
                params={"fields": "permalink", "access_token": self.config.ig_access_token},
                timeout=self.timeout,
            )
            return str(resp.json().get("permalink", ""))
        except Exception:
            return ""

    def publish_reel(self, video_path: str, caption: str, cover_path: str = "") -> UploadResult:
        """Full end-to-end Instagram Reels upload & publish."""
        self._check_ready()
        vid = Path(video_path)
        cov = Path(cover_path) if cover_path else None
        if not vid.exists():
            raise FileNotFoundError(f"Reel video not found: {vid}")

        print("[uploader] Uploading temporary Reel to Cloudinary free tier...")
        video_url, video_pub_id, cover_url, cover_pub_id = self._upload_temp_media(vid, cov)

        try:
            print("[uploader] Creating Instagram Reels container via Graph API...")
            creation_id = self._create_reel_container(video_url, caption, cover_url)
            self._wait_for_processing(creation_id)
            print("[uploader] Publishing Reel to Instagram...")
            media_id = self._publish_container(creation_id)
            permalink = self._fetch_permalink(media_id)
            print(f"[uploader] SUCCESS! Published Reel media_id={media_id} {permalink}")
            return UploadResult(
                media_id=media_id,
                creation_id=creation_id,
                video_url=video_url,
                permalink=permalink,
            )
        finally:
            if self.config.cloudinary_delete_after_publish:
                self._cleanup_cloudinary(video_pub_id, cover_pub_id)

    def verify_account(self) -> dict:
        """Quick read-only check verifying Instagram Graph API token & username."""
        if not self.config.has_instagram:
            raise RuntimeError("IG_USER_ID and IG_ACCESS_TOKEN are not configured.")
        resp = requests.get(
            f"{self.api_base}/{self.config.ig_user_id}",
            params={
                "fields": "id,username,followers_count,media_count",
                "access_token": self.config.ig_access_token,
            },
            timeout=self.timeout,
        )
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"Instagram token check failed: {data['error']}")
        return data
