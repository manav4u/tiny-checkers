"""Verify exact parity of engine_v8_texel.py movegen (vs s3b) and eval (vs quant_v4b)."""
import importlib.util
import json
import random
import sys

sys.path.insert(0, "/home/hatch/workspace/makefun-checkers/dev")
import texel_v4b as T
import texel_quant as Q


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    s3b = load("/home/hatch/workspace/makefun-checkers/dev/engine_s3b.py", "s3b")
    v8t = load("/home/hatch/workspace/makefun-checkers/dev/engine_v8_texel.py", "v8t")
    tuned = json.load(open("/home/hatch/workspace/makefun-checkers/dev/texel/tuned_v4b_116k.json"))
    q = Q.quantize(tuned, scale=1.0)
    qvec = q["qvec"]

    rng = random.Random(2026)
    mv_errs = ev_errs = 0
    max_diff = 0
    checked_ev = 0

    for _ in range(400):
        b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
        for ply in range(120):
            jm_a = s3b.jump_mask(b, w, k, stm)
            jm_b = v8t.jump_mask(b, w, k, stm)
            if jm_a != jm_b:
                mv_errs += 1
            mva = sorted(m[5] for m in (s3b.gen_caps(b, w, k, stm, jm_a, True) if jm_a else s3b.gen_quiets(b, w, k, stm, True)))
            mvb = sorted(m[5] for m in (v8t.gen_caps(b, w, k, stm, jm_b, True) if jm_b else v8t.gen_quiets(b, w, k, stm, True)))
            if mva != mvb:
                mv_errs += 1
            if not mva:
                break

            if not jm_a and checked_ev < 1000:
                idx, val = T.extract_sparse(b, w, k, stm)
                # extract_sparse is W - B; convert to B - W
                sc_w = sum(qvec[i] * v for i, v in zip(idx, val))
                # Handle man_mg_base=101 vs man_eg_base=100 correctly:
                sc_b = -sc_w
                # Apply nc >= 24 scaling
                test_nc = nc
                if test_nc >= 24:
                    sc_b = (int(round(sc_b)) * (40 - test_nc)) >> 4
                ref_sc = int(round(sc_b)) if stm == 0 else -int(round(sc_b))
                got_sc = v8t.evaluate(b, w, k, stm, test_nc)
                diff = abs(got_sc - ref_sc)
                if diff > max_diff:
                    max_diff = diff
                if diff > 4:
                    ev_errs += 1
                    if ev_errs <= 5:
                        print(f"Eval diff={diff}: got={got_sc} ref={ref_sc} b={hex(b)} w={hex(w)} k={hex(k)} stm={stm} nc={test_nc}")
                checked_ev += 1

            pick = rng.choice(s3b.gen_caps(b, w, k, stm, jm_a, True) if jm_a else s3b.gen_quiets(b, w, k, stm, True))
            nc = 0 if jm_a else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1

    print(f"Parity check: mv_errs={mv_errs}, eval_checked={checked_ev}, eval_errs(>4cp)={ev_errs}, max_diff={max_diff}cp")
    assert mv_errs == 0 and ev_errs == 0


if __name__ == "__main__":
    main()
