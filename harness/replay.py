"""Reconstruct a private action stream and check the decision bindings."""
import json
import sys
from pathlib import Path
from run import CANARY_PROMPT, RULES, SEATS, projection
from session import Engine, digest, encode

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def verify_call(receipt, request, context, model, prompt):
    require(isinstance(receipt, dict) and receipt.get("status") == "PASS" and
            receipt.get("provider_status", "") == "", "RECEIPT_STATUS")
    require(all(receipt.get(key) == value for key, value in context.items()), "RECEIPT_MISMATCH")
    cap, reserve, seconds = (receipt.get(key) for key in ("output_cap", "input_reserve", "deadline_seconds"))
    require(type(cap) is int and 1 <= cap <= 8192 and type(reserve) is int and 0 <= reserve <= 20000
            and type(seconds) in (int, float) and 0 < seconds <= 240, "RECEIPT_LIMITS")
    require(isinstance(request, dict) and isinstance(request.get("provider"), str) and request["provider"]
            and type(request.get("output_cap")) is int and request == dict(
                provider=request["provider"], configured_model=model, prompt=prompt, output_cap=cap)
            and receipt.get("configured_model") == model, "REQUEST_MISMATCH")
    require(receipt.get("request_sha256") == digest(request), "REQUEST_DIGEST")
    for key, limit in (("input_tokens", reserve), ("output_tokens", cap), ("elapsed_ms", seconds * 1000)):
        value = receipt.get(key)
        require(type(value) is int and 0 <= value <= limit, "RECEIPT_BOUNDS")
    require(type(receipt.get("choice")) is int, "CHOICE_RANGE")
    return receipt["choice"]

def verify(rows):
    first, last = rows[0], rows[-1]
    require(first["kind"] == "INITIAL" and last["kind"] == "FINAL", "INCOMPLETE_STREAM")
    game = first["snapshot"]["id"]
    count = 0
    actions, models = rows[1:-1], dict(zip(SEATS, first["models"]))
    with Engine() as engine:
        frame = engine.ask("init", seed=first["seed"], id=game, target=first["target"])
        require(frame == {"snapshot": first["snapshot"], "hash": first["hash"]}, "INITIAL_MISMATCH")
        if first["target"] == 100:
            require(actions and actions[0]["kind"] == "CANARY", "CANARY_MISSING")
            canary, *actions = actions
            context = dict(game=game, seat="p2", epoch=-1, stage="CANARY")
            choice = verify_call(canary.get("receipt"), canary.get("request"), context, models["p2"], CANARY_PROMPT)
            require(choice == 0, "CANARY_ILLEGAL_CHOICE")
        for row in actions:
            observed = engine.ask("observe")
            view = observed["view"]
            seat = view["you"]
            private = projection(view)
            require(row["kind"] == "ACTION" and row["observation"] == private, "PROJECTION_MISMATCH")
            context = dict(game=game, seat=seat, epoch=view["version"],
                           state_sha256=observed["stateHash"], projection_sha256=digest(private))
            require(row["player"] == seat and all(row[k] == v for k, v in context.items()), "DECISION_MISMATCH")
            decision = row["decision"]
            if decision["kind"] == "FORCED_SINGLE_LEGAL_ACTION":
                require(private["legal"] == [row["action"]], "FORCED_ACTION_MISMATCH")
            else:
                require(decision["kind"] == "MODEL_CHOICE", "DECISION_KIND")
                prompt = f'{RULES}\nGame target: {first["target"]}.\n{encode(private)}'
                choice = verify_call(decision.get("call"), row.get("request"), context, models[seat], prompt)
                require(0 <= choice < len(private["legal"]), "CHOICE_RANGE")
                require(private["legal"][choice] == row["action"], "ACTION_MISMATCH")
            frame = engine.ask("step", game=game, player=seat, epoch=view["version"],
                               viewDigest=observed["viewDigest"], action=row["action"])
            require(all(row[k] == v for k, v in frame.items()), "FRAME_MISMATCH")
            count += 1
        require(frame["hash"] == last["final_hash"], "FINAL_MISMATCH")
    return count

if __name__ == "__main__":
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
    print(f"PASS {verify(rows)} actions")
