"""V8 Texel Engine: fast clean Python 3.13 core + 116k rotational Texel V4b eval.

Implements exact quantized weights from dev/texel/quant_v4b_116k.json:
- Full 32-square rotational MG & EG PSTs packed in 16-bit half-board tables
- Safe vs unsafe bitboard mobility (men & kings), supported/phalanx/backrank/bridge/oreo
- Cramped men, doghole, trapped edge kings, double-corner refuge, unstoppable runaway cone
- Imminent promotion threats, EG tempo, king opposition, centered king-chasing mop-up
- Sound TT (snc-verified cutoffs, unconditional tt_mv ordering), zero-discontinuity draw shaping
"""
import json
import os

MASK32 = 0xFFFFFFFF
SH_P3 = 0x0E0E0E0E
SH_P5 = 0x00707070
SH_M3 = 0x70707070
SH_M5 = 0x0E0E0E00

MASK_CTR = 0x00066000
MASK_EDGE = 0x81818181
MASK_DC = 0x11000088
MASK_B_BR = 0x0000000A
MASK_W_BR = 0x50000000
MASK_B_OREO = 0x00000026
MASK_W_OREO = 0x64000000
MASK_SYS0 = 0x0F0F0F0F

SCORE_INF = 40000
SCORE_MATE = 30000
BASE_NODES = 24000

# Configurable evaluation/contempt knobs for A/B experiments
USE_TRADE_TERMS = True
CONTEMPT_H0 = 0      # draw penalty (cp) at hcap=0 when opp <= 1450
CONTEMPT_H1 = 0      # draw bonus/penalty (cp) at hcap=1 (negative = seek draw)
CONTEMPT_H2 = 0      # draw bonus (cp) at hcap=2 (negative = seek draw)

SQ_COORDS = tuple((sq >> 2, ((sq & 3) << 1) | ((sq >> 2) & 1)) for sq in range(32))
SQ_LABELS = tuple(f"{'abcdefgh'[f]}{r + 1}" for r, f in SQ_COORDS)
_POS_MAP = {rc: idx for idx, rc in enumerate(SQ_COORDS)}
MANH_DIST = tuple(
    tuple(abs(r1 - r2) + abs(f1 - f2) for r2, f2 in SQ_COORDS)
    for r1, f1 in SQ_COORDS
)


def _init_jump_tables():
    up_list, dn_list, king_list = [], [], []
    for r, f in SQ_COORDS:
        u, d = [], []
        for dr, df in ((1, -1), (1, 1)):
            mid = _POS_MAP.get((r + dr, f + df))
            land = _POS_MAP.get((r + 2 * dr, f + 2 * df))
            if mid is not None and land is not None:
                u.append((1 << mid, land, 1 << land))
        for dr, df in ((-1, -1), (-1, 1)):
            mid = _POS_MAP.get((r + dr, f + df))
            land = _POS_MAP.get((r + 2 * dr, f + 2 * df))
            if mid is not None and land is not None:
                d.append((1 << mid, land, 1 << land))
        up_list.append(tuple(u))
        dn_list.append(tuple(d))
        king_list.append(tuple(u + d))
    return tuple(up_list), tuple(dn_list), tuple(king_list)


JUMP_UP, JUMP_DN, JUMP_KING = _init_jump_tables()


def _init_runaway_cones():
    cm_b = [0] * 32
    cm_w = [0] * 32
    ck_b = [[0] * 32, [0] * 32]
    ck_w = [[0] * 32, [0] * 32]

    def rot(mask):
        out = 0
        x = mask
        while x:
            lb = x & -x
            x ^= lb
            out |= 1 << (31 - (lb.bit_length() - 1))
        return out

    for sq, (r, f) in enumerate(SQ_COORDS):
        if 2 <= r <= 6:
            d = 7 - r
            for msq, (rm, fm) in enumerate(SQ_COORDS):
                if rm > r and abs(fm - f) <= (rm - r) + 1:
                    cm_b[sq] |= 1 << msq
            for stm in (0, 1):
                for ksq, (rk, fk) in enumerate(SQ_COORDS):
                    for t in range(1, d + 1):
                        rt = r + t
                        hit = False
                        for f2 in range(max(0, f - t), min(7, f + t) + 1):
                            if ((rt + f2) & 1) == 0 and max(abs(rk - rt), abs(fk - f2)) <= t + stm:
                                hit = True
                                break
                        if hit:
                            ck_b[stm][sq] |= 1 << ksq
                            break
    for sq in range(32):
        cm_w[31 - sq] = rot(cm_b[sq])
        ck_w[1][31 - sq] = rot(ck_b[0][sq])
        ck_w[0][31 - sq] = rot(ck_b[1][sq])
    return tuple(cm_b), tuple(cm_w), (tuple(ck_b[0]), tuple(ck_b[1])), (tuple(ck_w[0]), tuple(ck_w[1]))


CONE_MAN_B, CONE_MAN_W, CONE_KING_B, CONE_KING_W = _init_runaway_cones()


def _init_texel_tables():
    pm_mg_s = "@BIE?DFFA=B><B?GA?@@AABB@BBA"
    pm_eg_s = "<BGE@CCEB@A@B@AEBAABACCFACDA"
    pk_mg_s = "BBBBBBBBBCCCBCCBBBBBCCBBBCBBAA@A"
    pk_eg_s = "BBBBBBCBBCCCBCCBBABBCCABCD@BB?;@"

    man_mg = [101 + (ord(c) - 66) for c in pm_mg_s] + [0, 0, 0, 0]
    man_eg = [100 + (ord(c) - 66) for c in pm_eg_s] + [0, 0, 0, 0]
    king_mg = [160 + (ord(c) - 66) for c in pk_mg_s]
    king_eg = [167 + (ord(c) - 66) for c in pk_eg_s]

    def build_pair(mg_v, eg_v, mirror):
        lo = [0] * 65536
        hi = [0] * 65536
        for mask in range(65536):
            cnt = mask.bit_count()
            smg0 = seg0 = smg1 = seg1 = 0
            x = mask
            while x:
                lb = x & -x
                x ^= lb
                b = lb.bit_length() - 1
                s0 = 31 - b if mirror else b
                s1 = 31 - (b + 16) if mirror else (b + 16)
                smg0 += mg_v[s0]
                seg0 += eg_v[s0]
                smg1 += mg_v[s1]
                seg1 += eg_v[s1]
            lo[mask] = (cnt << 32) | ((smg0 + 8192) << 16) | (seg0 + 8192)
            hi[mask] = (cnt << 32) | ((smg1 + 8192) << 16) | (seg1 + 8192)
        return tuple(lo), tuple(hi)

    return (
        build_pair(man_mg, man_eg, False),
        build_pair(man_mg, man_eg, True),
        build_pair(king_mg, king_eg, False),
        build_pair(king_mg, king_eg, True),
    )


(_BM0, _BM1), (_WM0, _WM1), (_BK0, _BK1), (_WK0, _WK1) = _init_texel_tables()


class SearchAbort(Exception):
    pass


def jump_mask(b, w, k, stm, emp=None):
    if emp is None:
        emp = ~(b | w) & MASK32
    if stm == 0:
        w5, w3 = w & SH_P5, w & SH_M5
        t4 = (emp >> 4) & w
        jm = (
            (((emp >> 5) & w5) >> 4)
            | ((t4 & SH_M5) >> 5)
            | ((t4 & SH_P5) >> 3)
            | (((emp >> 3) & w3) >> 4)
        ) & b
        bk = b & k
        if bk:
            u4 = (emp << 4) & w
            jm |= (
                (((emp << 5) & w3) << 4)
                | ((u4 & SH_P5) << 5)
                | ((u4 & SH_M5) << 3)
                | (((emp << 3) & w5) << 4)
            ) & bk
        return jm
    b5, b3 = b & SH_P5, b & SH_M5
    u4 = (emp << 4) & b
    jm = (
        (((emp << 5) & b3) << 4)
        | ((u4 & SH_P5) << 5)
        | ((u4 & SH_M5) << 3)
        | (((emp << 3) & b5) << 4)
    ) & w
    wk = w & k
    if wk:
        t4 = (emp >> 4) & b
        jm |= (
            (((emp >> 5) & b5) >> 4)
            | ((t4 & SH_M5) >> 5)
            | ((t4 & SH_P5) >> 3)
            | (((emp >> 3) & b3) >> 4)
        ) & wk
    return jm


def has_quiet(b, w, k, stm, emp=None):
    if emp is None:
        emp = ~(b | w) & MASK32
    if stm == 0:
        if (((emp >> 4) | ((emp >> 3) & SH_P3) | ((emp >> 5) & SH_P5)) & b):
            return True
        bk = b & k
        return bool(bk and (((emp << 4) | ((emp << 3) & SH_M3) | ((emp << 5) & SH_M5)) & bk))
    if (((emp << 4) | ((emp << 3) & SH_M3) | ((emp << 5) & SH_M5)) & w):
        return True
    wk = w & k
    return bool(wk and (((emp >> 4) | ((emp >> 3) & SH_P3) | ((emp >> 5) & SH_P5)) & wk))


def _cap_dfs_fast(cur_sq, opp, opp_k, cnt, my_base, is_k, promo, jtbl, start_sq, stm, out):
    emp = ~(my_base | opp) & MASK32
    any_next = False
    for mid_b, land_sq, land_b in jtbl[cur_sq]:
        if (opp & mid_b) and (emp & land_b):
            any_next = True
            next_opp = opp ^ mid_b
            next_k = opp_k & ~mid_b
            if not is_k and (land_b & promo):
                nmy = my_base | land_b
                code = (start_sq << 5) | land_sq
                out.append((nmy, next_opp, next_k | land_b, code, cnt + 2) if stm == 0 else (next_opp, nmy, next_k | land_b, code, cnt + 2))
            else:
                _cap_dfs_fast(land_sq, next_opp, next_k, cnt + 1, my_base, is_k, promo, jtbl, start_sq, stm, out)
    if not any_next:
        end_b = 1 << cur_sq
        nmy = my_base | end_b
        nk = (opp_k | end_b) if is_k else opp_k
        code = (start_sq << 5) | cur_sq
        out.append((nmy, opp, nk, code, cnt) if stm == 0 else (opp, nmy, nk, code, cnt))


def _cap_dfs_str(cur_sq, opp, opp_k, cnt, path, my_base, is_k, promo, jtbl, start_sq, stm, out):
    emp = ~(my_base | opp) & MASK32
    any_next = False
    for mid_b, land_sq, land_b in jtbl[cur_sq]:
        if (opp & mid_b) and (emp & land_b):
            any_next = True
            next_opp = opp ^ mid_b
            next_k = opp_k & ~mid_b
            npath = path + SQ_LABELS[land_sq]
            if not is_k and (land_b & promo):
                nmy = my_base | land_b
                code = (start_sq << 5) | land_sq
                out.append((nmy, next_opp, next_k | land_b, code, cnt + 2, npath) if stm == 0 else (next_opp, nmy, next_k | land_b, code, cnt + 2, npath))
            else:
                _cap_dfs_str(land_sq, next_opp, next_k, cnt + 1, npath, my_base, is_k, promo, jtbl, start_sq, stm, out)
    if not any_next:
        end_b = 1 << cur_sq
        nmy = my_base | end_b
        nk = (opp_k | end_b) if is_k else opp_k
        code = (start_sq << 5) | cur_sq
        out.append((nmy, opp, nk, code, cnt, path) if stm == 0 else (opp, nmy, nk, code, cnt, path))


def gen_caps(b, w, k, stm, jmask, with_str=False, emp=None):
    out = []
    if emp is None:
        emp = ~(b | w) & MASK32
    if stm == 0:
        my, op, promo, man_tbl = b, w, 0xF0000000, JUMP_UP
    else:
        my, op, promo, man_tbl = w, b, 0x0000000F, JUMP_DN
    while jmask:
        sb = jmask & -jmask
        jmask ^= sb
        sq = sb.bit_length() - 1
        is_k = k & sb
        my_base = my ^ sb
        k_base = (k ^ sb) if is_k else k
        jtbl = JUMP_KING if is_k else man_tbl
        emp_lifted = emp | sb
        sq5 = sq << 5
        for mid_b, land_sq, land_b in jtbl[sq]:
            if (op & mid_b) and (emp_lifted & land_b):
                next_op = op ^ mid_b
                next_k = k_base & ~mid_b
                if not is_k and (land_b & promo):
                    nmy = my_base | land_b
                    code = sq5 | land_sq
                    if with_str:
                        mstr = SQ_LABELS[sq] + SQ_LABELS[land_sq]
                        out.append((nmy, next_op, next_k | land_b, code, 2, mstr) if stm == 0 else (next_op, nmy, next_k | land_b, code, 2, mstr))
                    else:
                        out.append((nmy, next_op, next_k | land_b, code, 2) if stm == 0 else (next_op, nmy, next_k | land_b, code, 2))
                else:
                    nemp = emp_lifted | mid_b
                    has_cont = False
                    for mid2, _, land2 in jtbl[land_sq]:
                        if (next_op & mid2) and (nemp & land2):
                            has_cont = True
                            break
                    if not has_cont:
                        nmy = my_base | land_b
                        nkk = (next_k | land_b) if is_k else next_k
                        code = sq5 | land_sq
                        if with_str:
                            mstr = SQ_LABELS[sq] + SQ_LABELS[land_sq]
                            out.append((nmy, next_op, nkk, code, 1, mstr) if stm == 0 else (next_op, nmy, nkk, code, 1, mstr))
                        else:
                            out.append((nmy, next_op, nkk, code, 1) if stm == 0 else (next_op, nmy, nkk, code, 1))
                    elif with_str:
                        _cap_dfs_str(land_sq, next_op, next_k, 1, SQ_LABELS[sq] + SQ_LABELS[land_sq], my_base, is_k, promo, jtbl, sq, stm, out)
                    else:
                        _cap_dfs_fast(land_sq, next_op, next_k, 1, my_base, is_k, promo, jtbl, sq, stm, out)
    return out


def _gen_quiets_fast(b, w, k, stm, emp):
    out = []
    app = out.append
    if stm == 0:
        mm = b & ~k
        if mm:
            srcs = (emp >> 4) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 4; tb = sb << 4
                pr = 1 if to >= 28 else 0
                app(((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr))
            srcs = ((emp >> 3) & SH_P3) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 3; tb = sb << 3
                pr = 1 if to >= 28 else 0
                app(((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr))
            srcs = ((emp >> 5) & SH_P5) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 5; tb = sb << 5
                pr = 1 if to >= 28 else 0
                app(((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr))
        mk = b & k
        if mk:
            srcs = (emp >> 4) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 4
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq + 4), 0))
            srcs = ((emp >> 3) & SH_P3) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 3
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq + 3), 0))
            srcs = ((emp >> 5) & SH_P5) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 5
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq + 5), 0))
            srcs = (emp << 4) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 4
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq - 4), 0))
            srcs = ((emp << 3) & SH_M3) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 3
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq - 3), 0))
            srcs = ((emp << 5) & SH_M5) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 5
                app(((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | (sq - 5), 0))
    else:
        mm = w & ~k
        if mm:
            srcs = (emp << 4) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 4; tb = sb >> 4
                pr = 1 if to < 4 else 0
                app((b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr))
            srcs = ((emp << 3) & SH_M3) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 3; tb = sb >> 3
                pr = 1 if to < 4 else 0
                app((b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr))
            srcs = ((emp << 5) & SH_M5) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 5; tb = sb >> 5
                pr = 1 if to < 4 else 0
                app((b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr))
        mk = w & k
        if mk:
            srcs = (emp >> 4) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 4
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq + 4), 0))
            srcs = ((emp >> 3) & SH_P3) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 3
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq + 3), 0))
            srcs = ((emp >> 5) & SH_P5) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb << 5
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq + 5), 0))
            srcs = (emp << 4) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 4
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq - 4), 0))
            srcs = ((emp << 3) & SH_M3) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 3
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq - 3), 0))
            srcs = ((emp << 5) & SH_M5) & mk
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; tb = sb >> 5
                app((b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | (sq - 5), 0))
    return out


def gen_quiets(b, w, k, stm, with_str=False, emp=None):
    if emp is None:
        emp = ~(b | w) & MASK32
    mvs = _gen_quiets_fast(b, w, k, stm, emp)
    if not with_str:
        return mvs
    return [
        (nb, nw, nk, code, pr, SQ_LABELS[code >> 5] + SQ_LABELS[code & 31])
        for nb, nw, nk, code, pr in mvs
    ]


_draw_b = 0


def evaluate(b, w, k, stm, nc, emp=None):
    if emp is None:
        emp = ~(b | w) & MASK32
    bk = b & k
    wk = w & k
    bm = b ^ bk
    wm = w ^ wk

    pm_b = _BM0[bm & 0xFFFF] + _BM1[bm >> 16]
    pm_w = _WM0[wm & 0xFFFF] + _WM1[wm >> 16]
    pk_b = _BK0[bk & 0xFFFF] + _BK1[bk >> 16]
    pk_w = _WK0[wk & 0xFFFF] + _WK1[wk >> 16]

    nbm = pm_b >> 32
    nwm = pm_w >> 32
    nbk = pk_b >> 32
    nwk = pk_w >> 32
    tot = nbm + nwm + nbk + nwk

    pb = pm_b + pk_b
    pw = pm_w + pk_w
    mg = ((pb >> 16) & 0xFFFF) - ((pw >> 16) & 0xFFFF)
    eg = (pb & 0xFFFF) - (pw & 0xFFFF)
    sc = (mg * tot + eg * (24 - tot)) // 24

    mat100 = (nbm - nwm) * 100 + (nbk - nwk) * 165
    msign = 1 if mat100 > 30 else (-1 if mat100 < -30 else 0)

    if USE_TRADE_TERMS and mat100:
        rem = 24 - tot
        if rem:
            sc += (-10 * mat100 * rem) // 2400
            sc += (-11 * mat100 * 3 * rem) // (700 * (tot + 4))
            sc += (-5 * msign * rem) // 24

    if bk and wk and tot <= 10:
        sc -= 15 * msign
    if nbm == 0 and nwm == 0 and abs(nbk - nwk) == 1:
        sc -= 7 if nbk > nwk else -7

    # Precompute empty directional shifts once
    ep4 = emp >> 4
    ep3 = (emp >> 3) & SH_P3
    ep5 = (emp >> 5) & SH_P5
    em4 = emp << 4
    em3 = (emp << 3) & SH_M3
    em5 = (emp << 5) & SH_M5
    ep4_m5 = ep4 & SH_M5
    ep4_p5 = ep4 & SH_P5
    em4_p5 = em4 & SH_P5
    em4_m5 = em4 & SH_M5
    ep3_m5 = (emp >> 3) & SH_M5
    em3_p5 = (emp << 3) & SH_P5

    ub = ((w >> 4) & em5) | ((w >> 5) & em4_p5) | ((w >> 3) & em4_m5) | ((w >> 4) & em3_p5)
    if wk:
        ub |= ((wk << 5) & ep4_m5) | ((wk << 4) & ep5) | ((wk << 4) & ep3_m5) | ((wk << 3) & ep4_p5)
    ub &= emp

    uw = ((b << 5) & ep4_m5) | ((b << 4) & ep5) | ((b << 4) & ep3_m5) | ((b << 3) & ep4_p5)
    if bk:
        uw |= ((bk >> 4) & em5) | ((bk >> 5) & em4_p5) | ((bk >> 3) & em4_m5) | ((bk >> 4) & em3_p5)
    uw &= emp

    # Men mobility (10*safe + 2*unsafe = 10*tot - 8*unsafe) & cramped men
    bm0 = ep4 & bm
    bm1 = ep3 & bm
    bm2 = ep5 & bm
    b_mt = bm0.bit_count() + bm1.bit_count() + bm2.bit_count()
    b_cramp = (bm & ~(bm0 | bm1 | bm2)).bit_count()
    b_mu = (
        ((ub >> 4) & bm).bit_count()
        + (((ub >> 3) & SH_P3) & bm).bit_count()
        + (((ub >> 5) & SH_P5) & bm).bit_count()
    ) if ub else 0

    wm0 = em4 & wm
    wm1 = em3 & wm
    wm2 = em5 & wm
    w_mt = wm0.bit_count() + wm1.bit_count() + wm2.bit_count()
    w_cramp = (wm & ~(wm0 | wm1 | wm2)).bit_count()
    w_mu = (
        ((uw << 4) & wm).bit_count()
        + (((uw << 3) & SH_M3) & wm).bit_count()
        + (((uw << 5) & SH_M5) & wm).bit_count()
    ) if uw else 0

    sc += (b_mt - w_mt) * 10 - (b_mu - w_mu) * 8 + (b_cramp - w_cramp) * 5

    # Kings unsafe mobility & trapped edge kings
    if bk:
        if ub:
            sc -= (
                ((ub >> 4) & bk).bit_count()
                + (((ub >> 3) & SH_P3) & bk).bit_count()
                + (((ub >> 5) & SH_P5) & bk).bit_count()
                + ((ub << 4) & bk).bit_count()
                + (((ub << 3) & SH_M3) & bk).bit_count()
                + (((ub << 5) & SH_M5) & bk).bit_count()
            ) * 3
        bk_edge = bk & MASK_EDGE
        if bk_edge:
            sb_e = emp & ~ub
            k_sact = (
                (sb_e >> 4) | ((sb_e >> 3) & SH_P3) | ((sb_e >> 5) & SH_P5)
                | (sb_e << 4) | ((sb_e << 3) & SH_M3) | ((sb_e << 5) & SH_M5)
            )
            sc -= (bk_edge & ~k_sact).bit_count() * 3
        if mat100 < -30:
            sc += (bk & MASK_DC).bit_count() * 7

    if wk:
        if uw:
            sc += (
                ((uw >> 4) & wk).bit_count()
                + (((uw >> 3) & SH_P3) & wk).bit_count()
                + (((uw >> 5) & SH_P5) & wk).bit_count()
                + ((uw << 4) & wk).bit_count()
                + (((uw << 3) & SH_M3) & wk).bit_count()
                + (((uw << 5) & SH_M5) & wk).bit_count()
            ) * 3
        wk_edge = wk & MASK_EDGE
        if wk_edge:
            sw_e = emp & ~uw
            k_sact = (
                (sw_e >> 4) | ((sw_e >> 3) & SH_P3) | ((sw_e >> 5) & SH_P5)
                | (sw_e << 4) | ((sw_e << 3) & SH_M3) | ((sw_e << 5) & SH_M5)
            )
            sc += (wk_edge & ~k_sact).bit_count() * 3
        if mat100 > 30:
            sc -= (wk & MASK_DC).bit_count() * 7

    # Supported men & center supported & phalanx
    sup_b = ((b << 4) | ((b & SH_P3) << 3) | ((b & SH_P5) << 5)) & bm
    sup_w = ((w >> 4) | ((w & SH_M3) >> 3) | ((w & SH_M5) >> 5)) & wm
    sc += (sup_b.bit_count() - sup_w.bit_count()) * 12
    sc -= ((sup_b & MASK_CTR).bit_count() - (sup_w & MASK_CTR).bit_count()) * 4
    sc += (
        (bm & ((bm & 0x77777777) << 1)).bit_count()
        - (wm & ((wm & 0x77777777) << 1)).bit_count()
    ) * 7

    # Back rank integrity
    if nwm:
        sc += (bm & 0x0000000F).bit_count() * 11
        if (bm & MASK_B_BR) == MASK_B_BR:
            sc += 5
        if (bm & MASK_B_OREO) == MASK_B_OREO:
            sc += 3
    if nbm:
        sc -= (wm & 0xF0000000).bit_count() * 11
        if (wm & MASK_W_BR) == MASK_W_BR:
            sc -= 5
        if (wm & MASK_W_OREO) == MASK_W_OREO:
            sc -= 3

    # Doghole
    if (bm & (1 << 24)) and (wm & (1 << 28)):
        sc += 3
    if (wm & 128) and (bm & 8):
        sc -= 3

    # Imminent promotions (7th rank ready)
    if bm & 0x0F000000:
        sc += (((emp >> 4) | ((emp >> 3) & SH_P3)) & bm & 0x0F000000).bit_count() * (5 if stm == 0 else 3)
    if wm & 0x000000F0:
        sc -= (((emp << 4) | ((emp << 3) & SH_M3)) & wm & 0x000000F0).bit_count() * (5 if stm == 1 else 3)

    # Unstoppable runaway-man race
    ra_bm = bm & (0x0FFFFF00 if tot <= 10 else 0x0FF00000)
    if ra_bm:
        ck_opp = CONE_KING_B[stm]
        rb10 = 0
        while ra_bm:
            lb = ra_bm & -ra_bm
            ra_bm ^= lb
            sq = lb.bit_length() - 1
            if not (wm & CONE_MAN_B[sq]) and not (wk & ck_opp[sq]):
                rb10 += (sq >> 2) + 1
        if rb10:
            sc += (rb10 * 4) // 5
    ra_wm = wm & (0x00FFFFF0 if tot <= 10 else 0x0000FF0)
    if ra_wm:
        ck_opp = CONE_KING_W[stm]
        rw10 = 0
        while ra_wm:
            lb = ra_wm & -ra_wm
            ra_wm ^= lb
            sq = lb.bit_length() - 1
            if not (bm & CONE_MAN_W[sq]) and not (bk & ck_opp[sq]):
                rw10 += 8 - (sq >> 2)
        if rw10:
            sc -= (rw10 * 4) // 5

    # EG tempo & opposition
    if tot <= 12:
        sc += 1 if stm == 0 else -1
    if tot <= 10 and (nbm + nbk) == (nwm + nwk):
        s0 = ((b | w) & MASK_SYS0).bit_count() & 1
        has_move = 1 if s0 == 1 else -1
        sgn = 1 if stm == 0 else -1
        if nbm == 0 and nwm == 0:
            if tot <= 8:
                sc += has_move * sgn
        else:
            sc -= has_move * sgn

    # Centered king-chasing mop-up
    if tot <= 10 and (mat100 >= 60 or mat100 <= -60):
        if mat100 > 0 and bk and (nwm + nwk):
            dsum = 0
            x = bk
            while x:
                lb = x & -x
                x ^= lb
                drow = MANH_DIST[lb.bit_length() - 1]
                y = w
                while y:
                    eb = y & -y
                    y ^= eb
                    dsum += drow[eb.bit_length() - 1]
            nop = nwm + nwk
            sc -= ((dsum - 5 * nbk * nop) * 14) // (nbk * nop)
        elif mat100 < 0 and wk and (nbm + nbk):
            dsum = 0
            x = wk
            while x:
                lb = x & -x
                x ^= lb
                drow = MANH_DIST[lb.bit_length() - 1]
                y = b
                while y:
                    eb = y & -y
                    y ^= eb
                    dsum += drow[eb.bit_length() - 1]
            nop = nbm + nbk
            sc += ((dsum - 5 * nwk * nop) * 14) // (nwk * nop)

    if nc >= 24:
        sc = _draw_b + (((sc - _draw_b) * (40 - nc)) >> 4)
    return sc if stm == 0 else -sc


_tt = {}
_hist = [0] * 2048
_k1 = [0] * 128
_k2 = [0] * 128
_nodes = 0
_limit = 0


def _ab(b, w, k, stm, depth, alpha, beta, nc, ply, tply):
    global _nodes
    _nodes += 1
    if _nodes >= _limit:
        raise SearchAbort
    if nc >= 40:
        return _draw_b if stm == 0 else -_draw_b

    emp = ~(b | w) & MASK32
    if stm == 0:
        w5, w3 = w & SH_P5, w & SH_M5
        t4 = (emp >> 4) & w
        jm = (
            (((emp >> 5) & w5) >> 4)
            | ((t4 & SH_M5) >> 5)
            | ((t4 & SH_P5) >> 3)
            | (((emp >> 3) & w3) >> 4)
        ) & b
        bk = b & k
        if bk:
            u4 = (emp << 4) & w
            jm |= (
                (((emp << 5) & w3) << 4)
                | ((u4 & SH_P5) << 5)
                | ((u4 & SH_M5) << 3)
                | (((emp << 3) & w5) << 4)
            ) & bk
        if depth <= 0 and not jm:
            if not ((((emp >> 4) | ((emp >> 3) & SH_P3) | ((emp >> 5) & SH_P5)) & b)
                    or (bk and (((emp << 4) | ((emp << 3) & SH_M3) | ((emp << 5) & SH_M5)) & bk))):
                return -SCORE_MATE + ply
            if tply >= 400:
                return _draw_b
            return evaluate(b, w, k, stm, nc, emp)
    else:
        b5, b3 = b & SH_P5, b & SH_M5
        u4 = (emp << 4) & b
        jm = (
            (((emp << 5) & b3) << 4)
            | ((u4 & SH_P5) << 5)
            | ((u4 & SH_M5) << 3)
            | (((emp << 3) & b5) << 4)
        ) & w
        wk = w & k
        if wk:
            t4 = (emp >> 4) & b
            jm |= (
                (((emp >> 5) & b5) >> 4)
                | ((t4 & SH_M5) >> 5)
                | ((t4 & SH_P5) >> 3)
                | (((emp >> 3) & b3) >> 4)
            ) & wk
        if depth <= 0 and not jm:
            if not ((((emp << 4) | ((emp << 3) & SH_M3) | ((emp << 5) & SH_M5)) & w)
                    or (wk and (((emp >> 4) | ((emp >> 3) & SH_P3) | ((emp >> 5) & SH_P5)) & wk))):
                return -SCORE_MATE + ply
            if tply >= 400:
                return -_draw_b
            return evaluate(b, w, k, stm, nc, emp)

    orig_a = alpha
    tt_mv = 0
    tt = _tt
    key = (b, w, k, stm)
    ent = tt.get(key)
    if ent is not None:
        td, tf, ts, tt_mv, snc = ent
        if td >= depth and tply < 380 and (nc == snc or (nc < 20 and snc < 20 and (nc if nc > snc else snc) + td < 32 and -25000 < ts < 25000)):
            if ts > 25000:
                ts -= ply
            elif ts < -25000:
                ts += ply
            if tf == 0 or (tf == 1 and ts >= beta) or (tf == 2 and ts <= alpha):
                return ts

    if jm:
        moves = gen_caps(b, w, k, stm, jm, False, emp)
        is_cap = True
    else:
        moves = _gen_quiets_fast(b, w, k, stm, emp)
        is_cap = False
        if not moves:
            return -SCORE_MATE + ply
    if tply >= 400:
        return _draw_b if stm == 0 else -_draw_b

    n_mv = len(moves)
    ext = 1 if (n_mv == 1 and ply < 40) else 0
    nd = depth + ext

    k1 = _k1
    k2 = _k2
    hist = _hist

    if n_mv == 2:
        m0, m1 = moves[0], moves[1]
        c0, c1 = m0[3], m1[3]
        if is_cap:
            s0 = (m0[4] + 100) if c0 == tt_mv else m0[4]
            s1 = (m1[4] + 100) if c1 == tt_mv else m1[4]
        else:
            ka, kb, hb = k1[ply], k2[ply], stm << 10
            s0 = 10000000 if c0 == tt_mv else (500000 if m0[4] else (200000 if c0 == ka else (190000 if c0 == kb else hist[hb | c0])))
            s1 = 10000000 if c1 == tt_mv else (500000 if m1[4] else (200000 if c1 == ka else (190000 if c1 == kb else hist[hb | c1])))
        if s1 > s0:
            moves[0], moves[1] = m1, m0
    elif n_mv > 2:
        if is_cap:
            pairs = [((((m[4] + 100) if m[3] == tt_mv else m[4]) << 7) | (127 - idx), m) for idx, m in enumerate(moves)]
        else:
            ka, kb, hb = k1[ply], k2[ply], stm << 10
            pairs = []
            for idx, m in enumerate(moves):
                c = m[3]
                s = 10000000 if c == tt_mv else (500000 if m[4] else (200000 if c == ka else (190000 if c == kb else hist[hb | c])))
                pairs.append(((s << 7) | (127 - idx), m))
        pairs.sort(reverse=True)
        moves = [t[1] for t in pairs]

    fut = False
    if not is_cap and not ext and nd == 1 and alpha > -25000 and beta < 25000 and nc < 24 and (b | w).bit_count() > 8:
        se = evaluate(b, w, k, stm, nc, emp)
        if se + 115 <= alpha:
            fut = True

    nstm = stm ^ 1
    nnc = 0 if is_cap else (nc + 1)
    best_sc = -SCORE_INF
    best_c = moves[0][3]

    for i, (nb, nw, nk, code, pr) in enumerate(moves):
        if fut and i >= 2 and not pr:
            continue
        if i == 0:
            sc = -_ab(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)
        else:
            r = 0
            if not is_cap and not pr and not ext and nd >= 3 and i >= 3:
                r = 2 if (nd >= 6 and i >= 8) else 1
            sc = -_ab(nb, nw, nk, nstm, nd - 1 - r, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
            if sc > alpha and r:
                sc = -_ab(nb, nw, nk, nstm, nd - 1, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
            if alpha < sc < beta:
                sc = -_ab(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)

        if sc > best_sc:
            best_sc = sc
            best_c = code
            if sc > alpha:
                alpha = sc
                if alpha >= beta:
                    if not is_cap:
                        if k1[ply] != code:
                            k2[ply] = k1[ply]
                            k1[ply] = code
                        hist[(stm << 10) | code] += nd * nd
                    break

    if tply < 380:
        ts = best_sc
        if ts > 25000:
            ts += ply
        elif ts < -25000:
            ts -= ply
        tf = 2 if best_sc <= orig_a else (1 if best_sc >= beta else 0)
        tt[key] = (depth, tf, ts, best_c, nc)
    return best_sc


class Engine:
    def __init__(self):
        self.tt = {}
        self.hist = [0] * 2048
        self.k1 = [0] * 128
        self.k2 = [0] * 128
        self.nodes = 0
        self.limit = 0
        self.bank_left = 0
        self.last_ply = 999
        self.last_opp = -1
        self.last_score = 0

    def new_game(self):
        self.tt.clear()
        self.hist[:] = [0] * 2048
        self.last_ply = 999
        self.last_score = 0

    def game_bank(self, opp_rating):
        for lim, mult in ((750, 5), (1000, 9), (1250, 34), (1450, 50)):
            if opp_rating <= lim:
                return BASE_NODES * mult
        return BASE_NODES * 43

    def budget(self, plies, pieces, mat, n_legal):
        lim = self.bank_left // max(14, 32 - (plies >> 1))
        if pieces <= 6 and -80 < mat < 80:
            lim >>= 1
        if n_legal <= 2:
            lim = (lim * 3) >> 2
        if self.bank_left > 500 and lim > self.bank_left:
            lim = self.bank_left
        return max(500, lim)

    def choose_move(self, pos_str, legal_moves, opp_rating, plies):
        global _tt, _hist, _k1, _k2, _nodes, _limit, _draw_b
        self.nodes = 0
        if plies <= self.last_ply or opp_rating != self.last_opp:
            self.bank_left = self.game_bank(opp_rating)
        self.last_ply = plies
        self.last_opp = opp_rating
        if len(legal_moves) == 1:
            return legal_moves[0]
        if len(self.tt) > 180000:
            self.tt.clear()
        self.k1 = [0] * 128
        self.k2 = [0] * 128

        board_s, side_s, nc_s = pos_str.split()
        b = w = k = 0
        for i, ch in enumerate(board_s):
            if ch != ".":
                bit = 1 << i
                if ch in "bB":
                    b |= bit
                else:
                    w |= bit
                if ch.isupper():
                    k |= bit
        stm = 0 if side_s == "b" else 1
        nc = int(nc_s)

        if opp_rating <= 1480:
            c_our = CONTEMPT_H0
        elif opp_rating <= 1850:
            c_our = CONTEMPT_H1
        else:
            c_our = CONTEMPT_H2
        _draw_b = -c_our if stm == 0 else c_our

        jm = jump_mask(b, w, k, stm)
        is_cap = bool(jm)
        rmoves = gen_caps(b, w, k, stm, jm, True) if is_cap else gen_quiets(b, w, k, stm, True)
        legal_set = set(legal_moves)
        rmoves = [m for m in rmoves if m[5] in legal_set]
        if not rmoves:
            return legal_moves[0]
        if len(rmoves) == 1:
            return rmoves[0][5]

        if not self.hist:
            self.hist = [0] * 2048
        _tt = self.tt
        _hist = self.hist
        _k1 = self.k1
        _k2 = self.k2
        _nodes = 0
        pieces = (b | w).bit_count()
        mat = ((b & ~k).bit_count() - (w & ~k).bit_count()) * 100 + ((b & k).bit_count() - (w & k).bit_count()) * 165
        _limit = self.limit = self.budget(plies, pieces, mat, len(rmoves))
        nstm = stm ^ 1
        nnc = 0 if is_cap else (nc + 1)

        best_mv = rmoves[0][5]
        prev_sc = 0
        same_cnt = 0

        for depth in range(1, 30):
            if depth > 1 and _nodes * 2 >= _limit:
                break
            win = 40 if depth >= 4 else SCORE_INF
            alpha = max(-SCORE_INF, prev_sc - win)
            beta = min(SCORE_INF, prev_sc + win)
            part_mv = None
            try:
                while True:
                    cur_best_idx = 0
                    cur_best_sc = -SCORE_INF
                    sec_sc = -SCORE_INF
                    part_mv = None
                    a = alpha
                    for i, (nb, nw, nk, code, pr, mstr) in enumerate(rmoves):
                        if i == 0:
                            sc = -_ab(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
                        else:
                            sc = -_ab(nb, nw, nk, nstm, depth - 1, -a - 1, -a, nnc, 1, plies + 1)
                            if a < sc < beta:
                                sc = -_ab(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
                        if sc > cur_best_sc:
                            if i > 0:
                                sec_sc = cur_best_sc
                                part_mv = mstr
                            cur_best_sc = sc
                            cur_best_idx = i
                            if sc > a:
                                a = sc
                                if a >= beta:
                                    break
                        elif i > 0 and sc > sec_sc:
                            sec_sc = sc
                    if cur_best_sc <= alpha and alpha > -SCORE_INF:
                        alpha = -SCORE_INF
                    elif cur_best_sc >= beta and beta < SCORE_INF:
                        beta = SCORE_INF
                    else:
                        break
                new_mv = rmoves[cur_best_idx][5]
                same_cnt = (same_cnt + 1) if (depth > 1 and new_mv == best_mv) else 1
                best_mv = new_mv
                prev_sc = cur_best_sc
                if cur_best_idx:
                    rmoves.insert(0, rmoves.pop(cur_best_idx))
                if abs(prev_sc) > 25000:
                    break
                if depth >= 7 and same_cnt >= 3 and cur_best_idx == 0 and cur_best_sc - sec_sc >= 150:
                    if _nodes * 20 >= _limit * 7:
                        break
                    _limit = min(_limit, max(_nodes + 1, (_limit * 7) // 20))
            except SearchAbort:
                if part_mv is not None:
                    best_mv = part_mv
                break

        self.nodes = _nodes
        self.last_score = prev_sc
        self.bank_left = max(0, self.bank_left - _nodes)
        return best_mv


def main():
    import urllib.request
    url = os.environ["MAKEFUN_ENV_URL"]
    hdrs = {"Content-Type": "application/json"}

    def post(path, payload):
        body = json.dumps(payload).encode()
        for _ in range(2):
            try:
                req = urllib.request.Request(url + path, data=body, headers=hdrs)
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.loads(resp.read())
            except Exception:
                pass
        raise SystemExit

    eng = Engine()
    while True:
        st = post("/game", {})
        if st.get("status") == "done":
            break
        eng.new_game()
        gid = st["game"]
        opp = st.get("opponent_rating", 1200)
        while st.get("status") == "your_move":
            mv = eng.choose_move(st["position"], st["legal_moves"], opp, st.get("plies", 0))
            st = post("/move", {"game": gid, "move": mv})


if __name__ == "__main__":
    main()
