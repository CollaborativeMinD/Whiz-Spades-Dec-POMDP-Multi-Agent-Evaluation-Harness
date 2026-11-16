# Whiz Spades Dec-POMDP Multi-Agent Evaluation Harness

[![Whiz harness CI](https://github.com/CollaborativeMinD/Whiz-Spades-Dec-POMDP-Multi-Agent-Evaluation-Harness/actions/workflows/whiz-harness.yml/badge.svg?branch=main)](https://github.com/CollaborativeMinD/Whiz-Spades-Dec-POMDP-Multi-Agent-Evaluation-Harness/actions/workflows/whiz-harness.yml) · [Test sources](tests/) · [Runbook](Runbook.md) · [Agent instructions](AGENTS.md)

Run strict Whiz Spades with four seat-local views, opposite-seat partnerships, and bounded model decisions. The deterministic engine owns legality, scoring, and state transitions.

Requires Linux or macOS, Node.js 22+, npm, and Python 3. CI uses Python 3.12.

```sh
./whiz --fixture
```

The default quickstart runs a canary and one hand on seed 707. A full hand admits 56 actions. For live inference, use one supported API key or a four-seat configuration. See the [runbook](Runbook.md) for providers, bounds, and the 300-point best-of-five.

Offline replay recomputes SHA-256 over canonical requests, checks recorded limits and choices, and reconstructs engine state. The hashes detect mismatches in recorded evidence. Provider authenticity and protection against wholesale log replacement require independently trusted evidence. CI uses mocked provider responses.

Share `public/hand-*.json` during play. Keep `private/`, full replays, credentials, and matched seeds restricted.

[Rules and evidence contract](harness/BASELINE_PROTOCOL.md) · [Third-party license](harness/THIRD_PARTY_LICENSE.txt) · [Historical studies](studies/)
