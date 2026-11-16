"""Bounded engine IPC and private, durable evaluation records."""
import hashlib
import json
import os
import signal
from contextlib import contextmanager
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()

@contextmanager
def deadline(seconds, reason):
    def expired(*_):
        raise TimeoutError(reason)
    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)

class Engine:
    def __enter__(self):
        self.proc = subprocess.Popen(
            ["node", str(ROOT / "engine.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        return self

    def __exit__(self, *_):
        self.proc.kill()
        self.proc.communicate(timeout=5)

    def ask(self, op, **fields):
        with deadline(5, "ENGINE_RPC_DEADLINE"):
            self.proc.stdin.write((json.dumps(dict(op=op, **fields), allow_nan=False) + "\n").encode())
            self.proc.stdin.flush()
            line = self.proc.stdout.readline(8_388_609)
        if not line or len(line) > 8_388_608:
            raise ValueError("ENGINE_RPC_RESPONSE")
        reply = json.loads(line)
        if reply["ok"] is not True:
            raise ValueError(reply["reason"])
        return reply["result"]

def publish(path, payload):
    temp = path.with_suffix(".tmp")
    with temp.open("x") as stream:
        stream.write(encode(payload) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    if json.loads(path.read_bytes()) != payload:
        raise ValueError("PUBLICATION_MISMATCH")

class Ledger:
    def __init__(self, root):
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.public = root / "public"
        self.public.mkdir()
        self.private = root / "private"
        self.private.mkdir(mode=0o700)
        self.db = sqlite3.connect(self.private / "checkpoint.sqlite")
        with self.db:
            self.db.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, kind TEXT, body TEXT)")
            self.db.execute("CREATE TABLE calls (decision TEXT PRIMARY KEY, receipt TEXT NOT NULL)")

    def close(self):
        self.db.close()

    def event(self, kind, body):
        with self.db:
            self.db.execute("INSERT INTO events(kind, body) VALUES (?,?)", (kind, encode(body)))

    def reserve(self, identity, receipt):
        with self.db:
            self.db.execute("INSERT INTO calls VALUES (?,?)", (identity, encode(receipt)))

    def receipt(self, identity, receipt):
        with self.db:
            self.db.execute("UPDATE calls SET receipt=? WHERE decision=?", (encode(receipt), identity))

    def hand(self, index, checkpoint, scores, bags):
        publish(self.public / f"hand-{index:03}.json",
                dict(hand=index, checkpoint_sha256=checkpoint, scores=scores, bags=bags))

    def last_call(self):
        row = self.db.execute("SELECT receipt FROM calls ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def replay_rows(self):
        return [dict(kind=kind, **json.loads(body)) for kind, body in
                self.db.execute("SELECT kind,body FROM events ORDER BY seq")]
