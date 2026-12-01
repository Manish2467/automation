# AI Content Factory

Type in a topic, headline or something you heard. The app researches it, fact-checks it,
writes a short video script, records a voiceover, makes a vertical video, and publishes it
to your social accounts once you approve it.

It's being built in phases:

| Phase | What it adds | Status |
|---|---|---|
| 1 | Dashboard, database, topic submission | ✅ Done |
| 2 | Research and fact-checking — free (Groq/Gemini + Tavily/Wikipedia); OpenAI/Claude optional | ✅ Built (live test pending your free keys) |
| 3 | Script generation (30 / 60 / 90 s) | ⏳ Next |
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
llm/                Free chat AIs (Groq, Gemini) through one shared client
research/           Web research: free search (Tavily, Wikipedia) or OpenAI/Claude built-in search
fact_checker/       Claim-by-claim verdicts + safety rules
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

   Open `.env` in a text editor and paste your keys (no spaces, no quotes).
   **Everything below is free — no credit card needed.** You need at least one AI key:

   | Key | What it's for | Where to get it (free) |
   |---|---|---|
   | `GROQ_API_KEY` | Main AI | https://console.groq.com/keys |
   | `GEMINI_API_KEY` | Backup AI | https://aistudio.google.com/apikey |
   | `TAVILY_API_KEY` | Web search, 1,000/month | https://app.tavily.com |

   Without a Tavily key the app searches Wikipedia instead (free, no key). Wikipedia is
   fine for well-known facts but weak for recent news, so fact-checks will often say
   "Insufficient evidence" for news topics.

   `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are optional **paid** extras. Leave them empty
   to stay at $0.

   Save the file and restart the app.

   > Free tiers have daily/minute limits. If you hit one, the app waits and retries, then
   > tries the next provider. On Gemini's free tier, Google may use your requests to
   > improve its products. Don't put private information in topics.

## Run the app

```bash
streamlit run dashboard/app.py
```

Your browser opens at http://localhost:8501. To stop the app, press `Ctrl+C` in the terminal.

## How fact-checking works

Every AI step tries providers in this order: **Groq → Gemini → OpenAI → Claude**.
Providers without a key are skipped. If one fails (limit reached, outage, bad key),
the next one is tried. Change the order with `AI_PROVIDER_ORDER` in `.env`. Research and
fact-check fall back separately, and the Research tab shows which AI and search engine were used.

For the free AIs, **our code does the web search** (Tavily or Wikipedia) and hands the AI
numbered results. The AI can only cite those numbers, so every link is a real search result.

1. **Research.** The AI searches the web. Only URLs returned by the search itself are kept,
   numbered S1, S2, and so on.
2. **Fact-check.** A second AI call fills in a strict form for each claim: supporting
   evidence, contradicting evidence, verdict, confidence and source dates. It can refer to
   sources only by number, never by typing a URL.
3. **Safety rules** (plain Python, no AI):
   - Evidence pointing to a source number that doesn't exist is removed.
   - A claim marked "Verified" with no real supporting source becomes "Insufficient evidence".
   - The overall verdict is the worst verdict among the claims.
   - If the overall verdict is False, Unverified or Insufficient evidence, the project is
     **blocked**. It won't be scripted or published.

Reports are saved in the database and as JSON in `data/projects/project_N/research/`.

## Run the tests

```bash
python -m pytest
```

Most tests use fake AI and search clients, so they're free and work offline. To test
against the real APIs (each provider is tested on its own; free ones cost nothing), run:

```bash
RUN_LIVE_TESTS=1 python -m pytest tests/test_live.py -s
```

## Keeping your keys safe

- Put API keys only in `.env`. That file is listed in `.gitignore`, so Git never commits it.
- The dashboard shows only whether a key is set (🟢 or ⚪). It never shows the key itself.
- Never paste a key into the code or into the topic box.
