# Compact <=3-piece tablebase builder (ship form). Returns {(b,w,k,stm):
# (wdl, dtm)} over colour-symmetry-canonical states; wdl is from the side
# to move: 1 win, 2 loss, 0 draw. Needs the engine's movegen + _canon.
from collections import deque as _dq
from array import array as _arr
import itertools as _it

def build(jump_mask, gen_caps, gen_quiets, canon):
    tab = {}
    prev = []
    for ntot in (2, 3):
        index = {}
        states = []
        for combo in _it.combinations(range(32), ntot):
            for roles in _it.product(range(4), repeat=ntot):
                nb = sum(1 for r in roles if r < 2)
                if nb == 0 or nb == ntot:
                    continue
                b = w = k = 0
                ok = True
                for s, r in zip(combo, roles):
                    bit = 1 << s
                    if r == 0:
                        b |= bit; k |= bit
                    elif r == 1:
                        if s >= 28: ok = False; break
                        b |= bit
                    elif r == 2:
                        w |= bit; k |= bit
                    else:
                        if s < 4: ok = False; break
                        w |= bit
                if not ok:
                    continue
                for stm in (0, 1):
                    st = (b, w, k, stm)
                    if canon(*st) == st:
                        index[st] = len(states)
                        states.append(st)
        n = len(states)
        wdl = bytearray(n)
        dtm = _arr('h', [0]) * n
        outdeg = _arr('i', [0]) * n
        children = _arr('i')
        extern = []
        starts = _arr('i', [0]) * (n + 1)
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
                    children.append(index[canon(cb, cw, ck, stm ^ 1)])
                    deg += 1
                    continue
                else:
                    res = (0, 0)
                    ck2 = canon(cb, cw, ck, stm ^ 1)
                    for t in prev:
                        if ck2 in t:
                            res = t[ck2]
                            break
                extern.append(res)
                children.append(-1 - (len(extern) - 1))
                if res[0] != 1:
                    deg += 1
            outdeg[i] = deg
        starts[n] = len(children)
        pcount = _arr('i', [0]) * n
        for i in range(n):
            for c in range(starts[i], starts[i + 1]):
                if children[c] >= 0:
                    pcount[children[c]] += 1
        pstart = _arr('i', [0]) * (n + 1)
        for i in range(n):
            pstart[i + 1] = pstart[i] + pcount[i]
        parents = _arr('i', [0]) * len(children)
        cursor = _arr('i', pstart[:-1])
        for i in range(n):
            for c in range(starts[i], starts[i + 1]):
                j = children[c]
                if j >= 0:
                    parents[cursor[j]] = i
                    cursor[j] += 1
        buckets = {}
        winq = _dq()
        def push_loss(i):
            buckets.setdefault(int(dtm[i]), _dq()).append(i)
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
                    wdl[i] = 1; dtm[i] = best; winq.append(i)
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
                wdl[i] = 1; dtm[i] = dtm[j] + 1; winq.append(i)
        cls = {}
        for i, s in enumerate(states):
            cls[s] = (wdl[i], int(dtm[i]))
        prev.append(cls)
        tab.update(cls)
    return tab
