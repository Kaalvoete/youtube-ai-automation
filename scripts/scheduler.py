#!/usr/bin/env python3
"""
Daily Scheduler - picks the next topic and produces + uploads videos on a timer.

Topics come from config/prompts.txt in order, skipping ones already made
(tracked in logs/videos.jsonl). When the list runs out and AUTO_TOPICS=true,
Claude writes fresh topics into config/prompts_auto.txt.
"""

import os
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import schedule
from dotenv import load_dotenv

load_dotenv()

PROMPT_FILE = Path("config/prompts.txt")
AUTO_FILE = Path("config/prompts_auto.txt")


def _read_topics(path: Path) -> List[str]:
    if not path.exists():
        return []
    topics = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Accept "Type | Topic | Duration" or a plain topic per line
        parts = [p.strip() for p in line.split("|")]
        topics.append(parts[1] if len(parts) >= 2 else parts[0])
    return topics


def formats_from_env() -> List[str]:
    raw = os.getenv("FORMATS", "short,long")
    fmts = [f.strip().lower() for f in raw.split(",") if f.strip()]
    fmts = ["short" if f.startswith("short") else "long" for f in fmts]
    return fmts or ["short", "long"]


class VideoScheduler:
    def __init__(self):
        times = os.getenv("UPLOAD_TIMES") or os.getenv("DAILY_UPLOAD_TIME", "09:00")
        self.times = [t.strip() for t in times.split(",") if t.strip()]
        self.formats = formats_from_env()
        self.auto_topics = os.getenv("AUTO_TOPICS", "true").lower() == "true"

    def next_topic(self) -> Optional[str]:
        from scripts.pipeline import past_titles

        done = {t.lower() for t in past_titles()}
        for topic in _read_topics(PROMPT_FILE) + _read_topics(AUTO_FILE):
            if topic.lower() not in done:
                return topic

        if not self.auto_topics:
            return None

        print("Topic list used up - asking the AI for new topics...")
        from scripts.script_generator import ScriptGenerator
        fresh = ScriptGenerator().generate_topics(15, avoid=list(done))
        fresh = [t for t in fresh if t.lower() not in done]
        if not fresh:
            return None
        with open(AUTO_FILE, "a", encoding="utf-8") as f:
            f.write("".join(f"{t}\n" for t in fresh))
        return fresh[0]

    def run_once(self, upload: bool = True):
        from scripts.pipeline import produce

        print(f"\n📹 Run started {datetime.now():%Y-%m-%d %H:%M:%S}")
        topic = self.next_topic()
        if not topic:
            print("❌ No topics left. Add lines to config/prompts.txt or set AUTO_TOPICS=true.")
            return
        try:
            produce(topic, self.formats, upload=upload)
        except Exception as e:
            print(f"❌ Run failed: {e}")

    def schedule_daily_uploads(self):
        for t in self.times:
            schedule.every().day.at(t).do(self.run_once)
        print(f"✅ Scheduler started: {', '.join(self.formats)} at {', '.join(self.times)} daily.")
        print("Press Ctrl+C to stop.\n")
        while True:
            schedule.run_pending()
            time.sleep(30)
