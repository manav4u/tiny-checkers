"""Parity test: our bitboard move generator vs the kit env's referee.

Plays seeded random games against a locally running kit env and asserts the
engine's legal-move set equals the env's legal_moves at every served position.
Also runs synthetic checks for king loops and crowning-ends-move.
"""
import importlib.util
import json
import random
import sys
import urllib.request

spec = importlib.util.spec_from_file_location("eng", __import__("os").environ.get("ENG_FILE", "engine_src.py"))
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)

ENV = "http://127.0.0.1:18099"


def post(path, payload):
    req = urllib.request.Request(
        ENV + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def parse(pos_str):
    board_s, side_s, nc_s = pos_str.split()
    b = w = k = 0
    for i, ch in enumerate(board_s):
        if ch == "b":
            b |= 1 << i
        elif ch == "B":
            b |= 1 << i
            k |= 1 << i
        elif ch == "w":
            w |= 1 << i
        elif ch == "W":
            w |= 1 << i
            k |= 1 << i
    return b, w, k, 0 if side_s == "b" else 1


def our_moves(pos_str):
    b, w, k, stm = parse(pos_str)
    jm = E.jump_mask(b, w, k, stm)
    if jm:
        return {m[5] for m in E.gen_caps(b, w, k, stm, jm, True)}
    return {m[5] for m in E.gen_quiets(b, w, k, stm, True)}


def synthetic():
    errs = []
    # King 4-jump loop returning to its start square (diamond around d4).
    b = 1 << 13
    k = 1 << 13
    w = (1 << 17) | (1 << 18) | (1 << 25) | (1 << 26)
    jm = E.jump_mask(b, w, k, 0)
    moves = {m[5] for m in E.gen_caps(b, w, k, 0, jm, True)}
    if "d4f6d8b6d4" not in moves or "d4b6d8f6d4" not in moves:
        errs.append(f"king loop missing: {sorted(moves)}")
    # Crowning ends the move: b6 man jumps c7 to d8 and must stop,
    # even though the new king could jump e7 to f6.
    b2 = 1 << 20
    w2 = (1 << 25) | (1 << 26)
    jm2 = E.jump_mask(b2, w2, 0, 0)
    moves2 = {m[5] for m in E.gen_caps(b2, w2, 0, 0, jm2, True)}
    if moves2 != {"b6d8"}:
        errs.append(f"crowning-stop wrong: {sorted(moves2)}")
    # Blocked side has no moves at all: a1 man, white on b2 (step square)
    # and c3 (the jump landing square) -> no step, no jump.
    b3 = 1 << 0
    w3 = (1 << 4) | (1 << 9)  # b2 and c3 (bit 9 in a1 c1 e1 g1 / b2.. / a3 c3.. order)
    jm3 = E.jump_mask(b3, w3, 0, 0)
    q3 = E.gen_quiets(b3, w3, 0, 0, True)
    if jm3 or q3:
        errs.append("blocked position produced moves")
    return errs


KIT = "/home/hatch/workspace/makefun-checkers/kitdl/tiny-checkers-01-run-20261201-kit"


def start_env(tag):
    import os
    import shutil
    import subprocess
    import time
    state = f"/tmp/ck-parity-{tag}"
    shutil.rmtree(state, ignore_errors=True)
    os.makedirs(state)
    env = dict(os.environ)
    env["MAKEFUN_STATE_DIR"] = state
    env["MAKEFUN_ENV_DATA_DIR"] = f"{KIT}/practice/trial-0/input/env"
    env["MAKEFUN_ENV_PORT"] = "18099"
    p = subprocess.Popen(
        ["node", f"{KIT}/program/env/server.mjs"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    for _ in range(50):
        try:
            post("/game", {})
            break
        except Exception:
            time.sleep(0.2)
    return p


def is_jump(mv):
    return abs(int(mv[1]) - int(mv[3])) == 2


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    target = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
    rng = random.Random(seed)
    errs = synthetic()
    for e in errs:
        print("SYNTHETIC FAIL:", e)
    if errs:
        return 1
    n_pos = n_cap = n_multi = games = trials = 0
    proc = start_env(0)
    try:
        st = post("/game", {})
        while n_pos < target:
            if st.get("status") == "done":
                trials += 1
                proc.kill()
                proc = start_env(trials)
                st = post("/game", {})
                continue
            if st.get("status") == "your_move":
                pos = st["position"]
                env_moves = set(st["legal_moves"])
                mine = our_moves(pos)
                n_pos += 1
                if any(is_jump(m) for m in env_moves):
                    n_cap += 1
                if any(len(m) > 4 for m in env_moves):
                    n_multi += 1
                if mine != env_moves:
                    print(f"MISMATCH at {pos}\n  env : {sorted(env_moves)}\n  ours: {sorted(mine)}")
                    return 1
                mv = rng.choice(st["legal_moves"])
                st = post("/move", {"game": st["game"], "move": mv})
            else:
                games += 1
                st = post("/game", {})
    finally:
        proc.kill()
    print(f"trials={trials + 1} games={games} positions={n_pos} capture-positions={n_cap} "
          f"multi-jump-positions={n_multi} synthetic=OK mismatches=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
