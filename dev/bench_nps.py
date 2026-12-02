"""Benchmark NPS and search-choice equivalence on 40 diverse positions."""
import importlib.util
import random
import sys
import time


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def pos_str(b, w, k, stm, nc):
    s = "".join(
        ("B" if (k >> i) & 1 else "b")
        if (b >> i) & 1
        else ("W" if (k >> i) & 1 else "w")
        if (w >> i) & 1
        else "."
        for i in range(32)
    )
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"


def gen_positions(ref, n_pos=40, seed=42):
    rng = random.Random(seed)
    positions = []
    seen = set()
    while len(positions) < n_pos:
        b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
        for ply in range(120):
            jm = ref.jump_mask(b, w, k, stm)
            mv = ref.gen_caps(b, w, k, stm, jm, True) if jm else ref.gen_quiets(b, w, k, stm, True)
            if not mv or nc >= 40:
                break
            if ply >= 12 and len(mv) > 1:
                ps = pos_str(b, w, k, stm, nc)
                if ps not in seen:
                    seen.add(ps)
                    legal = sorted(m[5] for m in mv)
                    positions.append((ps, legal, ply))
                    if len(positions) >= n_pos:
                        break
            pick = rng.choice(mv)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
    return positions


def bench(mod_path, ref_path="engine_min.py", n_pos=40, verify=True):
    ref = load(ref_path, "ref")
    cand = load(mod_path, "cand")
    ref.BASE_NODES = 24000
    cand.BASE_NODES = 24000
    positions = gen_positions(ref, n_pos=n_pos)

    if verify:
        er = ref.Engine()
        ref_choices = []
        for ps, legal, ply in positions:
            er.tt.clear()
            er.hist.clear()
            ref_choices.append(er.choose_move(ps, legal, 1385, ply))

    ec = cand.Engine()
    total_nodes = 0
    cand_choices = []
    t0 = time.perf_counter()
    for ps, legal, ply in positions:
        ec.tt.clear()
        ec.hist.clear()
        mv = ec.choose_move(ps, legal, 1385, ply)
        total_nodes += getattr(ec, "nodes", 0)
        cand_choices.append(mv)
    dt = time.perf_counter() - t0
    nps = total_nodes / dt if dt > 0 else 0.0

    mismatches = 0
    if verify:
        for i, (r, c) in enumerate(zip(ref_choices, cand_choices)):
            if r != c:
                mismatches += 1
                if mismatches <= 5:
                    print(f"  choice mismatch at pos {i} ({positions[i][0]}): ref={r} cand={c}")

    print(f"{mod_path}: {len(positions)} pos, nodes={total_nodes}, time={dt:.3f}s, NPS={nps:.0f}, mismatches={mismatches}")
    return nps, mismatches


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "engine_min.py"
    verify = "--no-verify" not in sys.argv
    bench(p, verify=verify)
