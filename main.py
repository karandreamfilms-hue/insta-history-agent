#!/usr/bin/env python3
"""CLI entrypoint for the 100% Free Instagram History + News AI Agent.

Examples:
  python main.py --dry-run                       # Pick trending topic & render Reel locally
  python main.py --topic "1969 Moon Landing"     # Research & render custom topic
  python main.py --list-trends                   # View top trending History + News topics
  python main.py --upload                        # Full auto mode: research -> render -> upload to Instagram
  python main.py --check                         # Check free API keys, ffmpeg & Instagram connection
"""

from __future__ import annotations

import argparse
import shutil
import sys

from agent.pipeline import InstagramAgentPipeline
from agent.researcher import TrendResearcher
from agent.uploader import InstagramUploader
from config import AgentConfig


def cmd_check(config: AgentConfig) -> int:
    print("=== SYSTEM & FREE SETUP CHECK ===")
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    print(f"  ffmpeg installed       : {'OK' if ffmpeg_ok else 'MISSING (install ffmpeg)'}")
    print(f"  TTS Voice (FREE)       : {config.tts_voice} (edge-tts, no key needed)")
    print(f"  Gemini Free API Key    : {'CONFIGURED' if config.has_gemini else 'Not set (template fallback active)'}")
    print(f"  Groq Free API Key      : {'CONFIGURED' if config.has_groq else 'Not set (optional)'}")
    print(f"  Cloudinary Free Host   : {'CONFIGURED' if config.has_cloudinary else 'Not set (needed for auto-upload)'}")
    print(f"  Instagram Graph API    : {'CONFIGURED' if config.has_instagram else 'Not set (needed for auto-upload)'}")
    print(f"  AUTO_UPLOAD default    : {config.auto_upload}")

    if config.has_instagram:
        try:
            acct = InstagramUploader(config).verify_account()
            print(f"  Connected IG Account   : @{acct.get('username')} (followers: {acct.get('followers_count', '?')})")
        except Exception as exc:
            print(f"  IG Connection Error    : {exc}")
            return 1
    return 0 if ffmpeg_ok else 1


def cmd_list_trends(config: AgentConfig, mode: str, limit: int) -> int:
    researcher = TrendResearcher(config)
    trends = researcher.discover_trends(mode=mode, limit=limit)
    print(f"\n=== TOP {len(trends)} TRENDING ({mode.upper()}) TOPICS ===")
    for i, t in enumerate(trends, start=1):
        print(f"{i:2d}. [{t.category:12s}] (score {t.score:4.1f}) {t.title}")
        print(f"    Source: {t.source}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="100% Free Autonomous Instagram History + News AI Reel Agent"
    )
    parser.add_argument(
        "--mode",
        choices=["mix", "history", "news", "news_history"],
        default=None,
        help="Topic discovery mode (default from .env DEFAULT_MODE=mix)",
    )
    parser.add_argument("--topic", type=str, default=None, help="Override auto-discovery with a custom topic")
    parser.add_argument("--upload", action="store_true", help="Automatically upload rendered Reel to Instagram")
    parser.add_argument("--dry-run", action="store_true", help="Research, script & render locally without uploading")
    parser.add_argument("--fast", action="store_true", help="Render quick preview at 540x960 @ 24fps")
    parser.add_argument("--list-trends", action="store_true", help="Show discovered trending History + News topics")
    parser.add_argument("--check", action="store_true", help="Verify ffmpeg, API keys, and Instagram connection")
    args = parser.parse_args()

    config = AgentConfig()
    if args.fast:
        config.video_width = 540
        config.video_height = 960
        config.video_fps = 24

    if args.check:
        return cmd_check(config)

    if args.list_trends:
        return cmd_list_trends(config, args.mode or config.default_mode, limit=12)

    upload_flag: bool | None = None
    if args.dry_run:
        upload_flag = False
    elif args.upload:
        upload_flag = True

    pipeline = InstagramAgentPipeline(config)
    result = pipeline.run(mode=args.mode, custom_topic=args.topic, upload=upload_flag)

    print("\n=== DONE ===")
    print(f"Topic      : {result.research.topic.title}")
    print(f"Video      : {result.render.video_path} ({result.render.width}x{result.render.height}, {result.render.duration_sec}s, {result.render.file_size_mb} MB)")
    print(f"Cover      : {result.render.cover_path}")
    print(f"Caption    : {result.work_dir / 'ig_caption.txt'}")
    if result.upload:
        print(f"Instagram  : {result.upload.permalink or result.upload.media_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
