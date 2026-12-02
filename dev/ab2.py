"""Fast A/B match harness reporting W/D/L, score %, total/avg nodes, and time."""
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


def run_ab(path_a, path_b, n_pairs=40, base_nodes=12000, opp_rating=1385):
    A = load(path_a, "mod_a")
    B = load(path_b, "mod_b")
    A.BASE_NODES = base_nodes
    B.BASE_NODES = base_nodes
    G = A

    def legal(b, w, k, stm):
        jm = G.jump_mask(b, w, k, stm)
        mv = G.gen_caps(b, w, k, stm, jm, True) if jm else G.gen_quiets(b, w, k, stm, True)
        return jm, mv

    stats = {0: [0, 0, 0.0], 1: [0, 0, 0.0]}  # side_id (0=A, 1=B) -> [nodes, moves, time]

    def play_game(engines, rng):
        b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
        for _ in range(6):
            jm, mv = legal(b, w, k, stm)
            if not mv:
                return 0.0 if stm == 0 else 1.0
            pick = rng.choice(mv)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies = 6
        while plies < 400:
            if nc >= 40:
                return 0.5
            jm, mv = legal(b, w, k, stm)
            if not mv:
                return 0.0 if stm == 0 else 1.0
            side_id, eng = engines[stm]
            t0 = time.perf_counter()
            choice = eng.choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mv), opp_rating, plies)
            dt = time.perf_counter() - t0
            stats[side_id][0] += getattr(eng, "nodes", 0)
            stats[side_id][1] += 1
            stats[side_id][2] += dt
            pick = next(m for m in mv if m[5] == choice)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            plies += 1
        return 0.5

    ea, eb = A.Engine(), B.Engine()
    score = 0.0
    W = D = L = 0
    for g in range(n_pairs):
        seed = 1000 + g
        for cand_black in (True, False):
            # Reset per-game state just like main() does
            ea.tt.clear()
            eb.tt.clear()
            if isinstance(ea.hist, dict):
                ea.hist.clear()
            else:
                ea.hist[:] = [0] * len(ea.hist)
            if isinstance(eb.hist, dict):
                eb.hist.clear()
            else:
                eb.hist[:] = [0] * len(eb.hist)
            rng = random.Random(seed)
            engines = {0: (1, eb) if cand_black else (0, ea), 1: (0, ea) if cand_black else (1, eb)}
            out_black = play_game(engines, rng)
            out_cand = out_black if cand_black else 1.0 - out_black
            score += out_cand
            if out_cand == 1.0:
                W += 1
            elif out_cand == 0.5:
                D += 1
            else:
                L += 1
    tot = 2 * n_pairs
    na, ma, ta = stats[0]
    nb, mb, tb = stats[1]
    print(f"A={path_a} vs B={path_b} ({tot}g, BN={base_nodes}): "
          f"B W{W}-D{D}-L{L} ({score/tot*100:.1f}%) | "
          f"A {na//max(1,ma)} n/mv ({ta:.1f}s) | B {nb//max(1,mb)} n/mv ({tb:.1f}s)")


if __name__ == "__main__":
    pa = sys.argv[1]
    pb = sys.argv[2]
    np = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    bn = int(sys.argv[4]) if len(sys.argv) > 4 else 12000
    run_ab(pa, pb, np, bn)
