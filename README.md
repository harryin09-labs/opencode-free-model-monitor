# OpenCode Free Model Monitor

Daily GitHub Actions monitor for OpenCode's official free-model list.

## Features

- Checks the official OpenCode models/pricing page daily.
- Sends a Telegram report every day.
- Reports total free models available now.
- Detects newly added, removed/no-longer-free, and renamed models.
- Sends an optional Sunday weekly summary.
- Saves snapshots/history in `data/` and commits them automatically.
- Supports manual GitHub Actions runs.

## GitHub Secrets

Create these repository secrets:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Path: **Settings → Secrets and variables → Actions → New repository secret**.

## GitHub Actions permissions

Go to **Settings → Actions → General → Workflow permissions** and select **Read and write permissions**.

## Test

Go to **Actions → OpenCode Free Models Monitor → Run workflow**.

Enable **Send the daily Telegram report now** and run it.

## Schedule

The workflow runs daily at **09:00 AM IST** (`03:30 UTC`).

## Source

Official OpenCode models page:

https://opencode.ai/v2/docs/console/models/
