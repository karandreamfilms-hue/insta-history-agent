"""End-to-end orchestrator: Research -> Script -> Visuals -> Voice -> Render -> Upload."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

from agent.models import ReelStoryboard, RenderResult, ResearchPacket
from agent.renderer import ReelRenderer
from agent.researcher import TrendResearcher, save_posted_topic
from agent.scriptwriter import ScriptWriter
from agent.uploader import InstagramUploader, UploadResult
from agent.visuals import VisualAssetFetcher
from agent.voiceover import HindiVoiceover
from config import OUTPUT_DIR, AgentConfig


@dataclass
class PipelineResult:
    work_dir: Path
    research: ResearchPacket
    storyboard: ReelStoryboard
    render: RenderResult
    upload: UploadResult | None = None


class InstagramAgentPipeline:
    """Runs the full autonomous Trending History + News Instagram agent."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.researcher = TrendResearcher(config)
        self.scriptwriter = ScriptWriter(config)
        self.visuals = VisualAssetFetcher(config)
        self.voiceover = HindiVoiceover(config)
        self.renderer = ReelRenderer(config)
        self.uploader = InstagramUploader(config)

    def run(
        self,
        mode: str | None = None,
        custom_topic: str | None = None,
        upload: bool | None = None,
        save_history: bool = True,
    ) -> PipelineResult:
        run_mode = mode or self.config.default_mode
        should_upload = self.config.auto_upload if upload is None else upload

        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        work_dir = OUTPUT_DIR / f"reel_{stamp}"
        work_dir.mkdir(parents=True, exist_ok=True)

        # 1. Research
        print("\n=== [1/5] RESEARCHING TRENDING HISTORY + NEWS ===")
        if custom_topic:
            packet = self.researcher.research_custom_topic(custom_topic)
        else:
            candidates = self.researcher.discover_trends(mode=run_mode, limit=8)
            chosen = candidates[0]
            print(f"Chosen trend [{chosen.category}] (score {chosen.score:.1f}): {chosen.title}")
            packet = self.researcher.research_topic(chosen)

        (work_dir / "research.json").write_text(
            json.dumps(packet.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"Sources gathered: {', '.join(packet.sources)}")

        # 2. Script & Storyboard (Hindi voice + Hinglish captions)
        print("\n=== [2/5] WRITING HINDI VOICEOVER + HINGLISH CAPTIONS ===")
        storyboard = self.scriptwriter.write(packet)
        print(f"Generator: {storyboard.generator} | Scenes: {len(storyboard.scenes)} | Title: {storyboard.title}")

        # 3. Visual Assets + Hindi Voiceover
        print("\n=== [3/5] FETCHING 2D/MIX VISUALS & SYNTHESIZING HINDI VOICE ===")
        storyboard = self.visuals.fetch_for_storyboard(storyboard, work_dir)
        storyboard = self.voiceover.generate_for_storyboard(storyboard, work_dir)
        total_est = sum(s.duration_sec for s in storyboard.scenes)
        print(f"Audio ready — total duration: {total_est:.1f}s")

        # 4. Render 2D + 2.5D Mix Reel MP4
        print("\n=== [4/5] RENDERING 1080x1920 REEL VIDEO (FFMPEG) ===")
        render_res = self.renderer.render(storyboard, work_dir)
        print(f"Rendered: {render_res.video_path} ({render_res.file_size_mb} MB, {render_res.duration_sec}s)")

        # Save ready-to-post caption file
        (work_dir / "ig_caption.txt").write_text(storyboard.full_ig_caption, encoding="utf-8")

        # 5. Automatic Instagram Upload (optional / configured)
        upload_res: UploadResult | None = None
        if should_upload:
            print("\n=== [5/5] AUTO-UPLOADING TO INSTAGRAM ===")
            upload_res = self.uploader.publish_reel(
                video_path=render_res.video_path,
                caption=storyboard.full_ig_caption,
                cover_path=render_res.cover_path,
            )
            if save_history:
                save_posted_topic(
                    topic_id=packet.topic.topic_id,
                    title=packet.topic.title,
                    media_id=upload_res.media_id,
                    max_items=self.config.max_posted_history,
                )
        else:
            print("\n=== [5/5] SKIPPED UPLOAD (dry-run mode) ===")
            print(f"Reel saved locally at: {render_res.video_path}")
            print(f"Caption saved at:      {work_dir / 'ig_caption.txt'}")

        return PipelineResult(
            work_dir=work_dir,
            research=packet,
            storyboard=storyboard,
            render=render_res,
            upload=upload_res,
        )
