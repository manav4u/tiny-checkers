"""Quantize tuned_v4b.json weights to compact integers and verify MSE parity."""
import argparse
import json
import math
import sys

sys.path.insert(0, "/home/hatch/workspace/makefun-checkers/dev")
import texel_v4b as T


def encode_signed_str(vals, offset=66):
    out = []
    for v in vals:
        c = v + offset
        assert 40 <= c <= 91, f"Out of safe ASCII range [40..91]: v={v} (c={c})"
        out.append(chr(c))
    return "".join(out)


def decode_signed_str(s, offset=66):
    return [ord(ch) - offset for ch in s]


def quantize(data, scale=1.0):
    w = data["weights"]
    # Man PST offsets around mean, scaled
    # Keep man=100 anchor; compute integer totals per square so evaluate uses 1 table lookup!
    man_mg = [round(v * scale) for v in data["man_mg_total"]]
    man_eg = [round(v * scale) for v in data["man_eg_total"]]
    king_mg = [round(v * scale) for v in data["king_mg_total"]]
    king_eg = [round(v * scale) for v in data["king_eg_total"]]

    m_mg_base = round(sum(man_mg) / 28)
    m_eg_base = round(sum(man_eg) / 28)
    k_mg_base = round(sum(king_mg) / 32)
    k_eg_base = round(sum(king_eg) / 32)

    pm_mg_q = [v - m_mg_base for v in man_mg]
    pm_eg_q = [v - m_eg_base for v in man_eg]
    pk_mg_q = [v - k_mg_base for v in king_mg]
    pk_eg_q = [v - k_eg_base for v in king_eg]

    sec_keys = [
        "trade_lin", "trade_inv", "trade_sign", "both_k_draw", "kings_only_draw",
        "mob_m_safe", "mob_m_unsafe", "mob_k_safe", "mob_k_unsafe",
        "supported", "ctr_supported", "phalanx",
        "backrank", "bridge", "oreo",
        "cramped_man", "doghole", "trapped_king", "dc_king_behind",
        "runaway", "promo_stm", "promo_opp",
        "tempo_mg", "tempo_eg", "opp_kings", "opp_mixed",
        "mop_dist", "mop_edge",
    ]
    sec_q = {k: round(w[k] * scale) for k in sec_keys}

    # Reconstruct full N_FEATS integer weight vector matching extract_sparse
    qvec = [0.0] * T.N_FEATS
    qvec[T.IDX_MAN] = float(m_mg_base)  # note: if m_mg_base != m_eg_base, handled via pm_eg delta!
    qvec[T.IDX_KMG] = float(k_mg_base)
    qvec[T.IDX_KEG] = float(k_eg_base)
    for i in range(28):
        qvec[T.OFF_PM_MG + i] = float(man_mg[i] - m_mg_base)
        qvec[T.OFF_PM_EG + i] = float(man_eg[i] - m_mg_base)
    for i in range(32):
        qvec[T.OFF_PK_MG + i] = float(pk_mg_q[i])
        qvec[T.OFF_PK_EG + i] = float(pk_eg_q[i])
    for k in sec_keys:
        idx = T.NAMES.index(k)
        qvec[idx] = float(sec_q[k])

    return {
        "m_mg_base": m_mg_base,
        "m_eg_base": m_eg_base,
        "k_mg_base": k_mg_base,
        "k_eg_base": k_eg_base,
        "man_mg": man_mg,
        "man_eg": man_eg,
        "king_mg": king_mg,
        "king_eg": king_eg,
        "pm_mg_str": encode_signed_str(pm_mg_q),
        "pm_eg_str": encode_signed_str(pm_eg_q),
        "pk_mg_str": encode_signed_str(pk_mg_q),
        "pk_eg_str": encode_signed_str(pk_eg_q),
        "sec": sec_q,
        "qvec": qvec,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tuned_json")
    ap.add_argument("--data", nargs="*", default=[])
    ap.add_argument("--out", default="/home/hatch/workspace/makefun-checkers/dev/texel/quant_v4b.json")
    args = ap.parse_args()

    data = json.load(open(args.tuned_json))
    q = quantize(data, scale=1.0)
    assert decode_signed_str(q["pm_mg_str"]) == [v - q["m_mg_base"] for v in q["man_mg"]]
    assert decode_signed_str(q["pm_eg_str"]) == [v - q["m_eg_base"] for v in q["man_eg"]]
    assert decode_signed_str(q["pk_mg_str"]) == [v - q["k_mg_base"] for v in q["king_mg"]]
    assert decode_signed_str(q["pk_eg_str"]) == [v - q["k_eg_base"] for v in q["king_eg"]]

    print("Quantized bases:", q["m_mg_base"], q["m_eg_base"], q["k_mg_base"], q["k_eg_base"])
    print("Secondary int weights:", q["sec"])
    print("PST string lengths:", len(q["pm_mg_str"]), len(q["pm_eg_str"]), len(q["pk_mg_str"]), len(q["pk_eg_str"]))

    if args.data:
        agg = {}
        for p in args.data:
            with open(p) as f:
                for line in f:
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    k = (r["b"], r["w"], r["k"], r["stm"])
                    if k not in agg:
                        agg[k] = [r["y"], 1]
                    else:
                        agg[k][0] += r["y"]
                        agg[k][1] += 1
        sample = [(T.extract_sparse(*k), sy / c) for k, (sy, c) in list(agg.items())[:15000]]
        # Compare float vs quantized
        fvec = [data["weights"][nm] for nm in T.NAMES]
        for i in range(28):
            fvec[T.OFF_PM_MG + i] += data["pm_mg_offset"]
            fvec[T.OFF_PM_EG + i] += data["pm_eg_offset"]
        for i in range(32):
            fvec[T.OFF_PK_MG + i] += data["pk_mg_offset"]
            fvec[T.OFF_PK_EG + i] += data["pk_eg_offset"]
        f_mse, _ = T.eval_loss(sample, fvec, data["K"])
        q_mse, _ = T.eval_loss(sample, q["qvec"], data["K"])
        print(f"Quantization parity (15k pos): float MSE={f_mse:.6f} vs int MSE={q_mse:.6f} (diff={q_mse - f_mse:+.6f})")

    save_obj = {k: v for k, v in q.items() if k != "qvec"}
    with open(args.out, "w") as f:
        json.dump(save_obj, f, indent=2)
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()
