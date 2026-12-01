# AI Content Factory

Type in a topic, headline or something you heard. The app researches it, fact-checks it,
writes a short video script, records a voiceover, makes a vertical video, and publishes it
to your social accounts once you approve it.

It's being built in phases:

| Phase | What it adds | Status |
|---|---|---|
| 1 | Dashboard, database, topic submission | ✅ Done |
| 2 | OpenAI research and fact-checking | ⏳ Next |
| 3 | Script generation (30 / 60 / 90 s) | — |
| 4 | ElevenLabs MP3 voiceover | — |
| 5 | Video rendering (FFmpeg / Creatomate) | — |
| 6 | Publishing to YouTube, Instagram, TikTok, Facebook | — |
| 7 | Approval controls, logs, retries | — |

## How the project is organised

```
dashboard/          The screen you use (Streamlit). Never sees API keys.
core/               The "manager": checks your input and runs each step in order.
database/           Saves projects and their progress in a SQLite file.
config/             Settings. Reads API keys from your private .env file.
research/           Phase 2
fact_checker/       Phase 2
script_generator/   Phase 3
audio_generator/    Phase 4
video_generator/    Phase 5
publisher/          Phase 6
tests/              Automated checks that the app works
data/               Created on first run: the database plus a folder per project
                    (research/, script/, audio/, video/, visuals/). Not committed to Git.
```

The dashboard only talks to `core/`, and `core/` talks to everything else. So if you later
want to swap one service for another (say, a different voice provider), you only change
that one folder.

## Setup (one time)

You need Python 3.10 or newer. Check by running `python3 --version` in a terminal.

1. Open a terminal in this folder.
2. Create a private Python environment, so this project's packages don't mix with others:

   ```bash
   python3 -m venv .venv
   ```

3. Turn it on. You'll need to do this each time you open a new terminal.

   ```bash
   source .venv/bin/activate
   ```

   (On Windows, run `.venv\Scripts\activate` instead.)

4. Install the packages:

   ```bash
   pip install -r requirements.txt
   ```

5. Create your private settings file:

   ```bash
   cp .env.example .env
   ```

   Phase 1 doesn't need any API keys, so you can leave it empty for now.

## Run the app

```bash
streamlit run dashboard/app.py
```

Your browser opens at http://localhost:8501. To stop the app, press `Ctrl+C` in the terminal.

## Run the tests

```bash
python -m pytest
```

## Keeping your keys safe

- Put API keys only in `.env`. That file is listed in `.gitignore`, so Git never commits it.
- The dashboard shows only whether a key is set (🟢 or ⚪). It never shows the key itself.
- Never paste a key into the code or into the topic box.
