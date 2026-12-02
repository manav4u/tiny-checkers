"""Retrograde 2-piece and 3-piece WDL+DTM endgame tablebase builder for v8 checkers."""
from array import array
from collections import deque
import itertools

_R8 = tuple(
    sum(((b >> i) & 1) << (7 - i) for i in range(8))
    for b in range(256)
)


def rev32(mask):
    return (
        (_R8[mask & 0xFF] << 24)
        | (_R8[(mask >> 8) & 0xFF] << 16)
        | (_R8[(mask >> 16) & 0xFF] << 8)
        | _R8[mask >> 24]
    )


def canon_state(b, w, k, stm):
    mb, mw, mk = rev32(w), rev32(b), rev32(k)
    mstm = stm ^ 1
    if (b, w, k, stm) <= (mb, mw, mk, mstm):
        return (b, w, k, stm)
    return (mb, mw, mk, mstm)


def build_tb(jump_mask_fn, gen_caps_fn, gen_quiets_fn):
    """Build exact canonical WDL+DTM lookup dict for all 2- and 3-piece positions."""
    table = {}
    layers = []

    for ntot in (2, 3):
        state_idx = {}
        states = []
        for squares in itertools.combinations(range(32), ntot):
            for roles in itertools.product((0, 1, 2, 3), repeat=ntot):
                # 0=BK, 1=BM, 2=WK, 3=WM
                n_black = 0
                for r in roles:
                    if r < 2:
                        n_black += 1
                if n_black == 0 or n_black == ntot:
                    continue
                b = w = k = 0
                valid = True
                for sq, r in zip(squares, roles):
                    bit = 1 << sq
                    if r == 0:
                        b |= bit
                        k |= bit
                    elif r == 1:
                        if sq >= 28:
                            valid = False
                            break
                        b |= bit
                    elif r == 2:
                        w |= bit
                        k |= bit
                    else:
                        if sq < 4:
                            valid = False
                            break
                        w |= bit
                if not valid:
                    continue
                for stm in (0, 1):
                    st = (b, w, k, stm)
                    if canon_state(*st) == st:
                        state_idx[st] = len(states)
                        states.append(st)

        n_states = len(states)
        wdl = bytearray(n_states)
        dtm = array("h", (0 for _ in range(n_states)))
        outdeg = array("i", (0 for _ in range(n_states)))
        edge_tgt = array("i")
        edge_start = array("i", (0 for _ in range(n_states + 1)))
        ext_res = []

        for i, (b, w, k, stm) in enumerate(states):
            edge_start[i] = len(edge_tgt)
            jm = jump_mask_fn(b, w, k, stm)
            moves = gen_caps_fn(b, w, k, stm, jm) if jm else gen_quiets_fn(b, w, k, stm)
            if not moves:
                wdl[i] = 2
                continue
            deg = 0
            for nb, nw, nk, _code, _pr in moves:
                opp_mask = nw if stm == 0 else nb
                if opp_mask == 0:
                    res = (2, 0)
                elif (nb | nw).bit_count() == ntot:
                    edge_tgt.append(state_idx[canon_state(nb, nw, nk, stm ^ 1)])
                    deg += 1
                    continue
                else:
                    res = (0, 0)
                    ck = canon_state(nb, nw, nk, stm ^ 1)
                    for prev_tab in layers:
                        hit = prev_tab.get(ck)
                        if hit is not None:
                            res = hit
                            break
                ext_res.append(res)
                edge_tgt.append(-len(ext_res))
                if res[0] != 1:
                    deg += 1
            outdeg[i] = deg
        edge_start[n_states] = len(edge_tgt)

        par_cnt = array("i", (0 for _ in range(n_states)))
        for c in edge_tgt:
            if c >= 0:
                par_cnt[c] += 1
        par_start = array("i", (0 for _ in range(n_states + 1)))
        for i in range(n_states):
            par_start[i + 1] = par_start[i] + par_cnt[i]
        parents = array("i", (0 for _ in range(par_start[n_states])))
        par_cur = array("i", par_start[:-1])
        for i in range(n_states):
            for e in range(edge_start[i], edge_start[i + 1]):
                c = edge_tgt[e]
                if c >= 0:
                    parents[par_cur[c]] = i
                    par_cur[c] += 1

        loss_buckets = {}
        win_queue = deque()

        def enqueue_loss(idx):
            loss_buckets.setdefault(int(dtm[idx]), deque()).append(idx)

        for i in range(n_states):
            if wdl[i] == 2:
                enqueue_loss(i)
                continue
            best_d = None
            all_ext_win = True
            has_child = False
            max_ext_d = 0
            for e in range(edge_start[i], edge_start[i + 1]):
                has_child = True
                c = edge_tgt[e]
                if c >= 0:
                    all_ext_win = False
                else:
                    ew, ed = ext_res[-1 - c]
                    if ew == 2:
                        cand = ed + 1
                        if best_d is None or cand < best_d:
                            best_d = cand
                    if ew != 1:
                        all_ext_win = False
                    elif ed > max_ext_d:
                        max_ext_d = ed
            if best_d is not None:
                wdl[i] = 1
                dtm[i] = best_d
                win_queue.append(i)
            elif has_child and outdeg[i] == 0 and all_ext_win:
                wdl[i] = 2
                dtm[i] = max_ext_d + 1
                enqueue_loss(i)

        while True:
            while win_queue:
                j = win_queue.popleft()
                for pi in range(par_start[j], par_start[j + 1]):
                    p = parents[pi]
                    if wdl[p]:
                        continue
                    outdeg[p] -= 1
                    if outdeg[p] == 0:
                        max_d = 0
                        for e in range(edge_start[p], edge_start[p + 1]):
                            c = edge_tgt[e]
                            d = dtm[c] if c >= 0 else ext_res[-1 - c][1]
                            if d > max_d:
                                max_d = d
                        wdl[p] = 2
                        dtm[p] = max_d + 1
                        enqueue_loss(p)

            next_dist = None
            for d in sorted(loss_buckets):
                if loss_buckets[d]:
                    next_dist = d
                    break
            if next_dist is None:
                break
            j = loss_buckets[next_dist].popleft()
            next_win_d = dtm[j] + 1
            for pi in range(par_start[j], par_start[j + 1]):
                p = parents[pi]
                if wdl[p] == 0:
                    wdl[p] = 1
                    dtm[p] = next_win_d
                    win_queue.append(p)

        layer = {st: (wdl[i], int(dtm[i])) for i, st in enumerate(states)}
        layers.append(layer)
        table.update(layer)

    return table
