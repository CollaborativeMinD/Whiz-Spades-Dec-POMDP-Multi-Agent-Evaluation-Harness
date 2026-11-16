"""Reconstruct a private action stream and check the decision bindings."""
import json
import sys
from pathlib import Path
from run import projection
from session import Engine, digest

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def verify(rows):
    first, last = rows[0], rows[-1]
    require(first["kind"] == "INITIAL" and last["kind"] == "FINAL", "INCOMPLETE_STREAM")
    game = first["snapshot"]["id"]
    count = 0
    with Engine() as engine:
        frame = engine.ask("init", seed=first["seed"], id=game, target=first["target"])
        require(frame == {"snapshot": first["snapshot"], "hash": first["hash"]}, "INITIAL_MISMATCH")
        for row in rows[1:-1]:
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
                call = decision["call"]
                choice = call["choice"]
                require(call["status"] == "PASS" and all(call[k] == v for k, v in context.items()), "RECEIPT_MISMATCH")
                require(type(choice) is int and 0 <= choice < len(private["legal"]), "CHOICE_RANGE")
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
