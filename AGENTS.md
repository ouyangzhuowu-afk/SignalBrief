# SignalBrief Agent Instructions

This repository contains **SignalBrief（信标简报）**, a zero-dependency daily intelligence briefing system covering 50 curated global tech/AI, macro/finance, startup, and longform RSS sources.

## When the user asks to generate today's briefing
Use `skills/signal-brief/SKILL.md` for the 50-source daily brief. Archive repository runs under `outputs/` using Beijing dates.
Current user instructions take precedence over skill defaults. Email requires explicit authorization for the delivery. Credentials alone do not grant it. Respect each scheduled task's own delivery scope.

## Safety & privacy rules
- Never commit `qqmail_config.json`, `.latest_raw.json`, `.env`, or any API keys / tokens.
- Never fabricate URLs or statistics not present in the fetched raw JSON.
