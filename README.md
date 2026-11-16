# Whiz Spades Dec-POMDP Multi-Agent Evaluation Harness

Requires Node.js 22+, npm, and Python 3 on Linux or macOS. Put a single provider key in `.env` and run:

```sh
./whiz
```

The quickstart runs a legality canary and one strict hand on seed 707. A completed hand has 56 admitted actions. The seed reproduces the deal. Replay reproduces the recorded choices. Live inference can vary.

Use `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `QWEN_API_KEY`, or `OPENROUTER_API_KEY`. Set `WHIZ_MODEL` to an exact model ID where the default in [adapters.py](harness/adapters.py) is unavailable. For an offline run, use `./whiz --fixture`.

## Seats and series

A JSON config has exactly four keys, `p1` North, `p2` East, `p3` South, and `p4` West. Each entry accepts `provider`, `model`, and optional `key_env` and `url`. For OpenRouter, set `route` to require a specific route. An Ollama seat uses `provider: "ollama"`, its exact local model tag, and no key by default.

```json
{
  "p1": {"provider": "openai", "model": "gpt-5.4-mini"},
  "p2": {"provider": "anthropic", "model": "claude-haiku-4-5-20251001"},
  "p3": {"provider": "gemini", "model": "gemini-2.5-flash"},
  "p4": {"provider": "ollama", "model": "qwen3:8b"}
}
```

Run `./whiz --config seats.json` for one hand or `./whiz --series --config seats.json --seed PRIVATE_INTEGER` for a 300-point best of five. Set `--cap` and `--seconds` for per-request output and latency bounds. Provisioning and model availability depend on the configured endpoints.

## Receipts and replay

- `runs/<episode>/public/hand-*.json` contains a score, bags, hand number, and checkpoint digest.
- `runs/<episode>/private/` contains the SQLite checkpoint with call reservations, the replay stream, and a self-contained observer HTML viewer. Share the public receipts during play. Release a private viewer only after all matched runs using the deal finish.
- Run `python3 harness/replay.py runs/<episode>/private/frontier.jsonl` to verify the private replay. The verifier recomputes the seat projection and action bindings.
- A cap breach or missing usage yields HOLD with a recorded reason. The requested cap is a provider parameter. The harness independently rejects reported overruns before committing any move, including reported reasoning when the endpoint exposes it. Unknown provider usage remains unresolved in the receipt.
- Exact rules and execution conditions are in [the protocol](harness/BASELINE_PROTOCOL.md). Historical material is indexed in [studies](studies/README.md).

After setup, run `node harness/test_engine.mjs` and `PYTHONPATH=harness python3 -O -m unittest discover -s tests -v`.
