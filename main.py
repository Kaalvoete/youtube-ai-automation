#!/usr/bin/env python3
"""
Faceless YouTube channel generator.

  python main.py create -p "3 AI tools that replace Photoshop" --format both --upload
  python main.py run-once            # next topic from config/prompts.txt, both formats, upload
  python main.py schedule            # run every day at UPLOAD_TIMES
  python main.py test                # offline check: slideshow + free voice, no upload
  python main.py setup
"""

import os
import sys

import click
from dotenv import load_dotenv

# Windows consoles default to a code page that can't print emoji.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

load_dotenv()


def _formats(value: str):
    return {"short": ["short"], "long": ["long"], "both": ["short", "long"]}[value]


@click.group()
def cli():
    """🎬 Faceless YouTube channel generator"""


@cli.command()
@click.option("--prompt", "-p", help="Video topic")
@click.option("--format", "fmt", type=click.Choice(["short", "long", "both"]), default="both",
              show_default=True, help="Short (9:16, <60s), long-form (16:9, ~5 min) or both")
@click.option("--upload", is_flag=True, help="Upload to YouTube after creation")
@click.option("--visibility", type=click.Choice(["public", "unlisted", "private"]),
              help="Override VIDEO_VISIBILITY from .env")
def create(prompt, fmt, upload, visibility):
    """Create video(s) about one topic"""
    from scripts.pipeline import produce

    if not prompt:
        prompt = click.prompt("Video topic")
    try:
        results = produce(prompt, _formats(fmt), upload=upload, visibility=visibility)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    print("\n🚀 Done!")
    for r in results:
        line = f"  {r['format']:5} {r['video']}  thumb: {r['thumbnail']}"
        if r.get("youtube_id"):
            line += f"  https://youtu.be/{r['youtube_id']}"
        print(line)


@cli.command("run-once")
@click.option("--no-upload", is_flag=True, help="Produce videos but don't upload")
def run_once(no_upload):
    """Produce the next topic now (same as one scheduled run)"""
    from scripts.scheduler import VideoScheduler
    VideoScheduler().run_once(upload=not no_upload)


@cli.command()
def schedule():
    """Produce and upload videos every day at UPLOAD_TIMES"""
    from scripts.scheduler import VideoScheduler
    try:
        VideoScheduler().schedule_daily_uploads()
    except KeyboardInterrupt:
        print("\n🛑 Scheduler stopped.")


@cli.command()
def setup():
    """Configure API credentials and settings"""
    import setup as setup_module
    setup_module.setup_env()
    setup_module.create_directories()
    setup_module.check_tools()
    setup_module.setup_youtube_oauth()
    print("\n✅ Setup complete!")


@cli.command()
def test():
    """Offline check: builds a Short with the slideshow backend, no upload"""
    os.environ["VIDEO_BACKEND"] = "slideshow"
    from scripts.script_generator import ScriptGenerator
    from scripts.video_generator import VideoGenerator

    print("\n🧪 [1/2] Script")
    script = ScriptGenerator().generate_script("Use ChatGPT to automate email", "short")
    print(f"  {'placeholder (no API key)' if script.get('_fallback') else 'AI script'}: {script['title']}")

    print("\n🧪 [2/2] Video (slideshow + voiceover + captions)")
    files = VideoGenerator().create_video(script, "short", "test")
    print(f"\n✅ Test video: {files['video']}\n✅ Thumbnail:  {files['thumbnail']}")


if __name__ == "__main__":
    cli()
