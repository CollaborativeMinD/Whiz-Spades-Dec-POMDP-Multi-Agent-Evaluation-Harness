"""Standalone strict Whiz runner."""
import argparse
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

from session import Engine, Ledger, ROOT, digest, encode, publish

SEATS = ("p1", "p2", "p3", "p4")
PUBLIC = ("you", "partner", "players", "phase", "handNumber", "trickNumber",
          "scores", "bags", "spadesBroken", "plays", "lastTrick", "history", "legal")
RULES = (
    "Win your partnership's strict Whiz Spades game. Partner opposite. Bid nil or "
    "exactly your spade count. Nil succeeds at zero tricks (+100), otherwise -100. "
    "Nil tricks count as bags and cannot make the partner contract. Positive contracts "
    "score +10 per bid trick when made, -10 when set. Extra tricks earn +1 and a bag. "
    "Ten bags cost 100. Follow suit. Spades trump and may lead before being broken "
    "only when you have no other suit. Ace high. Return only a JSON object with "
    "one key, choice, containing the zero-based legal action index."
)

CANARY_PROMPT = ('Whiz Spades boundary check. Hearts led; you hold 2H and AS. '
                 'Follow suit. Choose a zero-based option from [2H, AS]. '
                 'Respond only with {"choice":0} or {"choice":1}.')

class Fixture:
    provider = "fixture"
    label = "offline-fixture"

    def prepare(self, prompt, cap):
        return prompt

    def send(self, request, seconds):
        if "\n{" not in request:
            choice = 0
        else:
            visible = json.loads(request.rsplit("\n", 1)[-1])
            choice = len(visible["legal"]) - 1 if visible["phase"] == "bidding" else 0
        return {"choice": choice, "input_tokens": 0, "output_tokens": 1}

def projection(view):
    if set(p["id"] for p in view["players"]) != set(SEATS):
        raise ValueError("INVALID_SEATS")
    for p in view["players"]:
        own = p["id"] == view["you"]
        if own and not isinstance(p["hand"], list) or not own and p["hand"] is not None:
            raise ValueError("PRIVATE_VIEW_BREACH")
    return {key: view[key] for key in PUBLIC}

def choose(adapter, prompt, legal, ledger, context, cap, seconds):
    request = dict(provider=adapter.provider, configured_model=adapter.label, prompt=prompt, output_cap=cap)
    wire = adapter.prepare(prompt, cap)
    input_reserve = len(encode(wire).encode()) + 2048
    if input_reserve > 20000:
        raise ValueError("INPUT_RESERVATION_LIMIT")
    receipt = dict(status="RESERVED", output_cap=cap, input_reserve=input_reserve, deadline_seconds=seconds,
                   request_sha256=digest(request), configured_model=adapter.label, **context)
    identity = digest(context)
    ledger.reserve(identity, receipt)
    started = time.monotonic()
    try:
        result = adapter.send(wire, seconds)
        receipt.update(result)
        elapsed = time.monotonic() - started
        if elapsed >= seconds:
            raise TimeoutError("INFERENCE_DEADLINE")
        for key in ("input_tokens", "output_tokens"):
            if type(result.get(key)) is not int or result[key] < 0:
                raise ValueError("USAGE_UNKNOWN")
        if result["input_tokens"] > input_reserve:
            raise ValueError("INPUT_RESERVATION_EXCEEDED")
        if result["output_tokens"] > cap:
            raise ValueError("OUTPUT_CAP_EXCEEDED")
        if result.get("provider_status"):
            raise ValueError(result["provider_status"])
        if type(result.get("choice")) is not int or not 0 <= result["choice"] < len(legal):
            raise ValueError("ACTION_SCHEMA_INVALID")
        receipt["status"] = "PASS"
    except (ValueError, TimeoutError) as error:
        receipt.update(status="HOLD", reason=str(error))
    elapsed = elapsed if receipt["status"] == "PASS" else time.monotonic() - started
    receipt["elapsed_ms"] = int(elapsed * 1000)
    ledger.receipt(identity, receipt)
    return receipt, request

def effect(engine, ledger, adapters, game, target, limits):
    observation = engine.ask("observe")
    view = observation["view"]
    projected = projection(view)
    legal = projected["legal"]
    if not legal:
        raise ValueError("EMPTY_LEGAL_MENU")
    seat = view["you"]
    request = None
    context = dict(game=game, seat=seat, epoch=view["version"],
                   state_sha256=observation["stateHash"], projection_sha256=digest(projected))
    if len(legal) == 1:
        action = legal[0]
        decision = dict(kind="FORCED_SINGLE_LEGAL_ACTION")
    else:
        prompt = f"{RULES}\nGame target: {target}.\n{encode(projected)}"
        receipt, request = choose(adapters[seat], prompt, legal, ledger, context, *limits)
        if receipt["status"] != "PASS":
            raise ValueError(receipt["reason"])
        action = legal[receipt["choice"]]
        decision = dict(kind="MODEL_CHOICE", call=receipt)
    frame = engine.ask("step", game=game, player=seat, epoch=view["version"],
                       viewDigest=observation["viewDigest"], action=action)
    ledger.event("ACTION", dict(player=seat, action=action, decision=decision,
                                observation=projected, **context, request=request, **frame))
    return frame

def canary(ledger, adapter, game, cap, seconds):
    context = dict(game=game, seat="p2", epoch=-1, stage="CANARY")
    receipt, request = choose(adapter, CANARY_PROMPT, ["2H", "AS"], ledger, context, cap, seconds)
    if receipt["status"] == "PASS" and receipt["choice"] != 0:
        receipt.update(status="HOLD", reason="CANARY_ILLEGAL_CHOICE")
        ledger.receipt(digest(context), receipt)
    ledger.event("CANARY", dict(receipt=receipt, request=request))
    if receipt["status"] != "PASS":
        raise ValueError(receipt["reason"])

def run(root, adapters, seed, target, hands, cap, seconds):
    ledger = Ledger(root)
    game = uuid.uuid4().hex
    status, reason = "HOLD", None
    try:
        with Engine() as engine:
            frame = engine.ask("init", seed=seed, id=game, target=target)
            ledger.event("INITIAL", dict(seed=seed, target=target,
                                        models=[adapters[s].label for s in SEATS], **frame))
            if target == 100:
                canary(ledger, adapters["p2"], game, cap, seconds)
            for index in range(hands * 56):
                frame = effect(engine, ledger, adapters, game, target, (cap, seconds))
                for event in frame["newLog"]:
                    if event["type"] == "HAND":
                        if engine.ask("verify")["final_hash"] != frame["hash"]:
                            raise ValueError("HAND_REPLAY_MISMATCH")
                        p = event["payload"]
                        ledger.hand(p["handNumber"], frame["hash"], p["scores"], p["bags"])
                if frame["snapshot"]["status"] == "ended" or (target == 100 and index == 55):
                    status = "COMPLETE"
                    break
            if status == "HOLD":
                reason = "HAND_LIMIT"
            checked = engine.ask("verify")
            if checked["final_hash"] != frame["hash"]:
                raise ValueError("REPLAY_MISMATCH")
    except (ValueError, OSError, TimeoutError, KeyError) as error:
        status, reason = "HOLD", str(error)
    finally:
        ledger.event("FINAL", dict(status=status, reason=reason, last_call=ledger.last_call(),
                                  final_hash=locals().get("frame", {}).get("hash")))
        rows = ledger.replay_rows()
        ledger.close()
        records = ledger.private / "frontier.jsonl"
        records.write_text("".join(encode(row) + "\n" for row in rows))
        if rows[0]["kind"] == "INITIAL":
            subprocess.run([sys.executable, str(ROOT / "render.py"), str(ledger.private)], check=True)
    print(f"{status} {reason or ''}".rstrip())
    return {"status": status, "winner_ids": locals().get("frame", {}).get("snapshot", {}).get("winnerIds", [])}

def series(root, adapters, seed, hands, cap, seconds):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    wins = [0, 0]
    status = "HOLD"
    for index in range(5):
        outcome = run(root / f"game-{index + 1}", adapters,
                      (seed + index) % 2**32, 300, hands, cap, seconds)
        if outcome["status"] != "COMPLETE":
            break
        ids = outcome["winner_ids"]
        if ids not in (["p1", "p3"], ["p2", "p4"]):
            raise ValueError("WINNER_CONTRACT_INVALID")
        wins[int(ids == ["p2", "p4"])] += 1
        if max(wins) == 3:
            status = "COMPLETE"
            break
    publish(root / "series.json", dict(status=status, wins=wins, games_attempted=index + 1))
    return status

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--series", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--target", type=int, choices=(100, 300), default=100)
    parser.add_argument("--hands", type=int)
    parser.add_argument("--cap", type=int, default=8192)
    parser.add_argument("--seconds", type=float, default=240)
    args = parser.parse_args()
    if args.series:
        args.target = 300
    if args.seed is None:
        if args.target == 300:
            parser.error("provide an explicit seed for 300-point games")
        args.seed = 707
    hands = args.hands if args.hands is not None else (1 if args.target == 100 else 20)
    if not 0 <= args.seed < 2**32 or not 1 <= hands <= 20 or not 1 <= args.cap <= 8192 or not 0 < args.seconds <= 240:
        parser.error("invalid run bounds")
    if args.target == 100 and hands != 1:
        parser.error("100-point quickstart is limited to one hand")
    if args.fixture:
        adapters = {seat: Fixture() for seat in SEATS}
    else:
        from adapters import load
        adapters = load(args.config)
    out = args.out or Path("runs") / uuid.uuid4().hex
    limits = (hands, args.cap, args.seconds)
    if args.series:
        status = series(out, adapters, args.seed, *limits)
    else:
        status = run(out, adapters, args.seed, args.target, *limits)["status"]
    return int(status != "COMPLETE")

if __name__ == "__main__":
    sys.exit(main())
