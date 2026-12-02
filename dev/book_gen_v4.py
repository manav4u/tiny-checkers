"""Parallel deep opening book generator (>=5M nodes/entry) using V4 engine.

Searches:
  - All 156 full-start White ply-3 starts (after 3-ply ACF ballot)
  - All 153 legal +1 odds White ply-3 starts (White without h8)
  - Optionally top house replies at ply-4 (Black to move)

Outputs JSON with best move string, 4-bit index into sorted legal_moves, score, nodes.
Resumable cleanly across runs.
"""
import argparse
import importlib.util
import json
import multiprocessing as mp
import os
import re
import time

BASE = "/home/hatch/workspace/makefun-checkers"
SERVER_JS = f"{BASE}/kitdl2/tiny-checkers-01-run-20261201-kit/program/env/server.mjs"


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


def pos_str(b, w, k, stm, nc):
    s = "".join(
        ("B" if (k >> i) & 1 else "b") if (b >> i) & 1 else
        ("W" if (k >> i) & 1 else "w") if (w >> i) & 1 else "."
        for i in range(32)
    )
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"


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


def _book_worker(args):
    eng_path, items, budget = args
    E = load_mod(eng_path, "eng")
    eng = E.Engine()
    out = []
    for key_id, b, w, k, stm, nc, plies, opp_r in items:
        jm = E.jump_mask(b, w, k, stm)
        mvs = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
        legal = sorted(m[5] for m in mvs)
        if len(legal) == 1:
            out.append((key_id, b, w, k, stm, legal[0], 0, legal, 0, 0))
            continue
        eng.tt.clear()
        if isinstance(eng.hist, dict):
            eng.hist.clear()
        else:
            eng.hist[:] = [0] * len(eng.hist)
        eng.last_ply = 999
        if hasattr(eng, "new_game"):
            eng.new_game()
        # Override budget cleanly for exact deep fixed-node root search
        orig_budget = eng.budget
        eng.bank_left = budget * 40
        eng.budget = lambda pl, pc, mt, nl: budget
        t0 = time.perf_counter()
        best = eng.choose_move(pos_str(b, w, k, stm, nc), legal, opp_r, plies)
        dt = time.perf_counter() - t0
        eng.budget = orig_budget
        sc = getattr(eng, "last_score", 0)
        out.append((key_id, b, w, k, stm, best, legal.index(best), legal, sc, eng.nodes, dt))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--nodes", type=int, default=5_000_000)
    ap.add_argument("--out", default=f"{BASE}/dev/texel/book_v4.json")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--include-h1", action="store_true")
    args = ap.parse_args()

    E = load_mod(args.engine, "ref")
    ballots = load_ballots()
    existing = {}
    if os.path.exists(args.out):
        existing = json.load(open(args.out))

    tasks = []
    seen_bw = set()
    for bname, bmoves in ballots:
        st0 = apply_ballot(E, 0x00000FFF, 0xFFF00000, 0, 0, 0, bmoves)
        if st0:
            kid = f"h0:{bname}"
            if kid not in existing and (st0[0], st0[1], st0[3]) not in seen_bw:
                seen_bw.add((st0[0], st0[1], st0[3]))
                tasks.append((kid, st0[0], st0[1], st0[2], st0[3], st0[4], 3, 1385))
        if args.include_h1:
            # White missing h8 (bit 31)
            st1 = apply_ballot(E, 0x00000FFF, 0x7FF00000, 0, 0, 0, bmoves)
            if st1:
                kid = f"h1w:{bname}"
                if kid not in existing and (st1[0], st1[1], st1[3]) not in seen_bw:
                    seen_bw.add((st1[0], st1[1], st1[3]))
                    tasks.append((kid, st1[0], st1[1], st1[2], st1[3], st1[4], 3, 1586))

    print(f"Book tasks remaining: {len(tasks)} (existing {len(existing)}) at {args.nodes} nodes/entry")
    if not tasks:
        return
    t0 = time.perf_counter()
    with mp.Pool(args.workers) as pool:
        for i in range(0, len(tasks), args.workers * 3):
            batch = tasks[i : i + args.workers * 3]
            chunks = [batch[w::args.workers] for w in range(args.workers) if batch[w::args.workers]]
            res_lists = pool.map(_book_worker, [(args.engine, c, args.nodes) for c in chunks])
            for rl in res_lists:
                for rec in rl:
                    kid, b, w, k, stm, mv, idx, legal, sc, nd = rec[:10]
                    existing[kid] = {
                        "b": b, "w": w, "k": k, "stm": stm,
                        "move": mv, "idx": idx, "n_legal": len(legal),
                        "score": sc, "nodes": nd,
                    }
            json.dump(existing, open(args.out, "w"))
            print(f"Book progress: {len(existing)} entries saved [{time.perf_counter()-t0:.1f}s]", flush=True)


if __name__ == "__main__":
    main()
