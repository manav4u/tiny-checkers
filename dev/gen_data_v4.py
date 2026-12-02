"""Diverse multi-worker Texel dataset generator for v4 checkers.

Generates deduplicated quiet positions (no captures, >=4 pieces, nc < 36) across:
  1. 'self': Self-play from all 156 ballots + legal +1/+2 odds starts with
     random 1-3 opening plies after the ballot (creating rich asymmetrical
     positions and decisive games) at configurable node budgets.
  2. 'house': Matches against the faithful Node.js server.mjs house engine
     (jitter=4) at nodes-125k, nodes-500k, nodes-32k+1, nodes-125k+1, nodes-32k+2.

Appends JSONL lines: {b, w, k, stm, y, ply, hcap, src, ballot, gid}.
"""
import argparse
import importlib.util
import json
import multiprocessing as mp
import os
import random
import re
import subprocess
import time

BASE = "/home/hatch/workspace/makefun-checkers"
SERVER_JS = f"{BASE}/kitdl2/tiny-checkers-01-run-20261201-kit/program/env/server.mjs"
SQ_IDX = {"a1": 0, "c1": 1, "e1": 2, "g1": 3}


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_ballots():
    src = open(SERVER_JS).read()
    deck = re.search(r"var ACF_DECK = \[(.*?)\];", src, re.S).group(1)
    names = re.findall(r'"([^"]+)"', deck)

    def sq_name(n):
        sq = ((n - 1) >> 2) * 4 + (3 - ((n - 1) & 3))
        r = sq >> 2
        f = ((sq & 3) << 1) | (r & 1)
        return "abcdefgh"[f] + str(r + 1)

    out = []
    for name in names:
        moves = []
        for mv in name.split():
            a, b = mv.split("-")
            moves.append(sq_name(int(a)) + sq_name(int(b)))
        out.append((name.replace(" ", "-"), moves))
    return out


def start_masks(handicap, side_down):
    b = 0x00000FFF
    w = 0xFFF00000
    for h in handicap:
        sq = SQ_IDX[h]
        if side_down == 1:
            sq = 31 - sq
            w &= ~(1 << sq)
        else:
            b &= ~(1 << sq)
    return b, w, 0, 0, 0


def pos_str(b, w, k, stm, nc):
    s = "".join(
        ("B" if (k >> i) & 1 else "b") if (b >> i) & 1 else
        ("W" if (k >> i) & 1 else "w") if (w >> i) & 1 else "."
        for i in range(32)
    )
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"


def str_to_masks(pos_s):
    bs, ss, ncs = pos_s.split()
    b = w = k = 0
    for i, ch in enumerate(bs):
        if ch != ".":
            bit = 1 << i
            if ch in "bB":
                b |= bit
            else:
                w |= bit
            if ch.isupper():
                k |= bit
    return b, w, k, (0 if ss == "b" else 1), int(ncs)


def apply_ballot(E, b, w, k, stm, nc, bmoves):
    for mv_str in bmoves:
        jm = E.jump_mask(b, w, k, stm)
        mvs = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
        pick = next((m for m in mvs if m[5] == mv_str), None)
        if pick is None:
            return None
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
    return b, w, k, stm, nc


def _self_worker(args):
    eng_path, tasks, base_nodes = args
    E = load_mod(eng_path, "eng")
    if base_nodes is not None and hasattr(E, "BASE_NODES"):
        E.BASE_NODES = base_nodes
    e0, e1 = E.Engine(), E.Engine()
    rows = []
    for gid, bname, bmoves, hcap, side_down, rand_plies, seed in tasks:
        rng = random.Random(seed)
        st = start_masks(hcap, side_down)
        st = apply_ballot(E, *st, bmoves)
        if st is None:
            continue
        b, w, k, stm, nc = st
        plies = 3
        for e in (e0, e1):
            e.tt.clear()
            if isinstance(e.hist, dict):
                e.hist.clear()
            else:
                e.hist[:] = [0] * len(e.hist)
            e.last_ply = 999
            if hasattr(e, "new_game"):
                e.new_game()

        # Random opening plies for diversity and positional imbalance
        aborted = False
        for _ in range(rand_plies):
            jm = E.jump_mask(b, w, k, stm)
            mvs = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
            if not mvs:
                aborted = True
                break
            pick = rng.choice(mvs)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            plies += 1
        if aborted:
            continue

        harvest = []
        seen = set()
        out_w = 0.5
        opp_r = 1385 if not hcap else 1586
        while plies < 400:
            if nc >= 40:
                out_w = 0.5
                break
            jm = E.jump_mask(b, w, k, stm)
            mvs = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
            if not mvs:
                out_w = 0.0 if stm == 1 else 1.0  # White outcome
                break
            if not jm and plies >= 6 and (plies & 1) == 0 and nc < 36 and (b | w).bit_count() >= 4:
                key = (b, w, k, stm)
                if key not in seen:
                    seen.add(key)
                    harvest.append((b, w, k, stm, plies))
            eng = e0 if stm == 0 else e1
            mv_str = eng.choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mvs), opp_r, plies)
            pick = next(m for m in mvs if m[5] == mv_str)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            plies += 1

        for (hb, hw, hk, hstm, hply) in harvest:
            rows.append({
                "b": hb, "w": hw, "k": hk, "stm": hstm, "y": out_w,
                "ply": hply, "hcap": len(hcap), "src": "self", "ballot": bname, "gid": gid
            })
    return rows


def _house_worker(args):
    eng_path, tasks, base_nodes = args
    E = load_mod(eng_path, "eng")
    if base_nodes is not None and hasattr(E, "BASE_NODES"):
        E.BASE_NODES = base_nodes
    eng = E.Engine()
    p = subprocess.Popen(
        ["node", f"{BASE}/dev/house_bridge.mjs"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    def rpc(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    rows = []
    for gid, bname, bmoves, hcap, our_col, h_nodes, h_rating, seed in tasks:
        board = list("bbbbbbbbbbbb........wwwwwwwwwwww")
        for h in hcap:
            sq = SQ_IDX[h]
            if our_col == 1:
                sq = 31 - sq
            board[sq] = "."
        spos = "".join(board) + " b 0"
        res = rpc({
            "cmd": "new", "gid": gid, "start_pos": spos, "ballot_moves": bmoves,
            "depth": 64, "nodes": h_nodes, "seed": seed, "jitter": 4,
        })
        if "error" in res:
            continue
        eng.tt.clear()
        if isinstance(eng.hist, dict):
            eng.hist.clear()
        else:
            eng.hist[:] = [0] * len(eng.hist)
        eng.last_ply = 999
        if hasattr(eng, "new_game"):
            eng.new_game()

        harvest = []
        seen = set()

        def maybe_harvest(pos_s, plies):
            b, w, k, stm, nc = str_to_masks(pos_s)
            if plies >= 6 and (plies & 1) == 0 and nc < 36 and (b | w).bit_count() >= 4:
                if not E.jump_mask(b, w, k, stm) and E.has_quiet(b, w, k, stm):
                    key = (b, w, k, stm)
                    if key not in seen:
                        seen.add(key)
                        harvest.append((b, w, k, stm, plies))

        if our_col == 0 and res["end"] is None:
            maybe_harvest(res["pos"], res["plies"])
            res = rpc({"cmd": "step", "gid": gid, "house_turn": True})

        while res["end"] is None:
            maybe_harvest(res["pos"], res["plies"])
            mv = eng.choose_move(res["pos"], res["legal"], h_rating, res["plies"])
            # Advance to house reply; also check intermediate position via step with house_turn=False then True
            r1 = rpc({"cmd": "step", "gid": gid, "move": mv, "house_turn": False})
            if r1["end"] is not None:
                res = r1
                break
            maybe_harvest(r1["pos"], r1["plies"])
            res = rpc({"cmd": "step", "gid": gid, "house_turn": True})

        rpc({"cmd": "drop", "gid": gid})
        end = res["end"]
        out_w = 0.5 if end["result"] == "draw" else (1.0 if end["result"] == "white" else 0.0)
        for (hb, hw, hk, hstm, hply) in harvest:
            rows.append({
                "b": hb, "w": hw, "k": hk, "stm": hstm, "y": out_w,
                "ply": hply, "hcap": len(hcap), "src": f"house-{h_nodes}", "ballot": bname, "gid": gid
            })

    p.stdin.close()
    p.wait()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["self", "house"], required=True)
    ap.add_argument("--engine", default=f"{BASE}/dev/engine_s3b.py")
    ap.add_argument("--out", required=True)
    ap.add_argument("--games", type=int, default=600)
    ap.add_argument("--bn", type=int, default=6000)
    ap.add_argument("--house-nodes", type=int, default=125000)
    ap.add_argument("--hcap", type=int, default=0, choices=[0, 1, 2])
    ap.add_argument("--rand-plies", type=int, default=2)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=30)
    args = ap.parse_args()

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    ballots = load_ballots()
    hcap_sq = [] if args.hcap == 0 else (["a1"] if args.hcap == 1 else ["a1", "g1"])
    h_rating = {32000: 1586 if args.hcap == 1 else 1285,
                125000: 1691 if args.hcap == 1 else 1385,
                500000: 1476, 2000000: 1532}.get(args.house_nodes, 1385)

    tasks = []
    for i in range(args.games):
        bname, bmoves = ballots[i % len(ballots)]
        col = i % 2
        gid = args.seed * 100000 + i
        if args.mode == "self":
            rp = args.rand_plies + (i % 2)
            tasks.append((gid, bname, bmoves, hcap_sq, col, rp, gid))
        else:
            tasks.append((gid, bname, bmoves, hcap_sq, col, args.house_nodes, h_rating, gid))

    t0 = time.perf_counter()
    total_rows = 0
    fn = _self_worker if args.mode == "self" else _house_worker
    with open(args.out, "a") as fout, mp.Pool(args.workers) as pool:
        for start in range(0, len(tasks), args.batch_size * args.workers):
            batch = tasks[start : start + args.batch_size * args.workers]
            chunks = [batch[w::args.workers] for w in range(args.workers) if batch[w::args.workers]]
            res_lists = pool.map(fn, [(args.engine, c, args.bn) for c in chunks])
            added = 0
            for rl in res_lists:
                for row in rl:
                    fout.write(json.dumps(row) + "\n")
                    added += 1
            fout.flush()
            total_rows += added
            done_g = min(len(tasks), start + len(batch))
            print(f"[{args.mode} h={args.hcap}] {done_g}/{len(tasks)} games, +{added} rows (total {total_rows}) [{time.perf_counter()-t0:.1f}s]", flush=True)
    print(f"DONE {args.out}: {total_rows} rows in {time.perf_counter()-t0:.1f}s")


if __name__ == "__main__":
    main()
