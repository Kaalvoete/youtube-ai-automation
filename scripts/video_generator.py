#!/usr/bin/env python3
"""
Video Generator - builds a finished faceless video from a scene script.

For every scene: voiceover (scripts/voiceover.py) + a visual, trimmed to the
length of the narration. Scenes are joined, captions are burned in from the
word timings, background music is mixed under the voice, and a thumbnail is
rendered.

Visual backends (VIDEO_BACKEND in .env):
  higgsfield        AI video clip per scene (Higgsfield, Seedance 2.0 by default).
                    At most HIGGSFIELD_MAX_CLIPS clips are generated; later scenes reuse them.
  higgsfield-image  AI still image per scene with a slow Ken Burns zoom (cheaper).
  hybrid            AI video for the first HIGGSFIELD_MAX_CLIPS scenes (the hook),
                    AI images for the rest. Best quality per credit.
  slideshow         Text cards with a zoom. Free, no API needed.
Default: higgsfield when HF_KEY is set, otherwise slideshow.
"""

import math
import os
import random
import shutil
import subprocess
import unicodedata
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from dotenv import load_dotenv

from scripts.voiceover import Voiceover, Word

load_dotenv()

BOLD_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

FPS = 30
RESOLUTIONS = {"short": (1080, 1920), "long": (1920, 1080)}
ASPECTS = {"short": "9:16", "long": "16:9"}
BACKENDS = ("higgsfield", "higgsfield-image", "hybrid", "slideshow")


class VideoGenerationError(RuntimeError):
    pass


def _font(size: int):
    for path in BOLD_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _clean(text: str) -> str:
    """Drop emoji / symbols the fonts can't draw."""
    kept = "".join(c for c in text if unicodedata.category(c) != "So" and ord(c) < 0x10000)
    return " ".join(kept.split())


def _higgsfield_configured() -> bool:
    return bool(os.getenv("HF_KEY") or (os.getenv("HF_API_KEY") and os.getenv("HF_API_SECRET")))


def _run(cmd: List[str], cwd: Optional[Path] = None, timeout: int = 900):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except FileNotFoundError:
        raise VideoGenerationError("FFmpeg not found. Install it from https://ffmpeg.org/download.html")
    except subprocess.TimeoutExpired:
        raise VideoGenerationError(f"FFmpeg timed out after {timeout}s")
    if result.returncode != 0:
        raise VideoGenerationError(f"FFmpeg failed: {result.stderr[-800:]}")


class VideoGenerator:
    def __init__(self, output_dir: str = "output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)

        backend = os.getenv("VIDEO_BACKEND", "").strip().lower()
        if not backend:
            backend = "higgsfield" if _higgsfield_configured() else "slideshow"
        if backend not in BACKENDS:
            raise ValueError(f"Unknown VIDEO_BACKEND '{backend}'. Use one of: {', '.join(BACKENDS)}")
        if backend != "slideshow" and not _higgsfield_configured():
            print(f"VIDEO_BACKEND={backend} needs HF_KEY in .env - using the free slideshow instead")
            backend = "slideshow"
        self.backend = backend

        self.hf_video_model = os.getenv("HIGGSFIELD_MODEL", "bytedance/seedance-2.0/text-to-video")
        self.hf_image_model = os.getenv("HIGGSFIELD_IMAGE_MODEL", "higgsfield-ai/soul/v2/standard")
        self.hf_resolution = os.getenv("HIGGSFIELD_RESOLUTION", "720p")
        self.hf_max_clips = max(1, int(os.getenv("HIGGSFIELD_MAX_CLIPS", "4")))
        self.hf_style = os.getenv("VISUAL_STYLE", "cinematic, high detail, modern tech aesthetic")

        self.voice = Voiceover()
        self.music_dir = Path(os.getenv("MUSIC_DIR", "assets/music"))
        self.music_volume = float(os.getenv("MUSIC_VOLUME", "0.12"))
        self.captions = os.getenv("CAPTIONS", "true").lower() != "false"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_video(self, script: Dict, fmt: str, video_id: str) -> Dict[str, str]:
        """
        Build a finished video. fmt is "short" or "long".
        Returns {"video": path, "thumbnail": path}.
        """
        fmt = "short" if fmt.startswith("short") else "long"
        scenes = script.get("scenes") or []
        if not scenes:
            raise VideoGenerationError("Script has no scenes")

        work = self.output_dir / f"{video_id}_{fmt}_work"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        size = RESOLUTIONS[fmt]
        print(f"[{fmt.upper()}] {len(scenes)} scenes, visuals: {self.backend}, voice: {self.voice.provider}")

        # 1. Voiceover per scene
        durations, words_all, offset = [], [], 0.0
        for i, scene in enumerate(scenes):
            audio = work / f"voice_{i:02d}.mp3"
            dur, words = self.voice.synthesize(scene["narration"], audio)
            dur += 0.25  # small breath between scenes
            durations.append(dur)
            words_all += [(s + offset, e + offset, w) for s, e, w in words]
            offset += dur
        print(f"  voiceover: {offset:.0f}s total")

        # 2. Visual + voice per scene
        segments = []
        clip_cache: List[Path] = []
        for i, (scene, dur) in enumerate(zip(scenes, durations)):
            print(f"  scene {i + 1}/{len(scenes)} ({dur:.1f}s)")
            visual, is_video = self._visual_for_scene(i, scene, dur, fmt, work, clip_cache)
            seg = work / f"seg_{i:02d}.mp4"
            self._render_segment(visual, is_video, work / f"voice_{i:02d}.mp3", dur, size, seg)
            segments.append(seg)

        # 3. Join, captions, music
        joined = work / "joined.mp4"
        concat_list = work / "segments.txt"
        concat_list.write_text("".join(f"file '{s.name}'\n" for s in segments), encoding="utf-8")
        _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list.name,
              "-c", "copy", joined.name], cwd=work)

        final = self.output_dir / f"{fmt}_{video_id}.mp4"
        self._finish(joined, words_all, fmt, work, final)

        # 4. Thumbnail
        thumb = self.output_dir / f"{fmt}_{video_id}_thumb.jpg"
        self._thumbnail(segments[0], script.get("thumbnail_text") or script.get("title", ""), thumb, work)

        if os.getenv("KEEP_WORK_FILES", "false").lower() != "true":
            shutil.rmtree(work, ignore_errors=True)

        print(f"✅ {fmt} video: {final}")
        return {"video": str(final), "thumbnail": str(thumb)}

    # Backwards-compatible wrappers
    def create_shorts_video(self, script: Dict, video_id: str = "1") -> str:
        return self.create_video(script, "short", video_id)["video"]

    def create_longform_video(self, script: Dict, video_id: str = "1") -> str:
        return self.create_video(script, "long", video_id)["video"]

    # ------------------------------------------------------------------
    # Visuals
    # ------------------------------------------------------------------

    def _visual_for_scene(self, i: int, scene: Dict, dur: float, fmt: str,
                          work: Path, clip_cache: List[Path]) -> Tuple[Path, bool]:
        prompt = f"{scene.get('visual') or scene.get('narration')}. {self.hf_style}"

        if self.backend == "slideshow":
            return self._text_card(scene.get("on_screen") or scene["narration"], fmt, work / f"card_{i:02d}.png"), False

        if self.backend == "higgsfield-image" or (self.backend == "hybrid" and i >= self.hf_max_clips):
            return self._higgsfield_image(prompt, work / f"img_{i:02d}.png"), False

        # higgsfield / hybrid video
        if i < self.hf_max_clips:
            seconds = max(4, min(15, math.ceil(dur)))
            clip = self._higgsfield_video(prompt, seconds, ASPECTS[fmt], work / f"clip_{i:02d}.mp4")
            clip_cache.append(clip)
            return clip, True
        return clip_cache[i % len(clip_cache)], True

    def _hf_subscribe(self, model: str, arguments: Dict) -> Dict:
        try:
            import higgsfield_client
        except ImportError:
            raise VideoGenerationError("Install the Higgsfield SDK: pip install higgsfield-client")
        try:
            return higgsfield_client.subscribe(model, arguments=arguments) or {}
        except Exception as e:
            raise VideoGenerationError(f"Higgsfield request to {model} failed: {e}")

    def _higgsfield_video(self, prompt: str, seconds: int, aspect: str, out: Path) -> Path:
        result = self._hf_subscribe(self.hf_video_model, {
            "prompt": prompt,
            "duration": seconds,
            "aspect_ratio": aspect,
            "resolution": self.hf_resolution,
            "generate_audio": False,  # narration replaces clip audio
        })
        url = (result.get("video") or {}).get("url")
        if not url:
            raise VideoGenerationError(f"Higgsfield returned no video (status: {result.get('status', 'unknown')})")
        urllib.request.urlretrieve(url, out)
        return out

    def _higgsfield_image(self, prompt: str, out: Path) -> Path:
        result = self._hf_subscribe(self.hf_image_model, {"prompt": prompt})
        images = result.get("images") or []
        if not images or not images[0].get("url"):
            raise VideoGenerationError(f"Higgsfield returned no image (status: {result.get('status', 'unknown')})")
        urllib.request.urlretrieve(images[0]["url"], out)
        return out

    def _text_card(self, text: str, fmt: str, out: Path) -> Path:
        w, h = RESOLUTIONS[fmt]
        top, bottom = random.choice([((18, 18, 40), (60, 20, 80)), ((10, 30, 50), (20, 90, 110)),
                                     ((40, 10, 20), (120, 40, 20)), ((15, 25, 15), (30, 100, 60))])
        img = Image.new("RGB", (w, h))
        draw = ImageDraw.Draw(img)
        for y in range(h):
            t = y / h
            draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
        # Upper third, so the burned-in captions below stay readable.
        self._draw_centered(draw, _clean(text).upper(), (w, h), int(w * 0.09), max_chars=14,
                            center_y=int(h * 0.32))
        img.save(out)
        return out

    # ------------------------------------------------------------------
    # Assembly
    # ------------------------------------------------------------------

    def _render_segment(self, visual: Path, is_video: bool, audio: Path, dur: float,
                        size: Tuple[int, int], out: Path):
        w, h = size
        fit = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
        if is_video:
            inputs = ["-stream_loop", "-1", "-i", str(visual)]
            vf = f"{fit},fps={FPS},format=yuv420p"
        else:
            frames = int(dur * FPS) + 1
            zoom_in = random.random() < 0.5
            z = "min(zoom+0.0008,1.15)" if zoom_in else "if(eq(on,0),1.15,max(zoom-0.0008,1))"
            inputs = ["-loop", "1", "-i", str(visual)]
            vf = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
                  f"zoompan=z='{z}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={FPS},"
                  f"format=yuv420p")
        _run(["ffmpeg", "-y", *inputs, "-i", str(audio),
              "-map", "0:v", "-map", "1:a", "-vf", vf, "-af", "apad",
              "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
              "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k", str(out)])

    def _finish(self, joined: Path, words: List[Word], fmt: str, work: Path, final: Path):
        cmd = ["ffmpeg", "-y", "-i", joined.name]
        music = self._pick_music()
        if music:
            cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]

        vf = None
        if self.captions and words:
            (work / "captions.srt").write_text(self._srt(words, 3 if fmt == "short" else 5), encoding="utf-8")
            style = ("FontName=Arial,Bold=1,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                     "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=70" if fmt == "short" else
                     "FontName=Arial,Bold=1,FontSize=13,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                     "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=20")
            vf = f"subtitles=captions.srt:force_style='{style}'"

        if music:
            cmd += ["-filter_complex",
                    f"[1:a]volume={self.music_volume}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                    "-map", "0:v", "-map", "[a]"]
        else:
            cmd += ["-map", "0:v", "-map", "0:a"]
        if vf:
            cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "20"]
        else:
            cmd += ["-c:v", "copy"]
        cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                str(final.resolve())]
        _run(cmd, cwd=work)

    @staticmethod
    def _srt(words: List[Word], per_line: int) -> str:
        def ts(t: float) -> str:
            ms = int(round(t * 1000))
            return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

        lines = []
        for n, i in enumerate(range(0, len(words), per_line), 1):
            group = words[i:i + per_line]
            text = " ".join(_clean(w) for _, _, w in group).strip()
            if text:
                lines.append(f"{n}\n{ts(group[0][0])} --> {ts(group[-1][1])}\n{text.upper()}\n")
        return "\n".join(lines)

    def _pick_music(self) -> Optional[Path]:
        if not self.music_dir.is_dir():
            return None
        tracks = [p for p in self.music_dir.iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")]
        return random.choice(tracks) if tracks else None

    # ------------------------------------------------------------------
    # Thumbnail
    # ------------------------------------------------------------------

    def _thumbnail(self, first_segment: Path, text: str, out: Path, work: Path):
        still = work / "thumb_bg.png"
        bg = None
        if self.backend != "slideshow":  # slideshow frames already contain text
            try:
                _run(["ffmpeg", "-y", "-ss", "1", "-i", str(first_segment), "-frames:v", "1", str(still)])
                bg = Image.open(still).convert("RGB")
            except VideoGenerationError:
                pass
        if bg is None:
            bg = Image.open(self._text_card("", "long", work / "thumb_card.png")).convert("RGB")

        # cover-crop to 1280x720
        target = (1280, 720)
        scale = max(target[0] / bg.width, target[1] / bg.height)
        bg = bg.resize((int(bg.width * scale) + 1, int(bg.height * scale) + 1))
        left, top = (bg.width - target[0]) // 2, (bg.height - target[1]) // 2
        bg = bg.crop((left, top, left + target[0], top + target[1]))
        bg = ImageEnhance.Brightness(bg).enhance(0.55)

        draw = ImageDraw.Draw(bg)
        self._draw_centered(draw, _clean(text).upper(), target, 120, max_chars=12,
                            fill=(255, 221, 0), stroke=8)
        bg.save(out, quality=92)

    @staticmethod
    def _draw_centered(draw, text: str, size: Tuple[int, int], font_size: int, max_chars: int,
                       fill=(255, 255, 255), stroke: int = 6, center_y: Optional[int] = None):
        font = _font(font_size)
        lines, current = [], []
        for word in text.split():
            if current and len(" ".join(current + [word])) > max_chars:
                lines.append(" ".join(current))
                current = [word]
            else:
                current.append(word)
        if current:
            lines.append(" ".join(current))
        line_h = int(font_size * 1.15)
        y = (center_y if center_y is not None else size[1] // 2) - line_h * len(lines) // 2
        for line in lines:
            box = draw.textbbox((0, 0), line, font=font, stroke_width=stroke)
            x = (size[0] - (box[2] - box[0])) // 2
            draw.text((x, y), line, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
            y += line_h
