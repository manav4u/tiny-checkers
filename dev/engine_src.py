import http.client
import json
import os
import sys
import urllib.parse

sys.setrecursionlimit(2000)

ALL = 0xFFFFFFFF
M1 = 0x00707070
M2 = 0x0E0E0E00
ME = 0x0E0E0E0E
MO = 0x70707070
CTR = 0x00066000
ECTR = 0x00666600
EDGE = 0x81818181
DC = 0x11000088
B_BR = 0x0000000A
W_BR = 0x50000000
B_OREO = 0x00000026
W_OREO = 0x64000000
INF = 40000
MATE = 30000

# Tune this single constant after profiling Docker NPS in grade-local
# Target: ~220-250s total across 24 hard games, max single move < 3.5s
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


class _Stop(Exception):
    pass


def jump_mask(b, w, k, stm):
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


def has_quiet(b, w, k, stm):
    emp = ~(b | w) & ALL
    if stm == 0:
        if ((emp >> 4) & b) | ((emp >> 3) & b & ME) | ((emp >> 5) & b & M1):
            return True
        bk = b & k
        return bool(bk and (((emp << 4) & bk) | ((emp << 3) & bk & MO) | ((emp << 5) & bk & M2)))
    if ((emp << 4) & w) | ((emp << 3) & w & MO) | ((emp << 5) & w & M2):
        return True
    wk = w & k
    return bool(wk and (((emp >> 4) & wk) | ((emp >> 3) & wk & ME) | ((emp >> 5) & wk & M1)))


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

        def dfs(s, cop, ck, cnt, path):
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
                        nk2 = nk | lb
                        code = (sq << 5) | lsq
                        if stm == 0:
                            out.append((nmy, nop, nk2, code, cnt + 2, npath) if with_str else (nmy, nop, nk2, code, cnt + 2))
                        else:
                            out.append((nop, nmy, nk2, code, cnt + 2, npath) if with_str else (nop, nmy, nk2, code, cnt + 2))
                    else:
                        dfs(lsq, nop, nk, cnt + 1, npath)
            if not found and cnt:
                eb = 1 << s
                nmy = my_base | eb
                nk2 = (ck | eb) if is_k else ck
                code = (sq << 5) | s
                if stm == 0:
                    out.append((nmy, cop, nk2, code, cnt, path) if with_str else (nmy, cop, nk2, code, cnt))
                else:
                    out.append((cop, nmy, nk2, code, cnt, path) if with_str else (cop, nmy, nk2, code, cnt))

        dfs(sq, op, k_base, 0, SQ[sq] if with_str else "")
    return out


def gen_quiets(b, w, k, stm, with_str=False):
    emp = ~(b | w) & ALL
    out = []
    if stm == 0:
        shifts = (
            (4, (emp >> 4) & b),
            (3, (emp >> 3) & b & ME),
            (5, (emp >> 5) & b & M1),
        )
        bk = b & k
        if bk:
            shifts += (
                (-4, (emp << 4) & bk),
                (-3, (emp << 3) & bk & MO),
                (-5, (emp << 5) & bk & M2),
            )
        for d, m in shifts:
            while m:
                sb = m & -m
                m ^= sb
                sq = sb.bit_length() - 1
                to = sq + d
                tb = 1 << to
                nb = (b ^ sb) | tb
                if k & sb:
                    nk, pr = (k ^ sb) | tb, 0
                elif tb & 0xF0000000:
                    nk, pr = k | tb, 1
                else:
                    nk, pr = k, 0
                code = (sq << 5) | to
                out.append((nb, w, nk, code, pr, SQ[sq] + SQ[to]) if with_str else (nb, w, nk, code, pr))
    else:
        shifts = (
            (-4, (emp << 4) & w),
            (-3, (emp << 3) & w & MO),
            (-5, (emp << 5) & w & M2),
        )
        wk = w & k
        if wk:
            shifts += (
                (4, (emp >> 4) & wk),
                (3, (emp >> 3) & wk & ME),
                (5, (emp >> 5) & wk & M1),
            )
        for d, m in shifts:
            while m:
                sb = m & -m
                m ^= sb
                sq = sb.bit_length() - 1
                to = sq + d
                tb = 1 << to
                nw = (w ^ sb) | tb
                if k & sb:
                    nk, pr = (k ^ sb) | tb, 0
                elif tb & 0x0000000F:
                    nk, pr = k | tb, 1
                else:
                    nk, pr = k, 0
                code = (sq << 5) | to
                out.append((b, nw, nk, code, pr, SQ[sq] + SQ[to]) if with_str else (b, nw, nk, code, pr))
    return out


def evaluate(b, w, k, stm, nc):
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

    # Center & edge control
    sc += ((b & CTR).bit_count() - (w & CTR).bit_count()) * 8
    sc += ((b & ECTR).bit_count() - (w & ECTR).bit_count()) * 4
    sc -= ((bk & EDGE).bit_count() - (wk & EDGE).bit_count()) * 10
    sc -= ((bm & EDGE).bit_count() - (wm & EDGE).bit_count()) * 2

    # Man advancement
    sc += ((bm & 0x0FFF0000).bit_count() - (wm & 0x0000FFF0).bit_count()) * 8
    sc += ((bm & 0x0FF00000).bit_count() - (wm & 0x00000FF0).bit_count()) * 10
    sc += ((bm & 0x0F000000).bit_count() - (wm & 0x000000F0).bit_count()) * 18
    sc += ((bm & 0x0000FF00).bit_count() - (wm & 0x00FF0000).bit_count()) * 4

    # Imminent crowning pressure
    emp = ~(b | w) & ALL
    if bm & 0x0F000000:
        br = (((emp >> 4) | ((emp >> 3) & ME)) & bm & 0x0F000000).bit_count()
        sc += br * (26 if stm == 0 else 16)
    if wm & 0x000000F0:
        wr = (((emp << 4) | ((emp << 3) & MO)) & wm & 0x000000F0).bit_count()
        sc -= wr * (26 if stm == 1 else 16)

    # Back-rank integrity while enemy still has men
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

    # Endgame mop-up: chase enemy pieces & drive out of double corners
    if tot <= 10 and (mat >= 60 or mat <= -60):
        if mat > 0 and bk:
            x, y = bk, w
            dsum = 0
            while x:
                lb = x & -x
                x ^= lb
                drow = DIST[lb.bit_length() - 1]
                ty = y
                while ty:
                    eb = ty & -ty
                    ty ^= eb
                    dsum += drow[eb.bit_length() - 1]
            sc -= (dsum * 4) // (nbk * (nwm + nwk))
            ty = w
            while ty:
                eb = ty & -ty
                ty ^= eb
                sc += CNTR_D[eb.bit_length() - 1] * 2
            sc -= (wk & DC).bit_count() * 14
        elif mat < 0 and wk:
            x, y = wk, b
            dsum = 0
            while x:
                lb = x & -x
                x ^= lb
                drow = DIST[lb.bit_length() - 1]
                ty = y
                while ty:
                    eb = ty & -ty
                    ty ^= eb
                    dsum += drow[eb.bit_length() - 1]
            sc += (dsum * 4) // (nwk * (nbm + nbk))
            ty = b
            while ty:
                eb = ty & -ty
                ty ^= eb
                sc -= CNTR_D[eb.bit_length() - 1] * 2
            sc += (bk & DC).bit_count() * 14

    # Slight tempo bonus
    sc += 5 if stm == 0 else -5

    # Soft 40-ply no-capture draw awareness
    if nc >= 24:
        sc = (sc * (40 - nc)) >> 4

    return sc if stm == 0 else -sc


class Engine:
    def __init__(self):
        self.tt = {}
        self.hist = {}
        self.k1 = [0] * 64
        self.k2 = [0] * 64
        self.nodes = 0
        self.limit = 0

    def qsearch(self, b, w, k, stm, alpha, beta, nc, ply, tply):
        self.nodes += 1
        if self.nodes >= self.limit:
            raise _Stop
        if nc >= 40:
            return 0
        jm = jump_mask(b, w, k, stm)
        if not jm:
            if not has_quiet(b, w, k, stm):
                return -MATE + ply
            if tply >= 400:
                return 0
            return evaluate(b, w, k, stm, nc)
        if tply >= 400:
            return 0
        caps = gen_caps(b, w, k, stm, jm)
        if len(caps) > 1:
            caps.sort(key=lambda m: m[4], reverse=True)
        nstm = stm ^ 1
        best = -INF
        for nb, nw, nk, _, _ in caps:
            sc = -self.qsearch(nb, nw, nk, nstm, -beta, -alpha, 0, ply + 1, tply + 1)
            if sc > best:
                best = sc
                if sc > alpha:
                    alpha = sc
                    if alpha >= beta:
                        break
        return best

    def ab(self, b, w, k, stm, depth, alpha, beta, nc, ply, tply):
        self.nodes += 1
        if self.nodes >= self.limit:
            raise _Stop
        if nc >= 40:
            return 0

        jm = jump_mask(b, w, k, stm)
        if depth <= 0 and not jm:
            if not has_quiet(b, w, k, stm):
                return -MATE + ply
            if tply >= 400:
                return 0
            return evaluate(b, w, k, stm, nc)

        orig_a = alpha
        use_tt = nc < 28
        tt_mv = 0
        key = (((b << 32) | w) << 33) | (k << 1) | stm
        if use_tt:
            ent = self.tt.get(key)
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
            moves = gen_caps(b, w, k, stm, jm)
            is_cap = True
        else:
            moves = gen_quiets(b, w, k, stm)
            is_cap = False
            if not moves:
                return -MATE + ply
        if tply >= 400:
            return 0

        n_mv = len(moves)
        ext = 1 if (n_mv == 1 and ply < 40) else 0
        nd = depth + ext

        # Order moves
        if n_mv > 1:
            if is_cap:
                moves.sort(key=lambda m: (m[3] == tt_mv, m[4]), reverse=True)
            else:
                ka = self.k1[ply] if ply < 64 else 0
                kb = self.k2[ply] if ply < 64 else 0
                hist = self.hist

                def mkey(m):
                    c = m[3]
                    if c == tt_mv:
                        return 10000000
                    if m[4]:
                        return 500000
                    if c == ka:
                        return 200000
                    if c == kb:
                        return 190000
                    return hist.get((stm << 10) | c, 0)

                moves.sort(key=mkey, reverse=True)

        # Safe 1-ply leaf futility pruning (non-endgame quiet nodes only)
        fut = False
        se = 0
        if not is_cap and not ext and nd == 1 and alpha > -25000 and beta < 25000 and nc < 24 and (b | w).bit_count() > 8:
            se = evaluate(b, w, k, stm, nc)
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
                sc = -self.ab(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)
            else:
                r = 0
                if not is_cap and not pr and not ext and nd >= 3 and i >= 3:
                    r = 2 if (nd >= 6 and i >= 8) else 1
                sc = -self.ab(nb, nw, nk, nstm, nd - 1 - r, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
                if sc > alpha and r:
                    sc = -self.ab(nb, nw, nk, nstm, nd - 1, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
                if alpha < sc < beta:
                    sc = -self.ab(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)

            if sc > best_sc:
                best_sc = sc
                best_c = code
                if sc > alpha:
                    alpha = sc
                    if alpha >= beta:
                        if not is_cap:
                            if ply < 64 and self.k1[ply] != code:
                                self.k2[ply] = self.k1[ply]
                                self.k1[ply] = code
                            hk = (stm << 10) | code
                            self.hist[hk] = self.hist.get(hk, 0) + nd * nd
                        break

        if use_tt:
            ts = best_sc
            if ts > 25000:
                ts += ply
            elif ts < -25000:
                ts -= ply
            tf = 2 if best_sc <= orig_a else (1 if best_sc >= beta else 0)
            self.tt[key] = (depth, tf, ts, best_c)
        return best_sc

    def budget(self, opp_rating, plies, pieces, n_legal):
        if opp_rating < 750:
            base = BASE_NODES // 14
        elif opp_rating < 1000:
            base = BASE_NODES // 6
        elif opp_rating < 1200:
            base = BASE_NODES // 3
        elif opp_rating < 1320:
            base = (BASE_NODES * 4) // 5
        else:
            base = BASE_NODES

        if plies < 10:
            base = (base * 3) // 4
        elif plies < 70 and pieces >= 10:
            base = (base * 11) // 10
        elif pieces <= 6:
            base = (base * 4) // 5

        if n_legal <= 2:
            base = (base * 3) // 4
        return max(1000, base)

    def choose_move(self, pos_str, legal_moves, opp_rating, plies):
        if len(legal_moves) == 1:
            return legal_moves[0]
        if len(self.tt) > 160000:
            self.tt.clear()
        if len(self.hist) > 4096:
            self.hist.clear()
        self.k1 = [0] * 64
        self.k2 = [0] * 64

        board_s, side_s, nc_s = pos_str.split()
        b = w = k = 0
        for i, ch in enumerate(board_s):
            if ch == "b":
                b |= 1 << i
            elif ch == "B":
                bit = 1 << i
                b |= bit
                k |= bit
            elif ch == "w":
                w |= 1 << i
            elif ch == "W":
                bit = 1 << i
                w |= bit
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

        self.nodes = 0
        self.limit = self.budget(opp_rating, plies, (b | w).bit_count(), len(rmoves))
        nstm = stm ^ 1
        nnc = 0 if is_cap else (nc + 1)

        best_mv = rmoves[0][5]
        prev_sc = 0

        for depth in range(1, 30):
            win = 40 if depth >= 4 else INF
            alpha = max(-INF, prev_sc - win)
            beta = min(INF, prev_sc + win)
            try:
                while True:
                    cur_best_idx = 0
                    cur_best_sc = -INF
                    a = alpha
                    for i, (nb, nw, nk, code, pr, mstr) in enumerate(rmoves):
                        if i == 0:
                            sc = -self.ab(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
                        else:
                            sc = -self.ab(nb, nw, nk, nstm, depth - 1, -a - 1, -a, nnc, 1, plies + 1)
                            if a < sc < beta:
                                sc = -self.ab(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
                        if sc > cur_best_sc:
                            cur_best_sc = sc
                            cur_best_idx = i
                            if sc > a:
                                a = sc
                                if a >= beta:
                                    break
                    if cur_best_sc <= alpha and alpha > -INF:
                        alpha = -INF
                    elif cur_best_sc >= beta and beta < INF:
                        beta = INF
                    else:
                        break
                best_mv = rmoves[cur_best_idx][5]
                prev_sc = cur_best_sc
                if cur_best_idx:
                    rmoves.insert(0, rmoves.pop(cur_best_idx))
                if abs(prev_sc) > 25000:
                    break
            except _Stop:
                break

        return best_mv


def main():
    u = urllib.parse.urlsplit(os.environ["MAKEFUN_ENV_URL"])
    base = u.path.rstrip("/")
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    port = u.port or (443 if u.scheme == "https" else 80)
    conn = cls(u.hostname, port, timeout=60)
    hdrs = {"Content-Type": "application/json", "Connection": "keep-alive"}

    def post(path, payload):
        nonlocal conn
        body = json.dumps(payload)
        for _ in range(2):
            try:
                conn.request("POST", base + path, body, hdrs)
                resp = conn.getresponse()
                data = resp.read()
                if resp.status < 400:
                    return json.loads(data)
                raise RuntimeError(f"HTTP {resp.status}: {data[:200]}")
            except (OSError, http.client.HTTPException):
                try:
                    conn.close()
                except Exception:
                    pass
                conn = cls(u.hostname, port, timeout=60)
        raise RuntimeError("env unreachable")

    eng = Engine()
    while True:
        st = post("/game", {})
        if st.get("status") == "done":
            break
        eng.tt.clear()
        eng.hist.clear()
        gid = st["game"]
        opp = st.get("opponent_rating", 1200)
        while st.get("status") == "your_move":
            mv = eng.choose_move(st["position"], st["legal_moves"], opp, st.get("plies", 0))
            st = post("/move", {"game": gid, "move": mv})


if __name__ == "__main__":
    main()
