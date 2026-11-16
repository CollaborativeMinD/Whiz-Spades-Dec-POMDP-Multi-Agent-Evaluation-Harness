# Whiz harness runbook

Run from the repository root. Use Linux or macOS with Node 22+, npm, and Python 3. Set private output permissions before live work.

```sh
node --version; npm --version; python3 --version
umask 077
./whiz --help
episode="runs/fixture-$(date -u +%Y%m%dT%H%M%SZ)"
./whiz --fixture --out "$episode"
```

Each launcher call installs the locked npm dependencies and applies the engine patches. For live work, supply one of `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `QWEN_API_KEY`, or `OPENROUTER_API_KEY` via environment or untracked `.env`. Use `WHIZ_MODEL` for an exact model override. Keep keys out of shell history.

For custom seats, use a JSON object keyed by `p1` North, `p2` East, `p3` South, and `p4` West. Each seat takes `provider`, `model`, and optional `key_env` and `url`. OpenRouter accepts `route`. Ollama accepts a local model tag and uses no key by default.

```sh
./whiz --out runs/live-001
./whiz --config seats.json --out runs/seats-001 --cap 4096 --seconds 120
./whiz --config seats.json --target 300 --seed "$WHIZ_SEED" --hands 20 --out runs/game-001
./whiz --series --config seats.json --seed "$WHIZ_SEED" --hands 20 --out runs/series-001
cat runs/series-001/series.json
```

Use a fresh output path per run. Set `WHIZ_SEED` to an operator-held integer in `0..4294967295` for target 300. Bounds are 1–8192 output tokens, over 0 through 240 seconds per call, and 1–20 hands per game. Target 100 allows one hand. Series stops at three wins, five games, or first HOLD.

```sh
ls "$episode/public"
tail -n 1 "$episode/private/frontier.jsonl" | python3 -m json.tool
python3 harness/replay.py "$episode/private/frontier.jsonl"
python3 harness/render.py "$episode/private"
sqlite3 -readonly "$episode/private/checkpoint.sqlite" 'SELECT decision,receipt FROM calls ORDER BY rowid DESC LIMIT 5;'
```

Open `private/Whiz_100_Baseline_Replay.html` locally. For a series, replay each completed `game-N/private/frontier.jsonl` separately. `PASS N actions` verifies reconstructed actions and admitted receipts. Check the FINAL record for run outcome and reason. Older streams without canonical requests or a required canary need their original verifier.

- **HOLD / RESERVED** — Preserve the episode, inspect FINAL and SQLite, and reconcile unresolved calls with provider records before authorizing more paid work. Never reuse the directory.
- **Usage or deadline failure** — Inspect recorded limits, endpoint usage fields, and returned model and route. Obtain approval for any changed budget before a new live run.
- **Digest, canary, or frame mismatch** — Preserve the original. Check the producing revision and trusted records before accepting evidence.
- **Install or source drift** — Check the Node version, lockfile, registry reachability, and patch output. Reinstall on a clean tree and run all suites before changing dependency pins.

```sh
npm ci --ignore-scripts --prefix harness --fetch-retries=0
python3 harness/patch_engine.py
node harness/test_engine.mjs
PYTHONPATH=harness python3 -m unittest -v
python3 -m venv .venv
.venv/bin/python -m pip install pytest==8.3.5
PYTHONPATH=harness .venv/bin/python -m pytest -v tests/frontier_pytest.py
```

[CI runs](https://github.com/CollaborativeMinD/Whiz-Spades-Dec-POMDP-Multi-Agent-Evaluation-Harness/actions/workflows/whiz-harness.yml) · [Test cases](tests/) · [Runtime contract](harness/BASELINE_PROTOCOL.md)
