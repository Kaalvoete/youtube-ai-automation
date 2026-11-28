#!/usr/bin/env python3
"""
Setup for the faceless YouTube channel generator.
Builds .env from .env.example with your keys, creates folders and
explains the one-time YouTube login.
"""

import re
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROMPTS = [
    ("NICHE", "Channel niche", None),
    ("ANTHROPIC_API_KEY", "Anthropic API key (https://console.anthropic.com)", None),
    ("HF_KEY", "Higgsfield key as key-id:key-secret (https://console.higgsfield.ai), Enter for free slideshow", None),
    ("ELEVENLABS_API_KEY", "ElevenLabs key (optional, Enter for free Edge voice)", None),
    ("YOUTUBE_CHANNEL_ID", "YouTube channel id", None),
]


def setup_env():
    """Create .env from .env.example, asking for the important values."""
    print("\n🎬 Faceless channel setup\n" + "=" * 60)
    env_path, template = Path(".env"), Path(".env.example")

    if env_path.exists():
        if input(".env already exists. Overwrite? (y/n): ").strip().lower() != "y":
            print("Keeping your .env.\n")
            return

    text = template.read_text(encoding="utf-8")
    for key, label, _ in PROMPTS:
        current = re.search(rf"^{key}=(.*)$", text, re.MULTILINE)
        default = current.group(1).strip() if current else ""
        shown = f" [{default}]" if default and "KEY" not in key else ""
        value = input(f"{label}{shown}: ").strip() or default
        text = re.sub(rf"^{key}=.*$", lambda _: f"{key}={value}", text, flags=re.MULTILINE)

    if "ELEVENLABS_API_KEY=\n" not in text and re.search(r"^ELEVENLABS_API_KEY=\S", text, re.MULTILINE):
        text = re.sub(r"^TTS_PROVIDER=.*$", "TTS_PROVIDER=elevenlabs", text, flags=re.MULTILINE)

    env_path.write_text(text, encoding="utf-8")
    print("\n✅ .env created. Every other setting is documented inside it.\n")


def create_directories():
    for d in ["output", "assets/music", "logs"]:
        Path(d).mkdir(parents=True, exist_ok=True)
    print("✅ Folders ready (drop royalty-free music into assets/music)\n")


def setup_youtube_oauth():
    print("\n📺 YouTube upload login (one time)\n" + "=" * 60)
    print("1. https://console.cloud.google.com -> create or pick a project")
    print("2. APIs & Services -> Library -> enable 'YouTube Data API v3'")
    print("3. OAuth consent screen -> External -> add your Google account as a test user")
    print("4. Credentials -> Create credentials -> OAuth client ID -> Desktop app")
    print("5. Download the JSON and save it here as 'youtube_credentials.json'")
    print("The first upload opens a browser to sign in; after that it runs unattended.\n")
    if Path("youtube_credentials.json").exists():
        print("✅ youtube_credentials.json found\n")
    else:
        print("⚠️  youtube_credentials.json not found yet - add it before uploading.\n")


def check_tools():
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        print(f"⚠️  Not found on PATH: {', '.join(missing)}. Install FFmpeg: https://ffmpeg.org/download.html\n")
    else:
        print("✅ FFmpeg found\n")


if __name__ == "__main__":
    try:
        setup_env()
        create_directories()
        check_tools()
        setup_youtube_oauth()
        print("🚀 Next: pip install -r requirements.txt, then python main.py test")
    except KeyboardInterrupt:
        print("\nSetup cancelled.")
        sys.exit(0)
