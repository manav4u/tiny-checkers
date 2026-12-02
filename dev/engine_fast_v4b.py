"""Optimized clean search engine (v4b): exact parity with s3b/fast_v4 + fast eval & _ab.

Speedups over engine_fast_v4:
  1. 16-bit half-board lookup tables for PST + piece counts (eliminates ~15 bit_count() calls/eval).
  2. Inline jump_mask & has_quiet inside _ab (eliminates ~280k Python call frames / 212k nodes).
  3. Inline move ordering without Python key= callback (_mkey / _ckey eliminated).
  4. Fast-path eval when tot > 10 (skips mop-up check) and bitmask tricks.
"""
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
INF = 40000
MATE = 30000
BASE_NODES = 24000

RC = tuple(((i >> 2), ((i & 3) << 1) | ((i >> 2) & 1)) for i in range(32))
SQ = tuple(f"{'abcdefgh'[f]}{r + 1}" for r, f in RC)
POS = {rc: i for i, rc in enumerate(RC)}
DIST = tuple(tuple(abs(r1 - r2) + abs(f1 - f2) for r2, f2 in RC) for r1, f1 in RC)
CNTR_D = tuple(abs(2 * r - 7) + abs(2 * f - 7) for r, f in RC)

_ju, _jd, _jk = [], [], []
for _i, (_r, _f) in enumerate(RC):
    u, d = [], []
    for dr, df in ((1, -1), (1, 1)):
        m, l = POS.get((_r + dr, _f + df)), POS.get((_r + 2 * dr, _f + 2 * df))
        if m is not None and l is not None:
            u.append((1 << m, l, 1 << l))
    for dr, df in ((-1, -1), (-1, 1)):
        m, l = POS.get((_r + dr, _f + df)), POS.get((_r + 2 * dr, _f + 2 * df))
        if m is not None and l is not None:
            d.append((1 << m, l, 1 << l))
    _ju.append(tuple(u))
    _jd.append(tuple(d))
    _jk.append(tuple(u + d))
J_UP, J_DN, J_K = tuple(_ju), tuple(_jd), tuple(_jk)


def _build_s3b_tables():
    # Exact match to s3b PST: adv + ctr - edge, plus backrank(6) separated since guarded by nwm/nbm
    adv_b = [0] * 8 + [4] * 8 + [8] * 4 + [18] * 4 + [36] * 4 + [0] * 4
    mp = [0] * 32
    kp = [0] * 32
    for s in range(32):
        c = 8 if (CTR >> s) & 1 else 0
        e = 1 if (EDGE >> s) & 1 else 0
        mp[s] = c - 2 * e + adv_b[s]
        kp[s] = c - 10 * e

    def mk_half(vals, mirror):
        t0 = [0] * 65536
        t1 = [0] * 65536
        for v in range(65536):
            cnt = v.bit_count()
            s0 = s1 = 0
            x = v
            while x:
                lb = x & -x; x ^= lb
                b0 = lb.bit_length() - 1
                b1 = b0 + 16
                s0 += vals[31 - b0 if mirror else b0]
                s1 += vals[31 - b1 if mirror else b1]
            # Pack: count in bits 20..27, signed sum+8192 in bits 0..19
            t0[v] = (cnt << 20) | (s0 + 8192)
            t1[v] = (cnt << 20) | (s1 + 8192)
        return tuple(t0), tuple(t1)

    return mk_half(mp, False), mk_half(mp, True), mk_half(kp, False), mk_half(kp, True)


(_BM0, _BM1), (_WM0, _WM1), (_BK0, _BK1), (_WK0, _WK1) = _build_s3b_tables()


class _Stop(Exception):
    pass


def jump_mask(b, w, k, stm, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    if stm == 0:
        m1, m2 = w & M1, w & M2
        t4 = (emp >> 4) & w
        j = ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & b
        bk = b & k
        if bk:
            u4 = (emp << 4) & w
            j |= ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & bk
        return j
    m1, m2 = b & M1, b & M2
    u4 = (emp << 4) & b
    j = ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & w
    wk = w & k
    if wk:
        t4 = (emp >> 4) & b
        j |= ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & wk
    return j


def has_quiet(b, w, k, stm, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    if stm == 0:
        if (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & b):
            return True
        bk = b & k
        return bool(bk and (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & bk))
    if (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & w):
        return True
    wk = w & k
    return bool(wk and (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & wk))


def _cap_dfs(s, cop, ck, cnt, path, my_base, is_k, promo, tbl, sq, stm, with_str, out, emp):
    found = False
    for mb, lsq, lb in tbl[s]:
        if (cop & mb) and (emp & lb):
            found = True
            nop = cop ^ mb
            nk = ck & ~mb
            npath = (path + SQ[lsq]) if with_str else ""
            if not is_k and (lb & promo):
                nmy = my_base | lb
                t = (nmy, nop, nk | lb, (sq << 5) | lsq, cnt + 2) if stm == 0 else (nop, nmy, nk | lb, (sq << 5) | lsq, cnt + 2)
                out.append(t + (npath,) if with_str else t)
            else:
                _cap_dfs(lsq, nop, nk, cnt + 1, npath, my_base, is_k, promo, tbl, sq, stm, with_str, out, emp | mb)
    if not found and cnt:
        eb = 1 << s
        nmy = my_base | eb
        nkk = (ck | eb) if is_k else ck
        t = (nmy, cop, nkk, (sq << 5) | s, cnt) if stm == 0 else (cop, nmy, nkk, (sq << 5) | s, cnt)
        out.append(t + (path,) if with_str else t)


def gen_caps(b, w, k, stm, jmask, with_str=False, emp=None):
    out = []
    if emp is None:
        emp = ~(b | w) & ALL
    if stm == 0:
        my, op, promo, mtbl = b, w, 0xF0000000, J_UP
    else:
        my, op, promo, mtbl = w, b, 0x0000000F, J_DN
    while jmask:
        sb = jmask & -jmask
        jmask ^= sb
        sq = sb.bit_length() - 1
        is_k = k & sb
        my_base = my ^ sb
        k_base = (k ^ sb) if is_k else k
        tbl = J_K if is_k else mtbl
        emp_lifted = emp | sb
        sq_path = SQ[sq] if with_str else ""
        sq5 = sq << 5
        for mb, lsq, lb in tbl[sq]:
            if (op & mb) and (emp_lifted & lb):
                nop = op ^ mb
                nk = k_base & ~mb
                if not is_k and (lb & promo):
                    nmy = my_base | lb
                    t = (nmy, nop, nk | lb, sq5 | lsq, 2) if stm == 0 else (nop, nmy, nk | lb, sq5 | lsq, 2)
                    out.append(t + (sq_path + SQ[lsq],) if with_str else t)
                else:
                    nemp = emp_lifted | mb
                    has_next = False
                    for mb2, _, lb2 in tbl[lsq]:
                        if (nop & mb2) and (nemp & lb2):
                            has_next = True
                            break
                    if not has_next:
                        nmy = my_base | lb
                        nkk = (nk | lb) if is_k else nk
                        t = (nmy, nop, nkk, sq5 | lsq, 1) if stm == 0 else (nop, nmy, nkk, sq5 | lsq, 1)
                        out.append(t + (sq_path + SQ[lsq],) if with_str else t)
                    else:
                        _cap_dfs(lsq, nop, nk, 1, (sq_path + SQ[lsq]) if with_str else "",
                                 my_base, is_k, promo, tbl, sq, stm, with_str, out, nemp)
    return out


def gen_quiets(b, w, k, stm, with_str=False, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    out = []
    out_app = out.append
    if stm == 0:
        mm = b & ~k
        if mm:
            srcs = (emp >> 4) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 4; tb = sb << 4
                pr = 1 if to >= 28 else 0
                t = ((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
            srcs = ((emp >> 3) & ME) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 3; tb = sb << 3
                pr = 1 if to >= 28 else 0
                t = ((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
            srcs = ((emp >> 5) & M1) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq + 5; tb = sb << 5
                pr = 1 if to >= 28 else 0
                t = ((b ^ sb) | tb, w, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
        mk = b & k
        if mk:
            for d, srcs in (
                (4, (emp >> 4) & mk),
                (3, ((emp >> 3) & ME) & mk),
                (5, ((emp >> 5) & M1) & mk),
                (-4, (emp << 4) & mk),
                (-3, ((emp << 3) & MO) & mk),
                (-5, ((emp << 5) & M2) & mk),
            ):
                while srcs:
                    sb = srcs & -srcs; srcs ^= sb
                    sq = sb.bit_length() - 1; to = sq + d
                    tb = (sb << d) if d > 0 else (sb >> -d)
                    t = ((b ^ sb) | tb, w, (k ^ sb) | tb, (sq << 5) | to, 0)
                    out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
    else:
        mm = w & ~k
        if mm:
            srcs = (emp << 4) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 4; tb = sb >> 4
                pr = 1 if to < 4 else 0
                t = (b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
            srcs = ((emp << 3) & MO) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 3; tb = sb >> 3
                pr = 1 if to < 4 else 0
                t = (b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
            srcs = ((emp << 5) & M2) & mm
            while srcs:
                sb = srcs & -srcs; srcs ^= sb
                sq = sb.bit_length() - 1; to = sq - 5; tb = sb >> 5
                pr = 1 if to < 4 else 0
                t = (b, (w ^ sb) | tb, k | tb if pr else k, (sq << 5) | to, pr)
                out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
        mk = w & k
        if mk:
            for d, srcs in (
                (4, (emp >> 4) & mk),
                (3, ((emp >> 3) & ME) & mk),
                (5, ((emp >> 5) & M1) & mk),
                (-4, (emp << 4) & mk),
                (-3, ((emp << 3) & MO) & mk),
                (-5, ((emp << 5) & M2) & mk),
            ):
                while srcs:
                    sb = srcs & -srcs; srcs ^= sb
                    sq = sb.bit_length() - 1; to = sq + d
                    tb = (sb << d) if d > 0 else (sb >> -d)
                    t = (b, (w ^ sb) | tb, (k ^ sb) | tb, (sq << 5) | to, 0)
                    out_app(t + (SQ[sq] + SQ[to],) if with_str else t)
    return out


def evaluate(b, w, k, stm, nc, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    bk = b & k
    wk = w & k
    bm = b ^ bk
    wm = w ^ wk

    pm_b = _BM0[bm & 65535] + _BM1[bm >> 16]
    pm_w = _WM0[wm & 65535] + _WM1[wm >> 16]
    pk_b = _BK0[bk & 65535] + _BK1[bk >> 16]
    pk_w = _WK0[wk & 65535] + _WK1[wk >> 16]

    nbm = pm_b >> 20
    nwm = pm_w >> 20
    nbk = pk_b >> 20
    nwk = pk_w >> 20
    tot = nbm + nwm + nbk + nwk

    kv = 178 if tot <= 10 else 164
    mat = (nbm - nwm) * 100 + (nbk - nwk) * kv
    sc = mat + (mat * (24 - tot)) // 48
    sc += ((pm_b & 0xFFFFF) - (pm_w & 0xFFFFF)) + ((pk_b & 0xFFFFF) - (pk_w & 0xFFFFF))

    if bm & 0x0F000000:
        sc += (((emp >> 4) | ((emp >> 3) & ME)) & bm & 0x0F000000).bit_count() * (26 if stm == 0 else 16)
    if wm & 0x000000F0:
        sc -= (((emp << 4) | ((emp << 3) & MO)) & wm & 0x000000F0).bit_count() * (26 if stm == 1 else 16)

    if nwm:
        sc += (bm & 0x0000000F).bit_count() * 6
        if (bm & B_BR) == B_BR:
            sc += 14
        if (bm & B_OREO) == B_OREO:
            sc += 8
    if nbm:
        sc -= (wm & 0xF0000000).bit_count() * 6
        if (wm & W_BR) == W_BR:
            sc -= 14
        if (wm & W_OREO) == W_OREO:
            sc -= 8

    if tot <= 10 and (mat >= 60 or mat <= -60):
        if mat > 0 and bk:
            sc += _mop(bk, w, wk, nbk, nwm + nwk)
        elif mat < 0 and wk:
            sc -= _mop(wk, b, bk, nwk, nbm + nbk)

    sc += 5 if stm == 0 else -5

    if nc >= 24:
        sc = (sc * (40 - nc)) >> 4

    return sc if stm == 0 else -sc


def _mop(myk, opa, opk, nmk, nop):
    dsum = 0
    x = myk
    while x:
        lb = x & -x
        x ^= lb
        drow = DIST[lb.bit_length() - 1]
        ty = opa
        while ty:
            eb = ty & -ty
            ty ^= eb
            dsum += drow[eb.bit_length() - 1]
    sc = -((dsum * 4) // (nmk * nop))
    ty = opa
    while ty:
        eb = ty & -ty
        ty ^= eb
        sc += CNTR_D[eb.bit_length() - 1] * 2
    return sc - (opk & DC).bit_count() * 14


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
        raise _Stop
    if nc >= 40:
        return 0

    emp = ~(b | w) & ALL
    if stm == 0:
        m1, m2 = w & M1, w & M2
        t4 = (emp >> 4) & w
        jm = ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & b
        bk = b & k
        if bk:
            u4 = (emp << 4) & w
            jm |= ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & bk
        if depth <= 0 and not jm:
            if not ((((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & b) or
                    (bk and (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & bk))):
                return -MATE + ply
            if tply >= 400:
                return 0
            return evaluate(b, w, k, stm, nc, emp)
    else:
        m1, m2 = b & M1, b & M2
        u4 = (emp << 4) & b
        jm = ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & w
        wk = w & k
        if wk:
            t4 = (emp >> 4) & b
            jm |= ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & wk
        if depth <= 0 and not jm:
            if not ((((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & w) or
                    (wk and (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & wk))):
                return -MATE + ply
            if tply >= 400:
                return 0
            return evaluate(b, w, k, stm, nc, emp)

    orig_a = alpha
    use_tt = nc < 28
    tt_mv = 0
    tt = _tt
    key = (b, w, k, stm)
    if use_tt:
        ent = tt.get(key)
        if ent is not None:
            td, tf, ts, tt_mv = ent
            if td >= depth:
                if ts > 25000:
                    ts -= ply
                elif ts < -25000:
                    ts += ply
                if tf == 0:
                    return ts
                if tf == 1 and ts >= beta:
                    return ts
                if tf == 2 and ts <= alpha:
                    return ts

    if jm:
        moves = gen_caps(b, w, k, stm, jm, False, emp)
        is_cap = True
    else:
        moves = gen_quiets(b, w, k, stm, False, emp)
        is_cap = False
        if not moves:
            return -MATE + ply
    if tply >= 400:
        return 0

    n_mv = len(moves)
    ext = 1 if (n_mv == 1 and ply < 40) else 0
    nd = depth + ext

    k1 = _k1
    k2 = _k2
    hist = _hist

    if n_mv > 1:
        if is_cap:
            if n_mv == 2:
                m0, m1m = moves[0], moves[1]
                s0 = (m0[4] + 100) if m0[3] == tt_mv else m0[4]
                s1 = (m1m[4] + 100) if m1m[3] == tt_mv else m1m[4]
                if s1 > s0:
                    moves[0], moves[1] = m1m, m0
            else:
                scored = [((m[4] + 100) if m[3] == tt_mv else m[4], -idx, m) for idx, m in enumerate(moves)]
                scored.sort(reverse=True)
                moves = [t[2] for t in scored]
        else:
            ka = k1[ply]; kb = k2[ply]; hb = stm << 10
            if n_mv == 2:
                m0, m1m = moves[0], moves[1]
                c0 = m0[3]; c1 = m1m[3]
                s0 = 10000000 if c0 == tt_mv else (500000 if m0[4] else (200000 if c0 == ka else (190000 if c0 == kb else hist[hb | c0])))
                s1 = 10000000 if c1 == tt_mv else (500000 if m1m[4] else (200000 if c1 == ka else (190000 if c1 == kb else hist[hb | c1])))
                if s1 > s0:
                    moves[0], moves[1] = m1m, m0
            else:
                scored = []
                for idx, m in enumerate(moves):
                    c = m[3]
                    s = 10000000 if c == tt_mv else (500000 if m[4] else (200000 if c == ka else (190000 if c == kb else hist[hb | c])))
                    scored.append((s, -idx, m))
                scored.sort(reverse=True)
                moves = [t[2] for t in scored]

    fut = False
    if not is_cap and not ext and nd == 1 and alpha > -25000 and beta < 25000 and nc < 24 and (b | w).bit_count() > 8:
        se = evaluate(b, w, k, stm, nc, emp)
        if se + 115 <= alpha:
            fut = True

    nstm = stm ^ 1
    nnc = 0 if is_cap else (nc + 1)
    best_sc = -INF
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
                        hk = (stm << 10) | code
                        hist[hk] += nd * nd
                    break

    if use_tt:
        ts = best_sc
        if ts > 25000:
            ts += ply
        elif ts < -25000:
            ts -= ply
        tf = 2 if best_sc <= orig_a else (1 if best_sc >= beta else 0)
        tt[key] = (depth, tf, ts, best_c)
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
        global _tt, _hist, _k1, _k2, _nodes, _limit
        self.nodes = 0
        if plies <= self.last_ply or opp_rating != self.last_opp:
            self.bank_left = self.game_bank(opp_rating)
        self.last_ply = plies
        self.last_opp = opp_rating
        if len(legal_moves) == 1:
            return legal_moves[0]
        if len(self.tt) > 160000:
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
        mat = ((b & ~k).bit_count() - (w & ~k).bit_count()) * 100 + ((b & k).bit_count() - (w & k).bit_count()) * (178 if pieces <= 10 else 164)
        _limit = self.limit = self.budget(plies, pieces, mat, len(rmoves))
        nstm = stm ^ 1
        nnc = 0 if is_cap else (nc + 1)

        best_mv = rmoves[0][5]
        prev_sc = 0
        same_cnt = 0

        for depth in range(1, 30):
            if depth > 1 and _nodes * 2 >= _limit:
                break
            win = 40 if depth >= 4 else INF
            alpha = max(-INF, prev_sc - win)
            beta = min(INF, prev_sc + win)
            part_mv = None
            try:
                while True:
                    cur_best_idx = 0
                    cur_best_sc = -INF
                    sec_sc = -INF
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
                    if cur_best_sc <= alpha and alpha > -INF:
                        alpha = -INF
                    elif cur_best_sc >= beta and beta < INF:
                        beta = INF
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
            except _Stop:
                if part_mv is not None:
                    best_mv = part_mv
                break

        self.nodes = _nodes
        self.bank_left = max(0, self.bank_left - _nodes)
        return best_mv
