#!/usr/bin/env python3
"""
Pipeline - topic in, finished (and optionally uploaded) videos out.
Shared by `main.py create` and the daily scheduler.
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv

from scripts.script_generator import ScriptGenerator
from scripts.video_generator import VideoGenerator

load_dotenv()

LOG_FILE = Path("logs/videos.jsonl")


def _log(entry: Dict):
    LOG_FILE.parent.mkdir(exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def past_titles() -> List[str]:
    if not LOG_FILE.exists():
        return []
    titles = []
    for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
        try:
            titles.append(json.loads(line).get("topic", ""))
        except json.JSONDecodeError:
            continue
    return [t for t in titles if t]


def produce(topic: str, formats: List[str], upload: bool,
            visibility: Optional[str] = None) -> List[Dict]:
    """
    Make one video per format ("short", "long") about `topic`.
    Returns a list of result dicts (format, title, video, thumbnail, youtube_id).
    """
    visibility = visibility or os.getenv("VIDEO_VISIBILITY", "public")
    writer = ScriptGenerator()
    maker = VideoGenerator()
    uploader = None
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []

    for fmt in formats:
        print(f"\n=== {fmt.upper()}: {topic} ===")
        print("[1/3] Writing script...")
        script = writer.generate_script(topic, fmt)
        print(f"  title: {script.get('title')}  ({len(script['scenes'])} scenes)")

        print("[2/3] Producing video...")
        files = maker.create_video(script, fmt, run_id)

        youtube_id = None
        if upload:
            if script.get("_fallback"):
                print("[3/3] Skipping upload: the script is a placeholder because the AI call failed.")
            else:
                print("[3/3] Uploading to YouTube...")
                if uploader is None:
                    from scripts.uploader import YouTubeUploader
                    uploader = YouTubeUploader()
                title = script["title"]
                description = script.get("description", "")
                tags = script.get("tags", [])
                if fmt == "short":
                    if "#shorts" not in title.lower():
                        title = f"{title[:90]} #Shorts"
                    description = f"{description}\n\n#Shorts"
                youtube_id = uploader.upload_video(
                    files["video"],
                    {"title": title[:100], "description": description,
                     "tags": tags, "category_id": os.getenv("YOUTUBE_CATEGORY_ID", "28")},
                    visibility=visibility,
                    thumbnail=files["thumbnail"],
                )

        result = {"time": datetime.now().isoformat(timespec="seconds"), "topic": topic,
                  "format": fmt, "title": script.get("title"), "fallback": bool(script.get("_fallback")),
                  **files, "youtube_id": youtube_id}
        _log(result)
        results.append(result)
    return results
