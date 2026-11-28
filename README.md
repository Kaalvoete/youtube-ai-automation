# 🎬 Faceless YouTube Channel Generator

Give it a niche. It writes the script, records the voiceover, generates the visuals, edits the video with captions and music, makes a thumbnail and uploads it. You get a Short and a long-form video every day.

```
topic ─► Claude script (scenes) ─► AI voiceover ─► Higgsfield visual per scene
      ─► captions + music ─► thumbnail ─► YouTube (Short + long-form)
```

## What you get per topic

| | Short | Long-form |
|---|---|---|
| Format | 1080×1920, under 60 s | 1920×1080, about 5 min |
| Script | hook, 4-6 scenes, loop ending | hook, 12-20 scenes, recap + CTA |
| Voice | free Edge neural voice, or ElevenLabs | same |
| Visuals | Higgsfield AI video / images, or free text cards | same |
| Captions | word-timed, burned in | same |
| Extras | `#Shorts` tagging | custom thumbnail |

## Quick start

```bash
git clone https://github.com/Kaalvoete/youtube-ai-automation.git
cd youtube-ai-automation
pip install -r requirements.txt     # Python 3.10+
python main.py setup                # writes .env, checks FFmpeg, explains YouTube login
python main.py test                 # offline: makes output/short_test.mp4 with free tools
```

You also need [FFmpeg](https://ffmpeg.org/download.html) on your PATH.

## Make videos

```bash
# One topic, both formats, keep it private while you check quality
python main.py create -p "3 free AI tools that replace Photoshop" --upload --visibility private

# Just a Short, no upload
python main.py create -p "Automate your inbox with Gmail filters + ChatGPT" --format short

# Next topic from config/prompts.txt, both formats, upload
python main.py run-once

# Run every day at UPLOAD_TIMES (leave it running, or use Task Scheduler / cron with run-once)
python main.py schedule
```

Finished files go to `output/`. Every video is logged in `logs/videos.jsonl`, and the scheduler uses that log so it never repeats a topic.

## Keys and costs

| Service | Needed for | Cost |
|---|---|---|
| [Anthropic](https://console.anthropic.com) | scripts and topic ideas | pay per use; the default Haiku model costs a fraction of a cent per script |
| [Higgsfield](https://console.higgsfield.ai) | AI visuals | credits per clip/image; see below |
| Edge TTS | voiceover | free, no key |
| [ElevenLabs](https://elevenlabs.io) | nicer voices (optional) | free tier, then paid |
| YouTube Data API | uploads | free (daily quota covers about 6 uploads) |

### Controlling Higgsfield spend

`VIDEO_BACKEND` decides what each scene's visual is:

- `hybrid` (recommended): AI video for the first `HIGGSFIELD_MAX_CLIPS` scenes, where viewers decide to stay, then AI images with a slow zoom for the rest.
- `higgsfield`: AI video only. Scenes past `HIGGSFIELD_MAX_CLIPS` reuse earlier clips.
- `higgsfield-image`: AI images only. The cheapest AI option.
- `slideshow`: text cards. Free.

Seedance 2.0 clips are 4-15 seconds, and each clip is sized to its scene's narration. To check what a request costs on your account, POST the same body to `https://api.higgsfield.ai/estimate/<model-id>` (see [billing docs](https://docs.higgsfield.ai/docs/concepts/billing-and-retention.md)). Failed or moderated requests are not charged.

## YouTube upload login (one time)

1. [Google Cloud Console](https://console.cloud.google.com): create a project and enable **YouTube Data API v3**.
2. Set up the **OAuth consent screen** (External), and add your Google account as a test user.
3. Go to **Credentials → OAuth client ID → Desktop app**, download the JSON and save it as `youtube_credentials.json` in the project folder.
4. The first upload opens a browser to sign in. The token is saved to `youtube_token.json`, so later runs need no browser.

Custom thumbnails only work on a [verified channel](https://www.youtube.com/verify). Without one, the video still uploads with YouTube's automatic thumbnail.

## Make it yours

Everything is in `.env`, and `.env.example` documents each setting. The ones that matter most:

- `NICHE`: every script and topic is written for this.
- `config/prompts.txt`: your topic queue, one per line. With `AUTO_TOPICS=true`, Claude adds new topics when the queue runs out.
- `TTS_VOICE`: run `edge-tts --list-voices` to hear the options.
- `VISUAL_STYLE`: added to every visual prompt, for a consistent look.
- `assets/music/`: drop in royalty-free tracks. One is mixed under each video.
- `AI_MODEL`: switch to `claude-sonnet-5-5` or `claude-opus-5-5` for better scripts.

## Project layout

```
main.py                    CLI: create, run-once, schedule, test, setup
scripts/pipeline.py        topic -> script -> video -> upload
scripts/script_generator.py  scene scripts and topic ideas (Claude / OpenAI / Cohere)
scripts/voiceover.py       Edge TTS or ElevenLabs, with word timings
scripts/video_generator.py visuals, editing, captions, music, thumbnail
scripts/uploader.py        YouTube OAuth, upload, thumbnail
scripts/scheduler.py       daily runs and the topic queue
```

## Play by YouTube's rules

YouTube's monetization policy targets "inauthentic" mass-produced content. Channels that pass review add real value: accurate, specific information and a consistent point of view. Use a good model, check scripts in `--visibility private` before you go fully automatic, and when asked at upload, disclose realistic AI-generated footage in YouTube Studio.
