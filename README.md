# ItihasXNews — 100% Free Autonomous Instagram History + News AI Agent

Ek complete AI agent jo **₹0 kharch** mein:
1. **Trending Research karta hai** — Google Trends India RSS + Google News India RSS + Wikipedia "On This Day" + Wikipedia deep extracts
2. **Hindi Voiceover + Hinglish Captions script likhta hai** — Gemini Free Tier (`gemini-2.5-flash`) / Groq Free Tier / Zero-key offline fallback
3. **Natural Hindi Voiceover banata hai** — Microsoft Edge Neural TTS (`edge-tts`: `hi-IN-MadhurNeural` / `hi-IN-SwaraNeural`)
4. **2D + 2.5D Mix Reel Render karta hai** (`1080×1920`, `30fps`) — Wikimedia archival photos, animated history timelines, breaking news cards, stat callouts, Ken Burns zoom/pan, floating particles, copyright-free cinematic background score, aur **word-by-word highlighted Roman Hinglish captions**
5. **Instagram par auto-upload karta hai** — Official **Instagram Graph API** (ban-safe) + **Cloudinary Free Tier** (temporary host, upload ke baad auto-delete)
6. **Roz khud chalta hai** — **GitHub Actions** cron schedule (PC off ho tab bhi roz 2 baar khud upload karega!)

## Quick Start (Local Test)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# 1. Check setup
python main.py --check

# 2. Dekho aaj ke trending History + News topics
python main.py --list-trends

# 3. Bina kisi API key ke sample Reel banao (fast preview)
python main.py --dry-run --fast

# 4. Full HD 1080x1920 Reel banao
python main.py --dry-run

# 5. Apne custom topic par Reel banao
python main.py --topic "ISRO Chandrayaan-3 History" --dry-run

# 6. Full automatic Instagram upload (keys set hone ke baad)
python main.py --upload
```

## Full Free Auto-Upload Setup
Step-by-step guide dekho: [`SETUP_FREE_INSTAGRAM.md`](./SETUP_FREE_INSTAGRAM.md)

## Voice Change Karna Hai?
`.env` ya GitHub Secrets mein `TTS_VOICE` badlo:
- Male Hindi (Documentary tone): `hi-IN-MadhurNeural`
- Female Hindi (Crisp explainer): `hi-IN-SwaraNeural`

## Files Structure
- `main.py` — CLI entrypoint
- `config.py` — Configuration & theme palette
- `agent/researcher.py` — Free trending discovery + Wikipedia deep research
- `agent/scriptwriter.py` — Hindi narration + Hinglish captions + scene storyboard
- `agent/visuals.py` — Wikimedia archival photos + optional Pollinations AI + procedural 2D backdrops
- `agent/voiceover.py` — Free `edge-tts` Hindi speech + Hinglish word timing sync
- `agent/music.py` — Copyright-free procedural cinematic background score & whoosh SFX
- `agent/renderer.py` — 2D + 2.5D Mix FFmpeg video renderer (`1080×1920`)
- `agent/uploader.py` — Cloudinary temp host + Official Instagram Graph API uploader
- `.github/workflows/daily_reel.yml` — Free automatic daily scheduler
