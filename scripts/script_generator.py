#!/usr/bin/env python3
"""
AI Script Generator - Writes faceless-channel scripts as a list of scenes.

Each scene has:
  narration  - what the voiceover says
  visual     - a prompt for the AI video/image generator (no people talking to camera)
  on_screen  - 2-6 words shown big when there is no AI visual

Supports: Anthropic Claude (default), OpenAI, Cohere.
"""

import json
import os
import re
from typing import Dict, List

from dotenv import load_dotenv

load_dotenv()

FORMATS = {
    # words per minute of narration is ~150
    "short": {"seconds": 50, "words": "110-130", "scenes": "4-6"},
    "long": {"seconds": 300, "words": "700-800", "scenes": "12-20"},
}


class ScriptGenerator:
    """
    Generates faceless YouTube scripts for the configured niche
    """

    def __init__(self, api_provider: str = None):
        self.api_provider = api_provider or os.getenv("AI_PROVIDER", "anthropic")
        self.model = os.getenv("AI_MODEL", "")
        self.niche = os.getenv("NICHE", "AI & Automation Hacks")
        self.language = os.getenv("TARGET_LANGUAGE", "en")
        self.client = None
        self.setup_client()

    def setup_client(self):
        """Initialize API client"""
        if self.api_provider == "openai":
            key = os.getenv("OPENAI_API_KEY")
            if not key:
                print("Warning: OPENAI_API_KEY not set in .env")
                return
            try:
                import openai
                self.client = openai.OpenAI(api_key=key)
            except ImportError:
                print("Install openai: pip install openai")

        elif self.api_provider == "anthropic":
            key = os.getenv("ANTHROPIC_API_KEY")
            if not key:
                print("Warning: ANTHROPIC_API_KEY not set in .env")
                return
            try:
                from anthropic import Anthropic
                self.client = Anthropic(api_key=key)
            except ImportError:
                print("Install anthropic: pip install anthropic")

        elif self.api_provider == "cohere":
            key = os.getenv("COHERE_API_KEY")
            if not key:
                print("Warning: COHERE_API_KEY not set in .env")
                return
            try:
                import cohere
                self.client = cohere.Client(key)
            except ImportError:
                print("Install cohere: pip install cohere")

    # ------------------------------------------------------------------
    # LLM call
    # ------------------------------------------------------------------

    def _complete(self, system_prompt: str, user_message: str) -> str:
        if not self.client:
            raise RuntimeError(f"No API client for provider '{self.api_provider}' (check your API key)")

        if self.api_provider == "anthropic":
            response = self.client.messages.create(
                model=self.model or "claude-haiku-5-5",
                max_tokens=16000,
                output_config={"effort": "low"},
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}],
            )
            if response.stop_reason == "refusal":
                raise RuntimeError("Claude declined this request")
            # Current models can return thinking blocks before the text.
            return "".join(b.text for b in response.content if b.type == "text")

        if self.api_provider == "openai":
            response = self.client.chat.completions.create(
                model=self.model or "gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            )
            return response.choices[0].message.content

        if self.api_provider == "cohere":
            response = self.client.chat(message=user_message, preamble=system_prompt)
            return response.text

        raise RuntimeError(f"Unknown AI_PROVIDER: {self.api_provider}")

    @staticmethod
    def _extract_json(text: str):
        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if fenced:
            text = fenced.group(1)
        match = re.search(r"[\[{].*[\]}]", text, re.DOTALL)
        if not match:
            raise ValueError("No JSON found in model response")
        return json.loads(match.group())

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------

    def generate_script(self, prompt: str, fmt: str = "long") -> Dict:
        """
        Write a script for one video.

        Args:
            prompt: topic, e.g. "ChatGPT hack to save 5 hours"
            fmt: "short" (vertical, under 60s) or "long" (about 5 minutes)

        Returns a dict with title, description, tags, thumbnail_text and scenes.
        If the API fails, returns a placeholder marked "_fallback": True, which
        the pipeline refuses to upload.
        """
        fmt = "short" if fmt.startswith("short") else "long"
        spec = FORMATS[fmt]

        system_prompt = f"""You write scripts for a faceless YouTube channel about {self.niche}.
There is no presenter on camera: an AI voice narrates over AI-generated b-roll.
Write in language code "{self.language}".

This is a {"YouTube Short (vertical, under 60 seconds)" if fmt == "short" else "long-form video of about 5 minutes"}.
Total narration: {spec["words"]} words, split into {spec["scenes"]} scenes.

Rules for the narration:
- Open with a hook in the first sentence that creates curiosity or promises a concrete payoff.
- Be specific: name real tools, real steps, real numbers. No filler, no "in today's video".
- Short spoken sentences. Write numbers and symbols the way they should be spoken.
- {"End with a one-line loop back to the hook." if fmt == "short" else "End with a quick recap and ask viewers to subscribe."}

Rules for each scene's visual:
- A prompt for an AI video generator: what is on screen, camera movement, lighting, style.
- No readable text, no logos, no real people's faces talking to camera.

Respond with only JSON in this shape:
{{
  "title": "under 60 characters, curiosity-driven, no clickbait lies",
  "description": "2-3 sentence YouTube description with keywords, then 3-5 hashtags",
  "tags": ["10-15 tags"],
  "thumbnail_text": "2-4 punchy words for the thumbnail",
  "scenes": [
    {{"narration": "...", "visual": "...", "on_screen": "2-6 words"}}
  ]
}}"""

        try:
            data = self._extract_json(self._complete(system_prompt, f"Topic: {prompt}"))
            scenes = [
                s for s in data.get("scenes", [])
                if isinstance(s, dict) and str(s.get("narration", "")).strip()
            ]
            if not scenes:
                raise ValueError("Script came back without scenes")
            data["scenes"] = scenes
            data["format"] = fmt
            data.setdefault("title", prompt[:60])
            data.setdefault("description", "")
            data.setdefault("tags", [])
            data.setdefault("thumbnail_text", data["title"])
            return data
        except Exception as e:
            print(f"Error generating script: {e}")
            return self._generate_template(prompt, fmt)

    def generate_topics(self, count: int = 10, avoid: List[str] = None) -> List[str]:
        """Ask the model for fresh video topics in the niche."""
        avoid = avoid or []
        system_prompt = (
            f"You plan content for a faceless YouTube channel about {self.niche}. "
            "Suggest specific, searchable video topics people actually want "
            "(a concrete tool, workflow or result in each). Respond with only a JSON array of strings."
        )
        recent = "\n".join(f"- {t}" for t in avoid[-50:]) or "(none)"
        try:
            topics = self._extract_json(self._complete(
                system_prompt, f"Give {count} new topics. Do not repeat these recent ones:\n{recent}"
            ))
            return [t for t in topics if isinstance(t, str) and t.strip()]
        except Exception as e:
            print(f"Error generating topics: {e}")
            return []

    def _generate_template(self, prompt: str, fmt: str) -> Dict:
        """Placeholder used when the API is unavailable. Never uploaded."""
        return {
            "_fallback": True,
            "format": fmt,
            "title": prompt[:60],
            "description": f"Learn about {prompt}.",
            "tags": ["AI", "automation", "productivity"],
            "thumbnail_text": prompt[:30],
            "scenes": [
                {"narration": f"Here is something most people don't know about {prompt}.",
                 "visual": "Close-up of a laptop screen glowing in a dark modern office, slow push-in, cinematic lighting",
                 "on_screen": "Most people miss this"},
                {"narration": "It takes less than five minutes to set up, and it saves hours every week.",
                 "visual": "Hands typing on a keyboard, shallow depth of field, soft blue light",
                 "on_screen": "5 minutes to set up"},
                {"narration": "Follow for more tools that do the boring work for you.",
                 "visual": "Holographic charts rising above a desk, smooth camera orbit",
                 "on_screen": "Follow for more"},
            ],
        }


if __name__ == "__main__":
    generator = ScriptGenerator()
    print(json.dumps(generator.generate_script("ChatGPT hack to save 5 hours per week", "short"), indent=2))
