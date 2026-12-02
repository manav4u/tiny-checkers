"""Equivalence check: compare movegen, evaluate, and full searches between two modules or unpacked main.py."""
import importlib.util
import random
import sys
import types


def load(path, name):
    head = open(path, "rb").read(32)
    if path.endswith("main.py") or b"#coding:" in head:
        # Unpack/exec packed main.py in an isolated module namespace without calling main()
        src = open(path, "rb").read()
        mod = types.ModuleType(name)
        mod.__name__ = name
        exec(compile(src, path, "exec"), mod.__dict__)
        # Alias minified names back to canonical names if present
        aliases = {
            "jump_mask": "jmk", "gen_caps": "gc", "gen_quiets": "gq",
            "has_quiet": "hq", "evaluate": "ev", "Engine": "EG",
            "BASE_NODES": "BN",
        }
        for canon, short in aliases.items():
            if not hasattr(mod, canon) and hasattr(mod, short):
                setattr(mod, canon, getattr(mod, short))
        if hasattr(mod, "Engine") and not hasattr(mod.Engine, "choose_move") and hasattr(mod.Engine, "cm"):
            mod.Engine.choose_move = mod.Engine.cm
        return mod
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


def collect_positions(ref, target=1038, seed=123):
    rng = random.Random(seed)
    positions = []
    seen = set()
    while len(positions) < target:
        b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
        for ply in range(150):
            ps = pos_str(b, w, k, stm, nc)
            jm = ref.jump_mask(b, w, k, stm)
            mv = ref.gen_caps(b, w, k, stm, jm, True) if jm else ref.gen_quiets(b, w, k, stm, True)
            if not mv or nc >= 40:
                break
            if ps not in seen:
                seen.add(ps)
                positions.append((b, w, k, stm, nc, ply, ps, sorted(m[5] for m in mv)))
                if len(positions) >= target:
                    break
            pick = rng.choice(mv)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
    return positions


def check(path_a, path_b, n_pos=1038, n_search=242):
    ma = load(path_a, "mod_a")
    mb = load(path_b, "mod_b")
    positions = collect_positions(ma, target=n_pos)

    mv_errs = ev_errs = search_errs = 0
    for i, (b, w, k, stm, nc, ply, ps, _) in enumerate(positions):
        jma = ma.jump_mask(b, w, k, stm)
        jmb = mb.jump_mask(b, w, k, stm)
        if jma != jmb:
            mv_errs += 1
            if mv_errs <= 5:
                print(f"jump_mask mismatch at {i}: {jma} vs {jmb}")
        mva = sorted(m[5] for m in (ma.gen_caps(b, w, k, stm, jma, True) if jma else ma.gen_quiets(b, w, k, stm, True)))
        mvb = sorted(m[5] for m in (mb.gen_caps(b, w, k, stm, jmb, True) if jmb else mb.gen_quiets(b, w, k, stm, True)))
        if mva != mvb:
            mv_errs += 1
            if mv_errs <= 5:
                print(f"movegen mismatch at {i}: {mva} vs {mvb}")
        ea_v = ma.evaluate(b, w, k, stm, nc)
        eb_v = mb.evaluate(b, w, k, stm, nc)
        if ea_v != eb_v:
            ev_errs += 1
            if ev_errs <= 5:
                print(f"eval mismatch at {i}: {ea_v} vs {eb_v}")

    for m in (ma, mb):
        m.BASE_NODES = 6000
        if hasattr(m, "BN"):
            m.BN = 6000
    ea = ma.Engine()
    eb = mb.Engine()
    tested_search = 0
    for b, w, k, stm, nc, ply, ps, legal in positions:
        if len(legal) <= 1 or nc >= 40:
            continue
        ea.tt.clear(); ea.hist.clear()
        eb.tt.clear(); eb.hist.clear()
        ca = ea.choose_move(ps, legal, 1385, ply)
        cb = eb.choose_move(ps, legal, 1385, ply)
        tested_search += 1
        if ca != cb:
            search_errs += 1
            if search_errs <= 5:
                print(f"search mismatch at {ps}: {ca} vs {cb}")
        if tested_search >= n_search:
            break

    print(f"Equivalence {path_a} vs {path_b}: pos={len(positions)} mv_errs={mv_errs} ev_errs={ev_errs} "
          f"searches={tested_search} search_errs={search_errs}")
    assert mv_errs == 0 and ev_errs == 0 and search_errs == 0
    return True


if __name__ == "__main__":
    a = sys.argv[1]
    b = sys.argv[2]
    check(a, b)
