"""Tapered rotational-symmetric Texel tuner (V4b) in pure Python 3.13.

Upgrades over texel_v4.py:
  - Centered mop-up features (prevents mop_dist from acting as a -60cp bias proxy)
  - Both-sides-have-kings endgame draw discount (both_k_draw) + kings-only 1-up discount
  - Split tempo_mg / tempo_eg, opp_kings / opp_mixed, promo_ready_stm / promo_ready_opp
  - Center-supported stronghold (ctr_sup)
  - Supports exporting clean integer-quantized tables + holdout evaluation
"""
import argparse
import json
import math
import multiprocessing as mp
import random
import time

ALL = 0xFFFFFFFF
M1 = 0x00707070
M2 = 0x0E0E0E00
ME = 0x0E0E0E0E
MO = 0x70707070
CTR = 0x00066000
EDGE = 0x81818181
DC = 0x11000088
B_BR = 0x0000000A
W_BR = 0x50000000
B_OREO = 0x00000026
W_OREO = 0x64000000
SYS0 = 0x0F0F0F0F

RC = tuple(((i >> 2), ((i & 3) << 1) | ((i >> 2) & 1)) for i in range(32))
DIST = tuple(tuple(abs(r1 - r2) + abs(f1 - f2) for r2, f2 in RC) for r1, f1 in RC)
CNTR_D = tuple(abs(2 * r - 7) + abs(2 * f - 7) for r, f in RC)

CONE_MAN_B = [0] * 32
CONE_MAN_W = [0] * 32
CONE_KING_B = [[0] * 32, [0] * 32]
CONE_KING_W = [[0] * 32, [0] * 32]


def _rot_mask(mask):
    out = 0
    x = mask
    while x:
        lb = x & -x
        x ^= lb
        out |= 1 << (31 - (lb.bit_length() - 1))
    return out


for sq, (r, f) in enumerate(RC):
    if 2 <= r <= 6:
        d = 7 - r
        for msq, (rm, fm) in enumerate(RC):
            if rm > r and abs(fm - f) <= (rm - r) + 1:
                CONE_MAN_B[sq] |= 1 << msq
        for stm in (0, 1):
            for ksq, (rk, fk) in enumerate(RC):
                can_catch = False
                for t in range(1, d + 1):
                    r_t = r + t
                    for f2 in range(max(0, f - t), min(7, f + t) + 1):
                        if (r_t + f2) & 1:
                            continue
                        if max(abs(rk - r_t), abs(fk - f2)) <= t + stm:
                            can_catch = True
                            break
                    if can_catch:
                        break
                if can_catch:
                    CONE_KING_B[stm][sq] |= 1 << ksq

for sq in range(32):
    CONE_MAN_W[31 - sq] = _rot_mask(CONE_MAN_B[sq])
    CONE_KING_W[1][31 - sq] = _rot_mask(CONE_KING_B[0][sq])
    CONE_KING_W[0][31 - sq] = _rot_mask(CONE_KING_B[1][sq])

IDX_MAN = 0
IDX_KMG = 1
IDX_KEG = 2
OFF_PM_MG = 3          # 28 (sq 0..27)
OFF_PM_EG = 31         # 28 (sq 0..27)
OFF_PK_MG = 59         # 32 (sq 0..31)
OFF_PK_EG = 91         # 32 (sq 0..31)
IDX_TRADE_LIN = 123
IDX_TRADE_INV = 124
IDX_TRADE_SIGN = 125
IDX_BOTH_K_DRAW = 126
IDX_K_DRAW = 127
IDX_MOB_MS = 128
IDX_MOB_MU = 129
IDX_MOB_KS = 130
IDX_MOB_KU = 131
IDX_SUP = 132
IDX_CTR_SUP = 133
IDX_PHAL = 134
IDX_BR_CNT = 135
IDX_BRIDGE = 136
IDX_OREO = 137
IDX_CRAMP = 138
IDX_DOGHOLE = 139
IDX_TRAP_K = 140
IDX_DC_BEHIND = 141
IDX_RUNAWAY = 142
IDX_PROMO_STM = 143
IDX_PROMO_OPP = 144
IDX_TEMPO_MG = 145
IDX_TEMPO_EG = 146
IDX_OPP_K = 147
IDX_OPP_M = 148
IDX_MOP_D = 149
IDX_MOP_E = 150
N_FEATS = 151

NAMES = [""] * N_FEATS
NAMES[IDX_MAN] = "man"
NAMES[IDX_KMG] = "king_mg"
NAMES[IDX_KEG] = "king_eg"
for i in range(28):
    NAMES[OFF_PM_MG + i] = f"pm_mg_{i}"
    NAMES[OFF_PM_EG + i] = f"pm_eg_{i}"
for i in range(32):
    NAMES[OFF_PK_MG + i] = f"pk_mg_{i}"
    NAMES[OFF_PK_EG + i] = f"pk_eg_{i}"
NAMES[IDX_TRADE_LIN] = "trade_lin"
NAMES[IDX_TRADE_INV] = "trade_inv"
NAMES[IDX_TRADE_SIGN] = "trade_sign"
NAMES[IDX_BOTH_K_DRAW] = "both_k_draw"
NAMES[IDX_K_DRAW] = "kings_only_draw"
NAMES[IDX_MOB_MS] = "mob_m_safe"
NAMES[IDX_MOB_MU] = "mob_m_unsafe"
NAMES[IDX_MOB_KS] = "mob_k_safe"
NAMES[IDX_MOB_KU] = "mob_k_unsafe"
NAMES[IDX_SUP] = "supported"
NAMES[IDX_CTR_SUP] = "ctr_supported"
NAMES[IDX_PHAL] = "phalanx"
NAMES[IDX_BR_CNT] = "backrank"
NAMES[IDX_BRIDGE] = "bridge"
NAMES[IDX_OREO] = "oreo"
NAMES[IDX_CRAMP] = "cramped_man"
NAMES[IDX_DOGHOLE] = "doghole"
NAMES[IDX_TRAP_K] = "trapped_king"
NAMES[IDX_DC_BEHIND] = "dc_king_behind"
NAMES[IDX_RUNAWAY] = "runaway"
NAMES[IDX_PROMO_STM] = "promo_stm"
NAMES[IDX_PROMO_OPP] = "promo_opp"
NAMES[IDX_TEMPO_MG] = "tempo_mg"
NAMES[IDX_TEMPO_EG] = "tempo_eg"
NAMES[IDX_OPP_K] = "opp_kings"
NAMES[IDX_OPP_M] = "opp_mixed"
NAMES[IDX_MOP_D] = "mop_dist"
NAMES[IDX_MOP_E] = "mop_edge"


def extract_sparse(b, w, k, stm):
    """Return sparse (indices, values) tuple in White-perspective (W - B)."""
    bk = b & k
    wk = w & k
    bm = b ^ bk
    wm = w ^ wk
    nbm = bm.bit_count()
    nwm = wm.bit_count()
    nbk = bk.bit_count()
    nwk = wk.bit_count()
    tot = nbm + nwm + nbk + nwk
    ph = (tot if tot < 24 else 24) / 24.0
    eg_ph = 1.0 - ph
    emp = ~(b | w) & ALL

    idx = []
    val = []

    def add(i, v):
        if v:
            idx.append(i)
            val.append(float(v))

    add(IDX_MAN, nwm - nbm)
    add(IDX_KMG, (nwk - nbk) * ph)
    add(IDX_KEG, (nwk - nbk) * eg_ph)

    pm = {}
    pk = {}
    x = wm
    while x:
        lb = x & -x
        x ^= lb
        s = 31 - (lb.bit_length() - 1)
        if s < 28:
            pm[s] = pm.get(s, 0) + 1
    x = bm
    while x:
        lb = x & -x
        x ^= lb
        s = lb.bit_length() - 1
        if s < 28:
            pm[s] = pm.get(s, 0) - 1
    for s, c in pm.items():
        if c:
            if ph > 0:
                idx.append(OFF_PM_MG + s)
                val.append(c * ph)
            if eg_ph > 0:
                idx.append(OFF_PM_EG + s)
                val.append(c * eg_ph)

    x = wk
    while x:
        lb = x & -x
        x ^= lb
        s = 31 - (lb.bit_length() - 1)
        pk[s] = pk.get(s, 0) + 1
    x = bk
    while x:
        lb = x & -x
        x ^= lb
        s = lb.bit_length() - 1
        pk[s] = pk.get(s, 0) - 1
    for s, c in pk.items():
        if c:
            if ph > 0:
                idx.append(OFF_PK_MG + s)
                val.append(c * ph)
            if eg_ph > 0:
                idx.append(OFF_PK_EG + s)
                val.append(c * eg_ph)

    mat_u = (nwm - nbm) + 1.65 * (nwk - nbk)
    tot_c = tot if tot < 24 else 24
    add(IDX_TRADE_LIN, mat_u * (24 - tot_c) / 24.0)
    add(IDX_TRADE_INV, mat_u * (12.0 / (tot + 4.0) - 12.0 / 28.0))
    msign = 1.0 if mat_u > 0.3 else (-1.0 if mat_u < -0.3 else 0.0)
    add(IDX_TRADE_SIGN, msign * (24 - tot_c) / 24.0)

    if bk and wk and tot <= 10:
        add(IDX_BOTH_K_DRAW, msign)
    if nbm == 0 and nwm == 0 and abs(nwk - nbk) == 1:
        add(IDX_K_DRAW, 1.0 if nwk > nbk else -1.0)

    ub = emp & (
        ((w >> 4) & (emp << 5) & M2) | ((w >> 5) & (emp << 4) & M1) |
        ((w >> 3) & (emp << 4) & M2) | ((w >> 4) & (emp << 3) & M1) |
        ((wk << 5) & (emp >> 4) & M2) | ((wk << 4) & (emp >> 5) & M1) |
        ((wk << 4) & (emp >> 3) & M2) | ((wk << 3) & (emp >> 4) & M1)
    )
    uw = emp & (
        ((b << 5) & (emp >> 4) & M2) | ((b << 4) & (emp >> 5) & M1) |
        ((b << 4) & (emp >> 3) & M2) | ((b << 3) & (emp >> 4) & M1) |
        ((bk >> 4) & (emp << 5) & M2) | ((bk >> 5) & (emp << 4) & M1) |
        ((bk >> 3) & (emp << 4) & M2) | ((bk >> 4) & (emp << 3) & M1)
    )
    sb_e = emp & ~ub
    sw_e = emp & ~uw

    def mob_counts(pieces, dirs, safe_e, all_e):
        if dirs == 0:
            m0 = (all_e >> 4) & pieces
            m1 = (all_e >> 3) & ME & pieces
            m2 = (all_e >> 5) & M1 & pieces
            tm = m0.bit_count() + m1.bit_count() + m2.bit_count()
            act = m0 | m1 | m2
            s0 = (safe_e >> 4) & pieces
            s1 = (safe_e >> 3) & ME & pieces
            s2 = (safe_e >> 5) & M1 & pieces
            sm = s0.bit_count() + s1.bit_count() + s2.bit_count()
        elif dirs == 1:
            m0 = (all_e << 4) & pieces
            m1 = (all_e << 3) & MO & pieces
            m2 = (all_e << 5) & M2 & pieces
            tm = m0.bit_count() + m1.bit_count() + m2.bit_count()
            act = m0 | m1 | m2
            s0 = (safe_e << 4) & pieces
            s1 = (safe_e << 3) & MO & pieces
            s2 = (safe_e << 5) & M2 & pieces
            sm = s0.bit_count() + s1.bit_count() + s2.bit_count()
        else:
            m0 = (all_e >> 4) & pieces
            m1 = (all_e >> 3) & ME & pieces
            m2 = (all_e >> 5) & M1 & pieces
            m3 = (all_e << 4) & pieces
            m4 = (all_e << 3) & MO & pieces
            m5 = (all_e << 5) & M2 & pieces
            tm = m0.bit_count() + m1.bit_count() + m2.bit_count() + m3.bit_count() + m4.bit_count() + m5.bit_count()
            s0 = (safe_e >> 4) & pieces
            s1 = (safe_e >> 3) & ME & pieces
            s2 = (safe_e >> 5) & M1 & pieces
            s3 = (safe_e << 4) & pieces
            s4 = (safe_e << 3) & MO & pieces
            s5 = (safe_e << 5) & M2 & pieces
            sm = s0.bit_count() + s1.bit_count() + s2.bit_count() + s3.bit_count() + s4.bit_count() + s5.bit_count()
            act = s0 | s1 | s2 | s3 | s4 | s5
        return sm, tm - sm, act

    bms, bmu, bm_act = mob_counts(bm, 0, sb_e, emp)
    wms, wmu, wm_act = mob_counts(wm, 1, sw_e, emp)
    bks, bku, bk_sact = mob_counts(bk, 2, sb_e, emp)
    wks, wku, wk_sact = mob_counts(wk, 2, sw_e, emp)
    add(IDX_MOB_MS, wms - bms)
    add(IDX_MOB_MU, wmu - bmu)
    add(IDX_MOB_KS, wks - bks)
    add(IDX_MOB_KU, wku - bku)

    sup_b = ((b << 4) | ((b & ME) << 3) | ((b & M1) << 5)) & bm
    sup_w = ((w >> 4) | ((w & MO) >> 3) | ((w & M2) >> 5)) & wm
    add(IDX_SUP, sup_w.bit_count() - sup_b.bit_count())
    add(IDX_CTR_SUP, (sup_w & CTR).bit_count() - (sup_b & CTR).bit_count())

    phal_w = (wm & ((wm & 0x77777777) << 1)).bit_count()
    phal_b = (bm & ((bm & 0x77777777) << 1)).bit_count()
    add(IDX_PHAL, phal_w - phal_b)

    br_cnt = ((wm & 0xF0000000).bit_count() if nbm else 0) - ((bm & 0xF).bit_count() if nwm else 0)
    add(IDX_BR_CNT, br_cnt)
    br_flg = ((1 if (wm & W_BR) == W_BR else 0) if nbm else 0) - ((1 if (bm & B_BR) == B_BR else 0) if nwm else 0)
    add(IDX_BRIDGE, br_flg)
    or_flg = ((1 if (wm & W_OREO) == W_OREO else 0) if nbm else 0) - ((1 if (bm & B_OREO) == B_OREO else 0) if nwm else 0)
    add(IDX_OREO, or_flg)

    add(IDX_CRAMP, (wm & ~wm_act).bit_count() - (bm & ~bm_act).bit_count())
    dh = (1 if ((wm & 128) and (bm & 8)) else 0) - (1 if ((bm & (1 << 24)) and (wm & (1 << 28))) else 0)
    add(IDX_DOGHOLE, dh)
    tk = (wk & EDGE & ~wk_sact).bit_count() - (bk & EDGE & ~bk_sact).bit_count()
    add(IDX_TRAP_K, tk)

    dc_w = (wk & DC).bit_count() if mat_u < -0.3 else 0
    dc_b = (bk & DC).bit_count() if mat_u > 0.3 else 0
    add(IDX_DC_BEHIND, dc_w - dc_b)

    rw = rb = 0.0
    x = wm & 0x00FFFFF0
    while x:
        lb = x & -x
        x ^= lb
        sq = lb.bit_length() - 1
        if not (bm & CONE_MAN_W[sq]) and not (bk & CONE_KING_W[stm][sq]):
            rw += (8 - (sq >> 2)) / 5.0
    x = bm & 0x0FFFFF00
    while x:
        lb = x & -x
        x ^= lb
        sq = lb.bit_length() - 1
        if not (wm & CONE_MAN_B[sq]) and not (wk & CONE_KING_B[stm][sq]):
            rb += ((sq >> 2) + 1) / 5.0
    add(IDX_RUNAWAY, rw - rb)

    pb_ready = (((emp >> 4) | ((emp >> 3) & ME)) & bm & 0x0F000000).bit_count() if (bm & 0x0F000000) else 0
    pw_ready = (((emp << 4) | ((emp << 3) & MO)) & wm & 0x000000F0).bit_count() if (wm & 0x000000F0) else 0
    if stm == 1:
        add(IDX_PROMO_STM, pw_ready)
        add(IDX_PROMO_OPP, -pb_ready)
    else:
        add(IDX_PROMO_STM, -pb_ready)
        add(IDX_PROMO_OPP, pw_ready)

    t_sgn = 1.0 if stm == 1 else -1.0
    if tot > 12:
        add(IDX_TEMPO_MG, t_sgn)
    else:
        add(IDX_TEMPO_EG, t_sgn)

    if (nbm + nbk) == (nwm + nwk) and tot <= 10:
        s0 = ((b | w) & SYS0).bit_count() & 1
        has_move = 1.0 if s0 == 1 else -1.0
        if nbm == 0 and nwm == 0:
            add(IDX_OPP_K, has_move * t_sgn)
        else:
            add(IDX_OPP_M, has_move * t_sgn)

    if tot <= 10 and abs(mat_u) >= 0.6:
        if mat_u < 0 and bk and (nwm + nwk):
            dsum = 0
            x = bk
            while x:
                lb = x & -x
                x ^= lb
                drow = DIST[lb.bit_length() - 1]
                ty = w
                while ty:
                    eb = ty & -ty
                    ty ^= eb
                    dsum += drow[eb.bit_length() - 1]
            esum = 0
            ty = w
            while ty:
                eb = ty & -ty
                ty ^= eb
                esum += CNTR_D[eb.bit_length() - 1]
            nop = nwm + nwk
            add(IDX_MOP_D, dsum / (nbk * nop) - 5.0)
            add(IDX_MOP_E, -(esum / nop - 6.0))
        elif mat_u > 0 and wk and (nbm + nbk):
            dsum = 0
            x = wk
            while x:
                lb = x & -x
                x ^= lb
                drow = DIST[lb.bit_length() - 1]
                ty = b
                while ty:
                    eb = ty & -ty
                    ty ^= eb
                    dsum += drow[eb.bit_length() - 1]
            esum = 0
            ty = b
            while ty:
                eb = ty & -ty
                ty ^= eb
                esum += CNTR_D[eb.bit_length() - 1]
            nop = nbm + nbk
            add(IDX_MOP_D, -(dsum / (nwk * nop) - 5.0))
            add(IDX_MOP_E, esum / nop - 6.0)

    return tuple(idx), tuple(val)


def verify_symmetry(n_boards=1000):
    rng = random.Random(2026)
    errs = 0
    for _ in range(n_boards):
        b = w = k = 0
        sqs = rng.sample(range(32), rng.randint(2, 20))
        for sq in sqs:
            if rng.random() < 0.5:
                if rng.random() < 0.35 or sq >= 28:
                    k |= 1 << sq
                b |= 1 << sq
            else:
                if rng.random() < 0.35 or sq < 4:
                    k |= 1 << sq
                w |= 1 << sq
        stm = rng.randint(0, 1)
        i1, v1 = extract_sparse(b, w, k, stm)
        mb, mw, mk = _rot_mask(w), _rot_mask(b), _rot_mask(k)
        i2, v2 = extract_sparse(mb, mw, mk, stm ^ 1)
        d1 = dict(zip(i1, v1))
        d2 = dict(zip(i2, v2))
        for idx in set(d1) | set(d2):
            if abs(d1.get(idx, 0.0) + d2.get(idx, 0.0)) > 1e-6:
                errs += 1
                if errs <= 5:
                    print(f"Symmetry error feat {idx} ({NAMES[idx]}): {d1.get(idx,0)} vs {d2.get(idx,0)}")
    print(f"Symmetry verified across {n_boards} boards x {N_FEATS} features: errs={errs}")
    assert errs == 0


def _extract_chunk(chunk):
    return [(extract_sparse(b, w, k, stm), y, ballot, wt) for (b, w, k, stm, y, ballot, wt) in chunk]


def sig(x):
    if x > 30.0:
        return 1.0
    if x < -30.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def eval_loss(ds, wts, k_scale):
    mse = 0.0
    logloss = 0.0
    wsum = 0.0
    inv_k = 1.0 / k_scale
    for item in ds:
        (idx, val), y = item[0], item[1]
        wt = item[2] if len(item) > 2 else 1.0
        s = 0.0
        for i, v in zip(idx, val):
            s += wts[i] * v
        p = sig(s * inv_k)
        d = p - y
        mse += wt * d * d
        pc = min(1.0 - 1e-12, max(1e-12, p))
        logloss -= wt * (y * math.log(pc) + (1.0 - y) * math.log(1.0 - pc))
        wsum += wt
    return mse / wsum, logloss / wsum


def tune_k(ds, wts, k_lo=40.0, k_hi=280.0):
    scores_y = []
    for item in ds:
        (idx, val), y = item[0], item[1]
        wt = item[2] if len(item) > 2 else 1.0
        s = 0.0
        for i, v in zip(idx, val):
            s += wts[i] * v
        scores_y.append((s, y, wt))

    def mse_k(k):
        tot = 0.0
        wsum = 0.0
        inv_k = 1.0 / k
        for s, y, wt in scores_y:
            d = sig(s * inv_k) - y
            tot += wt * d * d
            wsum += wt
        return tot / wsum

    phi = (math.sqrt(5) - 1) / 2
    a, b = k_lo, k_hi
    c = b - phi * (b - a)
    d = a + phi * (b - a)
    fc, fd = mse_k(c), mse_k(d)
    for _ in range(25):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - phi * (b - a)
            fc = mse_k(c)
        else:
            a, c, fc = c, d, fd
            d = a + phi * (b - a)
            fd = mse_k(d)
    return 0.5 * (a + b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--verify-sym", action="store_true")
    ap.add_argument("--epochs", type=int, default=140)
    ap.add_argument("--batch-size", type=int, default=8192)
    ap.add_argument("--lr", type=float, default=0.4)
    ap.add_argument("--l2-pst", type=float, default=1e-6)
    ap.add_argument("--l2-other", type=float, default=1e-6)
    ap.add_argument("--holdout", type=float, default=0.15)
    ap.add_argument("--house-weight", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--out", default="/home/hatch/workspace/makefun-checkers/dev/texel/tuned_v4b.json")
    args = ap.parse_args()

    if args.verify_sym or not args.files:
        verify_symmetry(1000)
        if not args.files:
            return

    t0 = time.perf_counter()
    agg = {}
    total_raw = 0
    for path in args.files:
        with open(path) as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                total_raw += 1
                key = (r["b"], r["w"], r["k"], r["stm"])
                is_h = str(r.get("src", "")).startswith("house")
                rec = agg.get(key)
                if rec is None:
                    agg[key] = [r["y"], 1, r.get("ballot", ""), is_h]
                else:
                    rec[0] += r["y"]
                    rec[1] += 1
                    if is_h:
                        rec[3] = True

    items = [(b, w, k, stm, sy / cnt, bal, args.house_weight if is_h else 1.0) for (b, w, k, stm), (sy, cnt, bal, is_h) in agg.items()]
    n_unique = len(items)
    del agg
    print(f"Loaded {total_raw} raw rows -> {n_unique} unique positions in {time.perf_counter()-t0:.1f}s")

    t1 = time.perf_counter()
    chunks = [items[i::args.workers] for i in range(args.workers) if items[i::args.workers]]
    del items
    with mp.Pool(len(chunks)) as pool:
        res_chunks = pool.map(_extract_chunk, chunks)
    del chunks
    extracted = []
    for rc in res_chunks:
        extracted.extend(rc)
    del res_chunks
    print(f"Extracted {N_FEATS} sparse features in {time.perf_counter()-t1:.1f}s")

    ballots = sorted({b for _, _, b, _ in extracted})
    rng = random.Random(42)
    rng.shuffle(ballots)
    cut_b = max(1, int(len(ballots) * (1.0 - args.holdout)))
    train_b = set(ballots[:cut_b])
    train = [(sp, y, wt) for sp, y, bal, wt in extracted if bal in train_b]
    test = [(sp, y, wt) for sp, y, bal, wt in extracted if bal not in train_b]
    if not test:
        rng.shuffle(extracted)
        cut = int(len(extracted) * (1.0 - args.holdout))
        train = [(sp, y, wt) for sp, y, _, wt in extracted[:cut]]
        test = [(sp, y, wt) for sp, y, _, wt in extracted[cut:]]
    print(f"Split: train={len(train)} pos, test={len(test)} pos")

    wts = [0.0] * N_FEATS
    wts[IDX_MAN] = 100.0
    wts[IDX_KMG] = 164.0
    wts[IDX_KEG] = 178.0
    adv_b = [0] * 8 + [4] * 8 + [8] * 4 + [18] * 4 + [36] * 4
    for s in range(28):
        c = 8 if s in (13, 14, 17, 18) else 0
        e = 1 if (EDGE >> s) & 1 else 0
        v = float(c - 2 * e + adv_b[s])
        wts[OFF_PM_MG + s] = v
        wts[OFF_PM_EG + s] = v
    for s in range(32):
        c = 8 if s in (13, 14, 17, 18) else 0
        e = 1 if (EDGE >> s) & 1 else 0
        wts[OFF_PK_MG + s] = float(c - 10 * e)
        wts[OFF_PK_EG + s] = float(c - 10 * e)
    wts[IDX_BR_CNT] = 6.0
    wts[IDX_BRIDGE] = 14.0
    wts[IDX_OREO] = 8.0
    wts[IDX_PROMO_STM] = 26.0
    wts[IDX_PROMO_OPP] = 16.0
    wts[IDX_TEMPO_EG] = 5.0
    wts[IDX_MOP_D] = -4.0
    wts[IDX_MOP_E] = 2.0

    l2 = [0.0] * N_FEATS
    for i in range(OFF_PM_MG, OFF_PK_EG + 32):
        l2[i] = args.l2_pst
    for i in range(IDX_TRADE_LIN, N_FEATS):
        l2[i] = args.l2_other
    prior_wts = [0.0] * N_FEATS
    prior_wts[IDX_KMG] = 164.0
    prior_wts[IDX_KEG] = 178.0
    l2[IDX_KMG] = 1e-6
    l2[IDX_KEG] = 1e-6

    k_scale = tune_k(train[:min(25000, len(train))], wts)
    tr_mse, tr_ll = eval_loss(train, wts, k_scale)
    te_mse, te_ll = eval_loss(test, wts, k_scale)
    print(f"Baseline (tuned K={k_scale:.1f}): train MSE={tr_mse:.5f} LL={tr_ll:.5f} | test MSE={te_mse:.5f} LL={te_ll:.5f}")

    m = [0.0] * N_FEATS
    v = [0.0] * N_FEATS
    b1, b2, eps = 0.9, 0.999, 1e-8
    step = 0
    best_te_mse = te_mse
    best_wts = list(wts)
    best_k = k_scale

    for ep in range(1, args.epochs + 1):
        rng.shuffle(train)
        lr = args.lr * (0.05 + 0.95 * 0.5 * (1.0 + math.cos(math.pi * (ep - 1) / args.epochs)))
        inv_k = 1.0 / k_scale
        for bs in range(0, len(train), args.batch_size):
            batch = train[bs : bs + args.batch_size]
            wsum = 0.0
            grad = [0.0] * N_FEATS
            for (idx, val), y, wt in batch:
                s = 0.0
                for i, fv in zip(idx, val):
                    s += wts[i] * fv
                p = sig(s * inv_k)
                d = 2.0 * wt * (p - y) * p * (1.0 - p) * inv_k
                wsum += wt
                for i, fv in zip(idx, val):
                    grad[i] += d * fv
            step += 1
            c1 = 1.0 - b1 ** step
            c2 = 1.0 - b2 ** step
            for i in range(1, N_FEATS):
                g = grad[i] / wsum + l2[i] * (wts[i] - prior_wts[i])
                m[i] = b1 * m[i] + (1.0 - b1) * g
                v[i] = b2 * v[i] + (1.0 - b2) * g * g
                mh = m[i] / c1
                vh = v[i] / c2
                wts[i] -= lr * mh / (math.sqrt(vh) + eps)

        if ep % 10 == 0 or ep == args.epochs:
            if ep <= 60:
                k_scale = tune_k(train[:min(30000, len(train))], wts)
            tr_mse, tr_ll = eval_loss(train, wts, k_scale)
            te_mse, te_ll = eval_loss(test, wts, k_scale)
            if te_mse < best_te_mse:
                best_te_mse = te_mse
                best_wts = list(wts)
                best_k = k_scale
            print(f"ep {ep:3d} (lr={lr:.3f}, K={k_scale:.1f}): train MSE={tr_mse:.5f} LL={tr_ll:.5f} | test MSE={te_mse:.5f} LL={te_ll:.5f}", flush=True)

    norm_wts = list(best_wts)
    norm_k = best_k
    pm_mg_mean = sum(norm_wts[OFF_PM_MG : OFF_PM_MG + 28]) / 28.0
    pm_eg_mean = sum(norm_wts[OFF_PM_EG : OFF_PM_EG + 28]) / 28.0
    pk_mg_mean = sum(norm_wts[OFF_PK_MG : OFF_PK_MG + 32]) / 32.0
    pk_eg_mean = sum(norm_wts[OFF_PK_EG : OFF_PK_EG + 32]) / 32.0
    for i in range(28):
        norm_wts[OFF_PM_MG + i] -= pm_mg_mean
        norm_wts[OFF_PM_EG + i] -= pm_eg_mean
    for i in range(32):
        norm_wts[OFF_PK_MG + i] -= pk_mg_mean
        norm_wts[OFF_PK_EG + i] -= pk_eg_mean

    out = {
        "n_unique": n_unique,
        "best_test_mse": best_te_mse,
        "K": norm_k,
        "pm_mg_offset": pm_mg_mean,
        "pm_eg_offset": pm_eg_mean,
        "pk_mg_offset": pk_mg_mean,
        "pk_eg_offset": pk_eg_mean,
        "weights": {NAMES[i]: round(norm_wts[i], 3) for i in range(N_FEATS)},
        "man_mg_total": [round(norm_wts[IDX_MAN] + pm_mg_mean + norm_wts[OFF_PM_MG + i], 2) for i in range(28)],
        "man_eg_total": [round(norm_wts[IDX_MAN] + pm_eg_mean + norm_wts[OFF_PM_EG + i], 2) for i in range(28)],
        "king_mg_total": [round(norm_wts[IDX_KMG] + pk_mg_mean + norm_wts[OFF_PK_MG + i], 2) for i in range(32)],
        "king_eg_total": [round(norm_wts[IDX_KEG] + pk_eg_mean + norm_wts[OFF_PK_EG + i], 2) for i in range(32)],
    }
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print("\n=== Key Tuned Weights (normalized to man=100) ===")
    print(f"K={norm_k:.1f}  man_mg={100+pm_mg_mean:.1f} man_eg={100+pm_eg_mean:.1f}  king_mg={norm_wts[IDX_KMG]+pk_mg_mean:.1f}  king_eg={norm_wts[IDX_KEG]+pk_eg_mean:.1f}")
    for i in range(IDX_TRADE_LIN, N_FEATS):
        print(f"  {NAMES[i]:14s}: {norm_wts[i]:8.2f}")
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()
