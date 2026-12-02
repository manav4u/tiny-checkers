import json, os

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

def _pst_tables():
    adv = [0] * 8 + [4] * 8 + [8] * 4 + [18] * 4 + [36] * 4 + [0] * 4
    mp = [0] * 32
    kp = [0] * 32
    for s in range(32):
        c = 8 if (CTR >> s) & 1 else 0
        e = (EDGE >> s) & 1
        mp[s] = c - 2 * e + adv[s]
        kp[s] = c - 10 * e
    def build(mg, eg, mirror):
        tabs = []
        for c in range(4):
            tab = [0] * 256
            for byte in range(256):
                t = 0
                for bit in range(8):
                    if (byte >> bit) & 1:
                        s = c * 8 + bit
                        s = 31 - s if mirror else s
                        t += ((mg[s] + 256) << 16) | (eg[s] + 256)
                tab[byte] = t
            tabs.append(tuple(tab))
        return tuple(tabs)
    mmg = [100 + mp[s] for s in range(32)]
    kmg = [164 + kp[s] for s in range(32)]
    keg = [178 + kp[s] for s in range(32)]
    return build(mmg, mmg, False), build(mmg, mmg, True), build(kmg, keg, False), build(kmg, keg, True)

_LBM, _LWM, _LBK, _LWK = _pst_tables()
INF = 40000
MATE = 30000

BASE_NODES = 33600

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


class _Stop(Exception):
    pass


UP = ((4, 0xFFFFFFFF), (3, ME), (5, M1))
DN = ((-4, 0xFFFFFFFF), (-3, MO), (-5, M2))
UP_DN = UP + DN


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
        if bk and (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & bk):
            return True
        return False
    if (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & w):
        return True
    wk = w & k
    if wk and (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & wk):
        return True
    return False


def _cap_dfs(s, cop, ck, cnt, path, my_base, is_k, promo, tbl, sq, stm, with_str, out):
    emp = ~(my_base | cop) & ALL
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
                _cap_dfs(lsq, nop, nk, cnt + 1, npath, my_base, is_k, promo, tbl, sq, stm, with_str, out)
    if not found and cnt:
        eb = 1 << s
        nmy = my_base | eb
        nkk = (ck | eb) if is_k else ck
        t = (nmy, cop, nkk, (sq << 5) | s, cnt) if stm == 0 else (cop, nmy, nkk, (sq << 5) | s, cnt)
        out.append(t + (path,) if with_str else t)


def gen_caps(b, w, k, stm, jmask, with_str=False):
    out = []
    if stm == 0:
        my, op, promo, mtbl = b, w, 0xF0000000, J_UP
    else:
        my, op, promo, mtbl = w, b, 0x0000000F, J_DN
    while jmask:
        sb = jmask & -jmask
        jmask ^= sb
        sq = sb.bit_length() - 1
        is_k = bool(k & sb)
        my_base = my ^ sb
        k_base = (k ^ sb) if is_k else k
        tbl = J_K if is_k else mtbl
        _cap_dfs(sq, op, k_base, 0, SQ[sq] if with_str else "", my_base, is_k, promo, tbl, sq, stm, with_str, out)
    return out


def gen_quiets(b, w, k, stm, with_str=False, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    out = []
    if stm == 0:
        my, op, promo, fwd = b, w, 0xF0000000, UP
    else:
        my, op, promo, fwd = w, b, 0x0000000F, DN
    mk = my & k
    for pieces, dirs, isk in ((my ^ mk, fwd, 0), (mk, UP_DN, 1)):
        if not pieces:
            continue
        for d, mask in dirs:
            srcs = (((emp >> d) if d > 0 else (emp << -d)) & pieces) & mask
            while srcs:
                sb = srcs & -srcs
                srcs ^= sb
                sq = sb.bit_length() - 1
                to = sq + d
                tb = 1 << to
                nmy = (my ^ sb) | tb
                if isk:
                    nk, pr = (k ^ sb) | tb, 0
                elif tb & promo:
                    nk, pr = k | tb, 1
                else:
                    nk, pr = k, 0
                code = (sq << 5) | to
                t = (nmy, op, nk, code, pr) if stm == 0 else (op, nmy, nk, code, pr)
                out.append(t + (SQ[sq] + SQ[to],) if with_str else t)
    return out


def evaluate_ref(b, w, k, stm, nc, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    bk = b & k
    wk = w & k
    bm = b ^ bk
    wm = w ^ wk
    nbm = bm.bit_count()
    nwm = wm.bit_count()
    nbk = bk.bit_count()
    nwk = wk.bit_count()
    tot = nbm + nwm + nbk + nwk

    kv = 178 if tot <= 10 else 164
    mat = (nbm - nwm) * 100 + (nbk - nwk) * kv
    sc = mat + (mat * (24 - tot)) // 48

    sc += ((b & CTR).bit_count() - (w & CTR).bit_count()) * 8
    sc -= ((bk & EDGE).bit_count() - (wk & EDGE).bit_count()) * 10
    sc -= ((bm & EDGE).bit_count() - (wm & EDGE).bit_count()) * 2

    sc += ((bm & 0x0FFF0000).bit_count() - (wm & 0x0000FFF0).bit_count()) * 8
    sc += ((bm & 0x0FF00000).bit_count() - (wm & 0x00000FF0).bit_count()) * 10
    sc += ((bm & 0x0F000000).bit_count() - (wm & 0x000000F0).bit_count()) * 18
    sc += ((bm & 0x0000FF00).bit_count() - (wm & 0x00FF0000).bit_count()) * 4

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



def evaluate(b, w, k, stm, nc, emp=None):
    if emp is None:
        emp = ~(b | w) & ALL
    bk = b & k
    wk = w & k
    bm = b ^ bk
    wm = w ^ wk
    nbm = bm.bit_count()
    nwm = wm.bit_count()
    nbk = bk.bit_count()
    nwk = wk.bit_count()
    tot = nbm + nwm + nbk + nwk

    phase = tot if tot < 24 else 24
    pb = (_LBM[0][bm & 255] + _LBM[1][(bm >> 8) & 255] + _LBM[2][(bm >> 16) & 255] + _LBM[3][bm >> 24]
          + _LBK[0][bk & 255] + _LBK[1][(bk >> 8) & 255] + _LBK[2][(bk >> 16) & 255] + _LBK[3][bk >> 24])
    pw = (_LWM[0][wm & 255] + _LWM[1][(wm >> 8) & 255] + _LWM[2][(wm >> 16) & 255] + _LWM[3][wm >> 24]
          + _LWK[0][wk & 255] + _LWK[1][(wk >> 8) & 255] + _LWK[2][(wk >> 16) & 255] + _LWK[3][wk >> 24])
    nb = nbm + nbk
    nw = nwm + nwk
    mg = (pb >> 16) - (pw >> 16) - 256 * (nb - nw)
    eg = (pb & 0xFFFF) - (pw & 0xFFFF) - 256 * (nb - nw)
    sc = (mg * phase + eg * (24 - phase)) // 24
    mat = (((nbm - nwm) * 100 + (nbk - nwk) * 164) * phase
           + ((nbm - nwm) * 100 + (nbk - nwk) * 178) * (24 - phase)) // 24
    sc += (mat * (24 - tot)) // 48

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
_m_tt = 0
_m_ka = 0
_m_kb = 0
_m_hb = 0



_TB = {}
_REV16 = [int(format(i, '016b')[::-1], 2) for i in range(65536)]

def _rev32(m):
    return (_REV16[m & 0xFFFF] << 16) | _REV16[m >> 16]

def _canon(b, w, k, stm):
    mb, mw, mk = _rev32(w), _rev32(b), _rev32(k)
    if (b, w, k, stm) <= (mb, mw, mk, stm ^ 1):
        return (b, w, k, stm)
    return (mb, mw, mk, stm ^ 1)

def _tb_probe(b, w, k, stm, nc, ply):
    r = _TB.get(_canon(b, w, k, stm))
    if r is None:
        return None
    wdl, dtm = r
    if wdl == 0:
        return 0
    if nc + dtm >= 40:
        # kings-only 3-piece: no mid-line capture can reset nc without
        # ending the game, so a result past the 40-ply horizon is a draw
        if k == (b | w):
            return 0
        return None
    return (MATE - ply - dtm) if wdl == 1 else (-MATE + ply + dtm)

def _build_tb():
    from collections import deque
    from array import array
    import itertools
    tab = {}
    prev = []
    for ntot in (2, 3):
        index = {}
        states = []
        for combo in itertools.combinations(range(32), ntot):
            for roles in itertools.product(range(4), repeat=ntot):
                nb = 0
                for r in roles:
                    if r < 2:
                        nb += 1
                if nb == 0 or nb == ntot:
                    continue
                b = w = k = 0
                ok = True
                for s, r in zip(combo, roles):
                    bit = 1 << s
                    if r == 0:
                        b |= bit
                        k |= bit
                    elif r == 1:
                        if s >= 28:
                            ok = False
                            break
                        b |= bit
                    elif r == 2:
                        w |= bit
                        k |= bit
                    else:
                        if s < 4:
                            ok = False
                            break
                        w |= bit
                if not ok:
                    continue
                for stm in (0, 1):
                    st = (b, w, k, stm)
                    if _canon(*st) == st:
                        index[st] = len(states)
                        states.append(st)
        n = len(states)
        wdl = bytearray(n)
        dtm = array('h', [0]) * n
        outdeg = array('i', [0]) * n
        children = array('i')
        extern = []
        starts = array('i', [0]) * (n + 1)
        for i, (b, w, k, stm) in enumerate(states):
            jm = jump_mask(b, w, k, stm)
            moves = gen_caps(b, w, k, stm, jm) if jm else gen_quiets(b, w, k, stm)
            starts[i] = len(children)
            if not moves:
                wdl[i] = 2
                continue
            deg = 0
            for (cb, cw, ck, code, pr) in moves:
                if (cw if stm == 0 else cb) == 0:
                    res = (2, 0)
                elif (cb | cw).bit_count() == ntot:
                    children.append(index[_canon(cb, cw, ck, stm ^ 1)])
                    deg += 1
                    continue
                else:
                    res = None
                    ck2 = _canon(cb, cw, ck, stm ^ 1)
                    for t in prev:
                        if ck2 in t:
                            res = t[ck2]
                            break
                    if res is None:
                        res = (0, 0)
                extern.append(res)
                children.append(-1 - (len(extern) - 1))
                if res[0] != 1:
                    deg += 1
            outdeg[i] = deg
        starts[n] = len(children)
        pcount = array('i', [0]) * n
        for i in range(n):
            for c in range(starts[i], starts[i + 1]):
                if children[c] >= 0:
                    pcount[children[c]] += 1
        pstart = array('i', [0]) * (n + 1)
        for i in range(n):
            pstart[i + 1] = pstart[i] + pcount[i]
        parents = array('i', [0]) * len(children)
        cursor = array('i', pstart[:-1])
        for i in range(n):
            for c in range(starts[i], starts[i + 1]):
                j = children[c]
                if j >= 0:
                    parents[cursor[j]] = i
                    cursor[j] += 1
        buckets = {}
        winq = deque()

        def push_loss(i):
            buckets.setdefault(int(dtm[i]), deque()).append(i)

        for i in range(n):
            if wdl[i] == 2:
                push_loss(i)
            else:
                best = None
                for c in range(starts[i], starts[i + 1]):
                    cc = children[c]
                    if cc < 0 and extern[-1 - cc][0] == 2:
                        d = extern[-1 - cc][1] + 1
                        if best is None or d < best:
                            best = d
                if best is not None:
                    wdl[i] = 1
                    dtm[i] = best
                    winq.append(i)
        for i in range(n):
            if not wdl[i] and outdeg[i] == 0 and starts[i + 1] > starts[i] and all(
                    children[c] < 0 and extern[-1 - children[c]][0] == 1
                    for c in range(starts[i], starts[i + 1])):
                wdl[i] = 2
                dtm[i] = max(extern[-1 - children[c]][1]
                             for c in range(starts[i], starts[i + 1])) + 1
                push_loss(i)

        def prop_win(j):
            for pi in range(pstart[j], pstart[j + 1]):
                i = parents[pi]
                if wdl[i]:
                    continue
                outdeg[i] -= 1
                if outdeg[i] == 0:
                    wdl[i] = 2
                    dtm[i] = max(dtm[children[c]] if children[c] >= 0
                                 else extern[-1 - children[c]][1]
                                 for c in range(starts[i], starts[i + 1])) + 1
                    push_loss(i)

        while True:
            while winq:
                prop_win(winq.popleft())
            nxt = None
            for d in sorted(buckets):
                if buckets[d]:
                    nxt = d
                    break
            if nxt is None:
                break
            j = buckets[nxt].popleft()
            for pi in range(pstart[j], pstart[j + 1]):
                i = parents[pi]
                if wdl[i]:
                    continue
                wdl[i] = 1
                dtm[i] = dtm[j] + 1
                winq.append(i)
        cls = {}
        for i, s in enumerate(states):
            cls[s] = (wdl[i], int(dtm[i]))
        prev.append(cls)
        tab.update(cls)
    return tab

def ensure_tb():
    if not _TB:
        _TB.update(_build_tb())

def _ckey(m):
    return (m[4] + 100) if m[3] == _m_tt else m[4]


def _mkey(m):
    c = m[3]
    if c == _m_tt:
        return 10000000
    if m[4]:
        return 500000
    if c == _m_ka:
        return 200000
    if c == _m_kb:
        return 190000
    return _hist[_m_hb | c]


def _ab(b, w, k, stm, depth, alpha, beta, nc, ply, tply):
    global _nodes, _m_tt, _m_ka, _m_kb, _m_hb
    _nodes += 1
    if _nodes >= _limit:
        raise _Stop
    if nc >= 40:
        return 0

    emp = ~(b | w) & ALL
    if _TB and (b | w).bit_count() <= 3:
        tbs = _tb_probe(b, w, k, stm, nc, ply)
        if tbs is not None:
            return tbs
    jm = jump_mask(b, w, k, stm, emp)
    if depth <= 0 and not jm:
        if not has_quiet(b, w, k, stm, emp):
            return -MATE + ply
        if tply >= 400:
            return 0
        return evaluate(b, w, k, stm, nc, emp)

    orig_a = alpha
    tt_mv = 0
    tt_caps = 0
    tt = _tt
    key = (b, w, k, stm)
    ent = tt.get(key)
    if ent is not None:
        td, tf, ts, tt_mv, tt_caps, snc = ent
        if td >= depth:
            usable = (nc + depth < 40 and snc + depth < 40 and nc < 24 and snc < 24)
            if not usable:
                if ts > 0 and tf != 2 and nc <= snc:
                    usable = True
                elif ts <= 0 and tf != 1 and nc >= snc:
                    usable = True
            if usable:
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

    tt_sc = None
    if tt_mv and depth >= 1:
        frm = tt_mv >> 5
        to = tt_mv & 31
        fb = 1 << frm
        tb = 1 << to
        if stm == 0:
            nb2 = (b ^ fb) | tb
            nw2 = w & ~tt_caps
        else:
            nw2 = (w ^ fb) | tb
            nb2 = b & ~tt_caps
        nk2 = k & ~tt_caps
        if k & fb:
            nk2 = (nk2 ^ fb) | tb
        elif (tb & 0xF0000000) if stm == 0 else (tb & 0x0000000F):
            nk2 |= tb
        sc2 = -_ab(nb2, nw2, nk2, stm ^ 1, depth - 1, -beta, -alpha,
                   0 if jm else nc + 1, ply + 1, tply + 1)
        if sc2 >= beta:
            ts2 = sc2
            if ts2 > 25000:
                ts2 += ply
            elif ts2 < -25000:
                ts2 -= ply
            tt[key] = (depth, 1, ts2, tt_mv, tt_caps, nc)
            return sc2
        tt_sc = sc2

    if jm:
        moves = gen_caps(b, w, k, stm, jm)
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
        _m_tt = tt_mv
        if is_cap:
            moves.sort(key=_ckey, reverse=True)
        else:
            _m_ka = k1[ply]
            _m_kb = k2[ply]
            _m_hb = stm << 10
            moves.sort(key=_mkey, reverse=True)

    fut = False
    if not is_cap and not ext and nd == 1 and alpha > -25000 and beta < 25000 and nc < 24 and (b | w).bit_count() > 8:
        se = evaluate(b, w, k, stm, nc, emp)
        if se + 115 <= alpha:
            fut = True

    nstm = stm ^ 1
    nnc = 0 if is_cap else (nc + 1)
    best_sc = -INF
    best_c = moves[0][3]
    best_cp = 0
    best_pr = moves[0][4]
    if tt_sc is not None and n_mv > 1:
        best_sc = tt_sc
        best_c = tt_mv
        best_cp = tt_caps
        if tt_sc > alpha:
            alpha = tt_sc

    for i, (nb, nw, nk, code, pr) in enumerate(moves):
        if tt_sc is not None and n_mv > 1 and code == tt_mv:
            continue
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
            best_cp = (w & ~nw) if stm == 0 else (b & ~nb)
            best_pr = pr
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

    ts = best_sc
    if ts > 25000:
        ts += ply
    elif ts < -25000:
        ts -= ply
    tf = 2 if best_sc <= orig_a else (1 if best_sc >= beta else 0)
    tt[key] = (depth, tf, ts, best_c, best_cp, nc)
    return best_sc


class Engine:
    def __init__(self):
        ensure_tb()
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
        eng.tt.clear()
        eng.hist[:] = [0] * 2048
        eng.last_ply = 999
        gid = st["game"]
        opp = st.get("opponent_rating", 1200)
        while st.get("status") == "your_move":
            mv = eng.choose_move(st["position"], st["legal_moves"], opp, st.get("plies", 0))
            st = post("/move", {"game": gid, "move": mv})


if __name__ == "__main__":
    main()
