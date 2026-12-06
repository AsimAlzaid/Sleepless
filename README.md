# 📡 Job Radar

A small Python bot that watches X (Twitter) accounts, websites and news feeds for **co-op training, fresh-graduate programs and bootcamps in Saudi Arabia**, then sends new matches to Telegram. It runs for free on GitHub Actions every 4 hours.

## How it works

```
X accounts (RSS) ┐
Websites         ├─► keyword filter (Arabic + English) ─► skip already-seen ─► Telegram
Google News      ┘
```

- **Sources and keywords are in `config.yaml`**, so you never need to touch the code.
- Arabic text is normalized (أ/إ/ا, ة/ه, ى/ي, tashkeel), so keywords match more posts.
- `seen.json` remembers what was already sent, so you never get the same post twice.
- The first run only saves current posts, so you aren't flooded with old ones.

## Setup (about 15 minutes)

### 1. Create the Telegram bot
1. In Telegram, open **@BotFather** → send `/newbot` → follow the steps → copy the **bot token**.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy `"chat":{"id": ...}`. That number is your **chat ID**.

### 2. Put it on GitHub
1. Create a new **public** repo (public repos get unlimited free Actions minutes) and upload these files.
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Go to **Actions → Job Radar → Run workflow** to test it. You should get "✅ Job Radar is running" in Telegram.

### 3. Add X accounts
X doesn't give out free RSS feeds, so use one of these:
- **rss.app** (easiest): paste the X profile URL and copy the feed link. The free plan covers a few feeds.
- **RSSHub** (free, more work): host your own instance, then use `https://<your-rsshub>/twitter/user/<handle>`.

Paste each feed into `config.yaml` and set `enabled: true`.

### 4. Add websites
Add any careers or programs page as `type: page`. If a page lists only jobs, set `filter: false` to get every new link. Use `selector:` to target just the job cards.

> ⚠️ Some sites build their content with JavaScript, so the HTML that Python downloads may be empty. If `--dry-run` shows `0 items`, look for that site's RSS feed or X account instead.

## Run locally

```bash
pip install -r requirements.txt
python radar.py --dry-run     # shows matches, sends nothing
```

## Ideas to extend it
- Add AI summaries of each post, such as the deadline and who it's for
- Store results in SQLite and show them on a small web page
- Add a `/keywords` Telegram command to change filters from your phone
- Add tests with `pytest`

## Tech
Python · requests · BeautifulSoup · PyYAML · GitHub Actions · Telegram Bot API
