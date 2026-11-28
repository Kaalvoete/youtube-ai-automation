#!/usr/bin/env python3
"""
Voiceover - turns narration text into speech plus word timings for captions.

Providers (TTS_PROVIDER in .env):
  edge        - free Microsoft Edge neural voices via edge-tts (default, no key)
  elevenlabs  - ElevenLabs API (ELEVENLABS_API_KEY), more natural voices
"""

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import List, Tuple

import requests
from dotenv import load_dotenv

load_dotenv()

Word = Tuple[float, float, str]  # (start_seconds, end_seconds, text)

FALLBACK_VOICES = ["en-US-BrianMultilingualNeural", "en-US-ChristopherNeural",
                   "en-US-EmmaMultilingualNeural", "en-US-GuyNeural"]


def audio_duration(path: Path) -> float:
    """Length of an audio/video file in seconds, via ffprobe."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {result.stderr[-300:]}")
    return float(json.loads(result.stdout)["format"]["duration"])


class Voiceover:
    def __init__(self):
        self.provider = os.getenv("TTS_PROVIDER", "edge").strip().lower()
        self.edge_voice = os.getenv("TTS_VOICE", "en-US-BrianMultilingualNeural")
        self.edge_rate = os.getenv("TTS_RATE", "+8%")
        self.eleven_key = os.getenv("ELEVENLABS_API_KEY", "")
        self.eleven_voice = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
        self.eleven_model = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

        if self.provider == "elevenlabs" and (not self.eleven_key or self.eleven_key.startswith("your_")):
            print("ELEVENLABS_API_KEY not set - using free edge-tts voice instead")
            self.provider = "edge"

    def synthesize(self, text: str, out_path: Path) -> Tuple[float, List[Word]]:
        """
        Write speech for `text` to out_path (mp3).
        Returns (duration_seconds, word_timings). Word timings may be estimated.
        """
        out_path = Path(out_path)
        if self.provider == "elevenlabs":
            self._elevenlabs(text, out_path)
            words = []
        else:
            words = self._edge_with_fallback(text, out_path)

        duration = audio_duration(out_path)
        if not words:
            words = self._estimate_words(text, duration)
        return duration, words

    def _edge_with_fallback(self, text: str, out_path: Path) -> List[Word]:
        """Edge voices occasionally stop responding; fall back to other voices."""
        import edge_tts

        voices = [self.edge_voice] + [v for v in FALLBACK_VOICES if v != self.edge_voice]
        last_error = None
        for voice in voices:
            try:
                words = asyncio.run(self._edge(text, out_path, voice))
                if voice != self.edge_voice:
                    print(f"  voice {self.edge_voice} unavailable, used {voice}")
                    self.edge_voice = voice  # keep the same voice for the rest of the video
                return words
            except edge_tts.exceptions.NoAudioReceived as e:
                last_error = e
        raise RuntimeError(f"No Edge voice returned audio: {last_error}")

    async def _edge(self, text: str, out_path: Path, voice: str) -> List[Word]:
        import edge_tts

        communicate = edge_tts.Communicate(
            text, voice, rate=self.edge_rate, boundary="WordBoundary"
        )
        words: List[Word] = []
        with open(out_path, "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 1e7  # 100-nanosecond units
                    end = start + chunk["duration"] / 1e7
                    words.append((start, end, chunk["text"]))
        return words

    def _elevenlabs(self, text: str, out_path: Path):
        response = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{self.eleven_voice}",
            headers={"xi-api-key": self.eleven_key, "Content-Type": "application/json"},
            json={"text": text, "model_id": self.eleven_model},
            timeout=120,
        )
        if response.status_code != 200:
            raise RuntimeError(f"ElevenLabs error {response.status_code}: {response.text[:300]}")
        out_path.write_bytes(response.content)

    @staticmethod
    def _estimate_words(text: str, duration: float) -> List[Word]:
        """Spread words over the clip, weighted by length, when timings are unknown."""
        tokens = text.split()
        if not tokens:
            return []
        weights = [len(t) + 2 for t in tokens]
        scale = duration / sum(weights)
        words, t = [], 0.0
        for token, w in zip(tokens, weights):
            words.append((t, t + w * scale, token))
            t += w * scale
        return words
