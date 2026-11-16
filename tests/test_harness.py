import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from replay import verify
from run import Fixture, SEATS, run
from session import Engine, Ledger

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
            rows[1]["observation"].pop("history")
            with self.assertRaisesRegex(ValueError, "PROJECTION_MISMATCH"):
                verify(rows)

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
