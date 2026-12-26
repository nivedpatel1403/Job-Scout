# Setup guide

Start here if you've never run a Python project before. Every step assumes you have nothing installed.

**Time:** about 20 minutes. **Cost:** ₹0 — the free tier of Gemini or Groq covers this comfortably, because a typical day only makes a handful of API calls.

**What you end up with:** an email every morning with up to 10 jobs worth your time, each with verified requirement evidence, tailored resume bullets, requirements to verify, and a draft cover note. You read it, edit it, and apply yourself. The tool never submits anything.

---

## Step 1 — Install Python

You need **Python 3.10 or newer**.

**Windows** — download from [python.org/downloads](https://www.python.org/downloads/). On the first screen of the installer, **tick "Add python.exe to PATH"** before clicking Install. Missing that checkbox is the single most common reason nothing works afterwards.

**macOS** — `brew install python` if you have Homebrew, otherwise python.org.

**Linux** — `sudo apt install python3 python3-venv python3-pip`

Check it worked. Open a fresh terminal (PowerShell on Windows, Terminal on Mac/Linux) and run:

```bash
python --version        # Windows
python3 --version       # macOS / Linux
```

You should see `Python 3.10.x` or higher. If you see "command not found", reinstall with the PATH box ticked.

> From here on, wherever you see `python`, use `python3` on macOS/Linux.

---

## Step 2 — Get the code

**If you just want to try it on your laptop:** click the green **Code** button on the repo → **Download ZIP** → unzip it. Or, if you have git:

```bash
git clone https://github.com/<owner>/jobhunt.git
cd jobhunt
```

**If you want it to email you automatically every morning** (this is the whole point of the project), click **Fork** at the top-right of the repo *first*, then clone your own fork instead. Step 12 needs it.

---

## Step 3 — Create a virtual environment and install

A virtual environment keeps this project's packages separate from the rest of your system. Always do this.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses with *"running scripts is disabled on this system"*, run this once in the same window and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

If you get `No module named pip`, run `python -m ensurepip --upgrade` and retry.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

You'll know it worked when your prompt starts with `(.venv)`. You need to re-activate it every time you open a new terminal.

---

## Step 4 — Prove it works, with no API key at all

Before touching keys or resumes, check your install:

```bash
python -m jobhunt run --mock --scorer keyword
```

`--mock` uses 12 bundled fake job postings instead of the network, and `--scorer keyword` swaps the AI for a dumb word-matching stub. If you haven't created `profile.json` yet, `--mock` automatically falls back to `profile.example.json`. With the shipped `config.yaml`, you should see:

```text
[1/5] fetching boards
  [mock] 12 postings from 4 boards

[2/5] filtering
  prefilter: 12 -> 3 (dropped title=8 location=1 stale=0)
  eligible + deduped: 12 -> 3
  new since last run: 3

[3/5] screening 3 jobs (keyword stub — DEV ONLY)
  2 scored >= 6.0

[4/5] drafting kits for 2
  skipped (keyword scorer / --no-draft)

[5/5] digest
  wrote out\digest.html
  --send not passed, email skipped

funnel: 12 scanned -> 3 passed filters -> 3 new -> 2 in digest
```

With `allow_unstated_locations` (`bangalore`, `bengaluru`) enabled in `config.yaml`, the 3 Bangalore matches pass without requiring an INR figure, and `2` clear `score_threshold: 6.0` under the keyword stub.

Open `out/digest.html` in your browser to confirm the digest file builds cleanly.

**If this runs cleanly (or you also run `python -m pytest tests -q` and see 394 passed), your setup is fine** and every problem from here is configuration, not installation.

> The keyword scorer is for testing only. It has no idea what the words mean — it can't tell a Staff role from an intern one. Never judge real jobs by it.

---

## Step 5 — Get a free AI key

Pick one. **Gemini is the best free choice** because it's the only free option that reads PDF resumes directly.

### Gemini (recommended, free, no card)

1. Go to **[aistudio.google.com/apikey](https://aistudio.google.com/apikey)**
2. Sign in with any Google account
3. Click **Create API key** → pick or create a project
4. Copy the key

> **A Gemini subscription is not an API key.** Google One AI Premium / Gemini Advanced is the consumer chat app — a completely separate product with separate billing. Paying for it gives you no API access. You need Google AI Studio, which is free.

### Other options

| Provider | Where | Card? | Reads PDF resumes |
|---|---|---|---|
| **Groq** | console.groq.com/keys | no | no — export resume to `.txt` |
| **Ollama** (runs on your laptop) | ollama.com | no | no — export resume to `.txt` |
| **Anthropic** | console.anthropic.com | yes, prepaid | yes |

---

## Step 6 — Create your `.env`

```bash
copy .env.example .env      # Windows
cp .env.example .env        # macOS / Linux
```

`.env.example` already sets `LLM_PROVIDER=gemini`, `SCREEN_MODEL=gemini-3.5-flash-lite`, `DRAFT_MODEL=gemini-3.6-flash`, and Gmail SMTP defaults (`smtp.gmail.com` / `587`). Open `.env` in any text editor and replace the placeholder key:

```bash
LLM_PROVIDER=gemini
GEMINI_API_KEY=paste-your-key-here
SCREEN_MODEL=gemini-3.5-flash-lite
DRAFT_MODEL=gemini-3.6-flash
```

If you want to verify which models your Gemini key can currently access (model names change often, and a stale name gives a 404):

```bash
python -c "import os,sys,requests; sys.path.insert(0,'.'); from jobhunt.cli import _load_env; _load_env(); print('\n'.join(m['name'].replace('models/','') for m in requests.get('https://generativelanguage.googleapis.com/v1beta/models', params={'key':os.environ['GEMINI_API_KEY']}).json()['models'] if 'generateContent' in m.get('supportedGenerationMethods',[])))"
```

Screening reads every surviving job, so it wants fast and cheap (`SCREEN_MODEL`). Drafting runs up to `max_per_digest` times a day, so it can afford higher quality (`DRAFT_MODEL`). If a model name above 404s, pick one from the list your key printed.

> `.env` is already in `.gitignore`. Never commit it, never paste your key into a chat, a screenshot, or a video. If you do, regenerate it immediately.

---

## Step 7 — Turn your resume into a profile

Put your resume in the project folder, then:

```bash
python -m jobhunt profile --resume resume.pdf
```

This writes `profile.json`. **Open it and fix anything wrong** — this file is what every job gets scored and evidence-checked against, so an error here quietly skews every result. Check especially:

- `years_experience` — work/internship experience only (not years of college); if wrong, seniority judgement is wrong
- `seniority` — `intern`, `new-grad`, `junior`, `mid`, `senior`, or `staff` (note: setting `intern` automatically overlays `internship_filters` from `config.yaml`)
- `education` — degree and graduation status/expected date
- `target_titles` — the roles you actually want
- `core_skills` — drop anything you'd be embarrassed to be interviewed on

On Groq or Ollama, export your resume to `.txt` or `.md` first and pass that instead.

---

## Step 8 — Tune your filters (the most important step)

Open `config.yaml`. This deterministic gate runs **before** any AI call, and it's what keeps the project free/cheap: it narrows thousands of raw postings down to the handful that actually match your criteria.

The shipped `config.yaml` is tuned for early-career **cybersecurity, networking, AI/ML, and software/backend/full-stack** roles (including internships, apprenticeships, traineeships, and part-time roles) in **Bangalore / Karnataka / India / unrestricted remote**:

```yaml
filters:
  include_titles:     # a job must match at least one of these
    - '\bsde\b'
    - '\b(software|backend|back-end|full[\s-]?stack|web)\b.*\b(engineer|developer|intern(?:ship)?|trainee|apprentice|associate)\b'
    # ...plus networking, cybersecurity, AI/ML, Python, and part-time rules
  exclude_titles:     # ...and none of these
    - '\b(staff|principal|distinguished|architect)\b'
    - '\b(senior|sr|lead)\b'
    - '\b(engineer|developer|analyst|scientist|sde)\s*-?\s*(ii|iii|iv|[2-9])\b'
    - '\b(director|vp|vice president|head of|chief|cto)\b'
    - '\b(manager|management)\b'
    - '\b(sales|account executive|marketing|recruit|support|success)\b'
  locations:          # matched against posting location (never city names in title)
    - bangalore
    - bengaluru
    - karnataka
    - india
  allow_remote: true  # allows unrestricted remote or remote in your allowed locations
  max_age_days: 90
  min_stipend: 20000
  require_min_stipend: false
  min_annual: 350000  # ₹3.5 LPA floor
  allow_unstated_locations:
    - bangalore
    - bengaluru

score_threshold: 6.0  # below this, no draft and no digest slot
max_per_digest: 10    # hard cap on drafted jobs per run
```

Things worth knowing:

- **`sde` does not match "Software Development Engineer".** They share no letters in that order. Keep `\bsde\b` for the acronym *and* the spelled-out `software ... engineer` patterns.
- **Exclude the levels above you.** If you're targeting early-career or intern roles and remove senior exclusions, your AI budget goes to rejecting senior postings one at a time.
- **`recognized_companies`:** Any unstated-pay job from an employer NOT in `recognized_companies` (or `companies.yaml`) is dropped automatically unless `require_min_stipend: true` (which drops all unstated-pay jobs). Add or remove company names here to control that gate.
- **`sources`:** Toggle no-key public feeds (`remotive`, `himalayas`, `arbeitnow`) and extra ATS adapters (`workable`, `smartrecruiters`, `recruitee`) under `sources` in `config.yaml`.

---

## Step 9 — Pick your companies

Open `companies.yaml`. It ships with **145 companies** across Greenhouse, Ashby, Lever, SmartRecruiters, and Recruitee, and also supports Workable (when enabled in `config.yaml` under `sources.extra_ats`):

| Careers board URL | `ats` | `slug` |
|---|---|---|
| `boards.greenhouse.io/stripe` | `greenhouse` | `stripe` |
| `jobs.lever.co/netlify` | `lever` | `netlify` |
| `jobs.ashbyhq.com/ramp` | `ashby` | `ramp` |
| `apply.workable.com/<slug>` | `workable` | `<slug>` |
| `jobs.smartrecruiters.com/<slug>` | `smartrecruiters` | `<slug>` |
| `<slug>.recruitee.com` | `recruitee` | `<slug>` |

To find a company's board, search *"<company> careers greenhouse"* (or lever / ashby / workable / smartrecruiters / recruitee). If none work, that company uses another system and this tool skips it.

A dead slug is isolated so other boards can still be searched. Temporary network errors and server errors (`500`/`502`/`503`/`504`) are retried; persistent source failures appear in the digest (`Search incomplete`) and make the run exit nonzero rather than report a partial search as complete. Watch the job counts printed per board — a board reporting nothing every day may be a slug that needs fixing.

> **No LinkedIn or Naukri.** Neither has a public API, and scraping them violates their terms of service. Don't add them.

---

## Step 10 — Your first real run

Use `--limit` the first time so a loose filter can't burn through your quota (candidates are prioritized across target titles and companies before `--limit` applies):

```bash
python -m jobhunt run --limit 10
```

You can also force an internship-only search at any time with:

```bash
python -m jobhunt run --internship --limit 10
```

Then open **`out/tracker.csv`** and read the `score` and `reason` columns. This is your tuning feedback loop:

| What you see | What it means | Fix |
|---|---|---|
| `prefilter: 3000 -> 0` | filters too tight | loosen `include_titles`, check `locations`, `max_age_days`, `min_stipend`/`min_annual`, or `recognized_companies` |
| Everything scores 3–4 | filters too loose — wrong jobs are reaching the AI | tighten `exclude_titles`, especially seniority |
| A few 7–9s | working | drop `--limit` and run for real |

Once the reasons look sensible:

```bash
python -m jobhunt run
```

Open `out/digest.html`.

> **Note:** A preview run (`run` without `--send`) still marks displayed matches as seen in `seen.json` (with `emailed: false`) so you don't see them twice. Use `python -m jobhunt run --refresh` to reconsider previously reviewed non-applied, non-emailed jobs after editing your profile or filters.

---

## Step 11 — Email it to yourself

Gmail needs an **App Password** — your normal password will not work once two-factor auth is on.

1. Turn on 2-Step Verification on your Google account
2. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
3. Create one, copy the 16 characters

Add to `.env`:

```bash
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASS=your-16-char-app-password
MAIL_TO=you@gmail.com
```

Then:

```bash
python -m jobhunt run --send
```

---

## Step 12 — Make it run itself every morning

GitHub Actions can run this on a schedule for free with your laptop closed.

1. Push your `config.yaml` and `companies.yaml` changes to your fork. **`.env`, `profile.json`, your resume, `out/`, and `seen.json` are all gitignored and will not be pushed** — nothing personal enters git, so a public fork is fine. Your key and profile go into GitHub Secrets below, and `seen.json` + `out/tracker.csv` are carried between runs by GitHub's cache.

2. In your fork: **Settings → Secrets and variables → Actions**.

   Add these under **Secrets**:

   | Secret | Value |
   |---|---|
   | `PROFILE_JSON` | the entire contents of your local `profile.json`, pasted |
   | `GEMINI_API_KEY` | your key (or `GROQ_API_KEY` / `ANTHROPIC_API_KEY`) |
   | `SMTP_USER` | your Gmail address |
   | `SMTP_PASS` | your 16-character App Password |
   | `MAIL_TO` | where the digest should go |
   | `SMTP_HOST` / `SMTP_PORT` | optional (defaults to `smtp.gmail.com` / `587`) |

   And optionally these under **Variables**:

   | Variable | Value |
   |---|---|
   | `LLM_PROVIDER` | `gemini` (or `groq` / `anthropic`) |
   | `SCREEN_PROVIDER` / `DRAFT_PROVIDER` | optional per-stage provider overrides |
   | `SCREEN_MODEL` | `gemini-3.5-flash-lite` |
   | `DRAFT_MODEL` | `gemini-3.6-flash` |

3. Go to the **Actions** tab and enable workflows (forks start with them off).

4. Test it now instead of waiting for tomorrow: **Actions → daily job digest → Run workflow**, tick **dry_run**, and run it. That builds the digest and uploads `out/` as a downloadable artifact without emailing anyone.

5. If that's green, you're done. It runs at **06:00 IST every day** (`cron: "30 0 * * *"`).

To change the time, edit the `cron` line in `.github/workflows/daily.yml`. It's in UTC, so subtract 5 hours 30 minutes from your intended IST time.

---

## Step 13 — Using it day to day

When you apply to something, mark it so you can track your funnel:

```bash
python -m jobhunt applied "greenhouse:cloudflare:7462799"   # the job_id is in the digest
python -m jobhunt stats
```

`out/tracker.csv` opens in Excel or Google Sheets.

`seen.json` prevents showing the same job twice (using 3-tier dedupe across job ID, normalized URL, and normalized company+title+location). Don't delete it unless you want to start over. In GitHub Actions it's persisted via `actions/cache`; if you pause the schedule for more than a week the cache can expire and you'll be re-shown older active jobs once, which is harmless.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `python: command not found` | PATH box unticked during install | reinstall Python, tick "Add to PATH" |
| `No module named pip` | incomplete install | `python -m ensurepip --upgrade` |
| PowerShell: "running scripts is disabled" | default execution policy | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |
| `No module named jobhunt` | wrong folder, or venv not active | `cd` into the project root, re-activate `.venv` |
| `GEMINI_API_KEY is not set` | `.env` missing, or the key line is blank | check `.env` sits next to `config.yaml` |
| `gemini HTTP 404` | model name retired | re-run the model-list command in Step 6 |
| `gemini stopped early (finishReason=MAX_TOKENS)` | reasoning models spend output tokens thinking | raise the ceilings in `jobhunt/llm.py` |
| `configuration error: ... found duplicate key` | duplicate YAML key in `config.yaml` or `companies.yaml` | remove the duplicate key |
| `prefilter: ... -> 0` | filters/pay/recognized-company gate too tight | loosen `include_titles`, `locations`, `min_stipend`/`min_annual`, or add employers to `recognized_companies` |
| `HTTP 404` next to a company | dead slug, company changed ATS | fix or delete it in `companies.yaml` |
| SMTP `Username and Password not accepted` | using your Google password | use a 16-character App Password |
| Digest arrives empty | nothing cleared `score_threshold` (or all filtered out) | lower `score_threshold`, loosen filters, or run with `--refresh` |

---

## Ground rules

- **Never commit `.env`.** If a key ever lands in a screenshot, a video frame, or a chat message, regenerate it immediately — it takes 10 seconds.
- **Read before you send.** The cover notes are drafts written by a model that has only seen your `profile.json`. Check every claim is actually true about you before it goes to a human.
- **The tool never applies for you, by design.** Auto-submitting applications is how you get blocked by ATS vendors and how a hiring manager gets 40 identical letters. The agent does the finding, matching, and drafting. You do the deciding.
