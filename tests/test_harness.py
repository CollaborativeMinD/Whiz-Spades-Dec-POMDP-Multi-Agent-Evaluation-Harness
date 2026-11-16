import json
from copy import deepcopy
import sqlite3
import subprocess
import sys
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

from adapters import Adapter
from replay import verify
from run import Fixture, SEATS, run
from session import Engine, Ledger

TAMPER_CASES = (
    ("output_tokens", 65, "RECEIPT_BOUNDS"),
    ("request_sha256", "0" * 64, "REQUEST_DIGEST"),
    ("choice", None, "ACTION_MISMATCH"),
    ("missing_canary", None, "CANARY_MISSING"),
    ("failed_canary", None, "RECEIPT_STATUS"),
)

def check_tamper(rows, field, value):
    decision = next(row["decision"] for row in rows if row.get("decision", {}).get("call"))
    if field == "missing_canary":
        rows.pop(1)
    elif field == "failed_canary":
        rows[1]["receipt"]["status"] = "HOLD"
    else:
        decision["call"][field] = 1 - decision["call"]["choice"] if field == "choice" else value
    return verify(rows)

def mocked_rows(root):
    adapter = Adapter(dict(provider="openai", model="fixture"), {"OPENAI_API_KEY": "fixture"})
    body = dict(model="fixture", status="completed", usage=dict(input_tokens=2, output_tokens=5),
                output=[dict(type="message", content=[dict(type="output_text", text='{"choice":0}')])])
    with patch("urllib.request.build_opener") as opener:
        opener.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(body).encode()
        outcome = run(root, dict.fromkeys(SEATS, adapter), 707, 100, 1, 64, 5)
    assert outcome["status"] == "COMPLETE", outcome
    return [json.loads(line) for line in (root / "private/frontier.jsonl").read_text().splitlines()]

class Excess(Fixture):
    def send(self, request, seconds):
        return {"choice": 0, "input_tokens": 1, "output_tokens": 24064}

class HarnessTest(unittest.TestCase):
    def play(self, root, adapter, cap=64):
        return run(root, dict.fromkeys(SEATS, adapter), 707, 100, 1, cap, 5)

    def test_seeded_hand_and_redacted_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "episode"
            outcome = self.play(root, Fixture())
            self.assertEqual(outcome["status"], "COMPLETE")
            rows = [json.loads(line) for line in (root / "private/frontier.jsonl").read_text().splitlines()]
            self.assertEqual(verify(rows), 56)
            receipt = json.loads((root / "public/hand-001.json").read_text())
            self.assertEqual(set(receipt), {"hand", "checkpoint_sha256", "scores", "bags"})
            self.assertEqual(receipt["checkpoint_sha256"], rows[-2]["hash"])
            self.assertEqual(rows[-2]["snapshot"]["handNumber"], 2)
            self.assertEqual([len(p["hand"]) for p in rows[-2]["snapshot"]["players"]], [13] * 4)
            rows[2]["observation"].pop("history")
            with self.assertRaisesRegex(ValueError, "PROJECTION_MISMATCH"):
                verify(rows)

    def test_mocked_frontier_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = mocked_rows(Path(tmp) / "episode")
        self.assertEqual(verify(rows), 56)
        for field, value, reason in TAMPER_CASES:
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, reason):
                check_tamper(deepcopy(rows), field, value)

    def test_over_cap_retained_without_effect_or_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "episode"
            self.assertEqual(self.play(root, Excess())["status"], "HOLD")
            with sqlite3.connect(root / "private/checkpoint.sqlite") as conn:
                calls = conn.execute("SELECT receipt FROM calls").fetchall()
                self.assertEqual(len(calls), 1)
                receipt = json.loads(calls[0][0])
                self.assertEqual(receipt["output_tokens"], 24064)
                self.assertEqual(receipt["reason"], "OUTPUT_CAP_EXCEEDED")
                self.assertEqual(conn.execute("SELECT count(*) FROM events WHERE kind='ACTION'").fetchone()[0], 0)

    def test_unreconciled_reservation_blocks_reusing_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "episode"
            ledger = Ledger(root)
            ledger.reserve("decision", {"status": "RESERVED", "output_cap": 64})
            ledger.close()
            with self.assertRaises(FileExistsError):
                Ledger(root)
            with sqlite3.connect(root / "private/checkpoint.sqlite") as conn:
                row = json.loads(conn.execute("SELECT receipt FROM calls").fetchone()[0])
            self.assertEqual(row["status"], "RESERVED")

    def test_process_loss_preserves_reservation_before_dispatch_return(self):
        child = """
import os
import sys
from pathlib import Path
from run import Fixture, SEATS, run
class Crash(Fixture):
    def send(self, request, seconds):
        os._exit(23)
run(Path(sys.argv[1]), dict.fromkeys(SEATS, Crash()), 707, 100, 1, 64, 5)
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "episode"
            self.assertEqual(subprocess.run([sys.executable, "-c", child, str(root)], timeout=10).returncode, 23)
            self.assertEqual(list((root / "public").iterdir()), [])
            with sqlite3.connect(root / "private/checkpoint.sqlite") as conn:
                rows = conn.execute("SELECT receipt FROM calls").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0][0])["status"], "RESERVED")

    def test_unresponsive_engine_is_bounded(self):
        popen = subprocess.Popen
        def stall(*args, **kwargs):
            return popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
        with patch("session.subprocess.Popen", side_effect=stall):
            with Engine() as engine:
                with self.assertRaisesRegex(TimeoutError, "ENGINE_RPC_DEADLINE"):
                    engine.ask("init", seed=707, id="game")

    def test_stale_foreign_and_unknown_operations_do_not_apply(self):
        with Engine() as engine:
            engine.ask("init", seed=707, id="game")
            obs = engine.ask("observe")
            view = obs["view"]
            step = dict(game="game", player=view["you"], epoch=view["version"],
                        viewDigest=obs["viewDigest"], action=view["legal"][0])
            with self.assertRaisesRegex(ValueError, "STALE_DECISION"):
                engine.ask("step", **dict(step, game="foreign"))
            with self.assertRaisesRegex(ValueError, "UNKNOWN_OPERATION"):
                engine.ask("typo")
            self.assertEqual(engine.ask("observe"), obs)
            accepted = engine.ask("step", **step)
            with self.assertRaisesRegex(ValueError, "STALE_DECISION"):
                engine.ask("step", **step)
            self.assertEqual(engine.ask("verify")["final_hash"], accepted["hash"])

if __name__ == "__main__":
    unittest.main()
