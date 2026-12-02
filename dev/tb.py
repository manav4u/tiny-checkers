# Retrograde WDL+DTM tablebase for <=N-piece endgames, built with the engine's
# own move generators. Classes are solved jointly per total piece count
# (promotions stay in-class); captures drop into the already-solved smaller
# class. Draws = states unresolved after propagation.
# Usage: build(npieces) -> (table, stats); table maps (b, w, k, stm) ->
# (wdl, dtm) with wdl from the side-to-move perspective: 1 win, 2 loss, 0 draw.
import importlib.util, itertools, sys, time
from array import array
D = '/home/hatch/workspace/makefun-checkers/dev/'
spec = importlib.util.spec_from_file_location('v4', D + 'engine_v4.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)

_REV16 = [int(format(i, '016b')[::-1], 2) for i in range(65536)]

def mirror_mask(m):
    return (_REV16[m & 0xFFFF] << 16) | _REV16[m >> 16]

def mirror_state(b, w, k, stm):
    return (mirror_mask(w), mirror_mask(b), mirror_mask(k), stm ^ 1)

def canon(b, w, k, stm):
    m = mirror_state(b, w, k, stm)
    s = (b, w, k, stm)
    return s if s <= m else m

def enumerate_states(npieces):
    """All (b, w, k) with npieces total, both colours >= 1 piece, no man on
    its own promotion rank. Yields (b, w, k, sig) where sig is a canonical
    material key: (nbk, nbm, nwk, nwm)."""
    squares = range(32)
    for combo in itertools.combinations(squares, npieces):
        # assign each square a role: 0 black king, 1 black man, 2 white king, 3 white man
        for roles in itertools.product(range(4), repeat=npieces):
            nb = sum(1 for r in roles if r < 2)
            if nb == 0 or nb == npieces:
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
            if ok:
                yield b, w, k

def build(npieces, prev_tables):
    """Solve all positions with exactly npieces pieces. prev_tables: list of
    dicts for smaller classes. Returns (table, stats)."""
    t0 = time.time()
    index = {}
    states = []
    for b, w, k in enumerate_states(npieces):
        for stm in (0, 1):
            s = (b, w, k, stm)
            if canon(*s) == s:
                index[s] = len(states)
                states.append(s)
    n = len(states)
    wdl = bytearray(n)          # 0 unknown, 1 win, 2 loss
    dtm = array('h', [0]) * n
    outdeg = array('i', [0]) * n
    children = array('i')       # >=0: in-class index; <0: extern[-1-code]
    extern = []                 # (wdl, dtm) of smaller-class children
    starts = array('i', [0]) * (n + 1)
    # pass 1: generate children
    for i, (b, w, k, stm) in enumerate(states):
        jm = E.jump_mask(b, w, k, stm)
        moves = E.gen_caps(b, w, k, stm, jm) if jm else E.gen_quiets(b, w, k, stm)
        starts[i] = len(children)
        if not moves:
            wdl[i] = 2  # loss, dtm 0
            outdeg[i] = 0
            continue
        deg = 0
        for (nb, nw, nk, code, pr) in moves:
            ntot = (nb | nw).bit_count()
            if ntot == npieces and nb and nw:
                j = index.get(canon(nb, nw, nk, stm ^ 1))
                children.append(j)
                deg += 1
            else:
                # capture into a smaller solved class: encode child verdict
                if (nw if stm == 0 else nb) == 0:
                    res = (2, 0)  # opponent wiped out: child stm has no moves
                else:
                    res = None
                if res is None:
                    ck = canon(nb, nw, nk, stm ^ 1)
                    for t in prev_tables:
                        r = t.get(ck)
                        if r is not None:
                            res = r
                            break
                if res is None:
                    extern.append((0, 0))  # unknown smaller (should not happen)
                    children.append(-1 - (len(extern) - 1))
                    deg += 1
                else:
                    extern.append(res)
                    children.append(-1 - (len(extern) - 1))
                    if res[0] != 1:
                        deg += 1  # only opponent wins are 'resolved bad'
        outdeg[i] = deg
    starts[n] = len(children)
    # parents (reverse edges) as flat arrays
    parents = array('i', [0]) * len(children)
    pcount = array('i', [0]) * n
    for i in range(n):
        for c in range(starts[i], starts[i + 1]):
            j = children[c]
            if j >= 0:
                pcount[j] += 1
    pstart = array('i', [0]) * (n + 1)
    for i in range(n):
        pstart[i + 1] = pstart[i] + pcount[i]
    cursor = array('i', pstart[:-1])
    for i in range(n):
        for c in range(starts[i], starts[i + 1]):
            j = children[c]
            if j >= 0:
                parents[pstart[j] + (cursor[j] - pstart[j])] = i
                cursor[j] += 1
    # pass 2: retrograde propagation. Losses are processed in increasing
    # dtm order (buckets) so first-reach wins get minimal dtm.
    from collections import deque
    buckets = {}
    winq = deque()
    def push_loss(i):
        buckets.setdefault(int(dtm[i]), deque()).append(i)
    for i in range(n):
        if wdl[i] == 2:
            push_loss(i)
        else:
            # immediate win: any extern child already losing for the opponent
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
        if not wdl[i] and outdeg[i] == 0 and starts[i + 1] > starts[i]:
            if all(children[c] < 0 and extern[-1 - children[c]][0] == 1
                   for c in range(starts[i], starts[i + 1])):
                wdl[i] = 2
                dtm[i] = max(extern[-1 - children[c]][1]
                             for c in range(starts[i], starts[i + 1])) + 1
                push_loss(i)

    def propagate_win(j):
        for pi in range(pstart[j], pstart[j + 1]):
            i = parents[pi]
            if wdl[i]:
                continue
            outdeg[i] -= 1
            if outdeg[i] == 0:
                wdl[i] = 2
                best = 0
                for c in range(starts[i], starts[i + 1]):
                    cc = children[c]
                    best = max(best, dtm[cc] if cc >= 0 else extern[-1 - cc][1])
                dtm[i] = best + 1
                push_loss(i)

    cur = 0
    while True:
        while winq:
            propagate_win(winq.popleft())
        nxt = None
        for d in sorted(buckets):
            if buckets[d]:
                nxt = d
                break
        if nxt is None:
            break
        j = buckets[nxt].popleft()
        # j is a loss: parents that can move to j are wins with dtm+1
        for pi in range(pstart[j], pstart[j + 1]):
            i = parents[pi]
            if wdl[i]:
                continue
            wdl[i] = 1
            dtm[i] = dtm[j] + 1
            winq.append(i)
    table = {}
    nw = nl = nd = 0
    for i, s in enumerate(states):
        table[s] = (wdl[i], int(dtm[i]))
        if wdl[i] == 1: nw += 1
        elif wdl[i] == 2: nl += 1
        else: nd += 1
    stats = dict(states=n, wins=nw, losses=nl, draws=nd,
                 seconds=time.time() - t0)
    return table, stats

def build_all(max_pieces=3):
    tables = []
    all_stats = {}
    for n in range(2, max_pieces + 1):
        t, s = build(n, tables)
        tables.append(t)
        all_stats[n] = s
        print(f'class {n}: {s}', flush=True)
    merged = {}
    for t in tables:
        merged.update(t)
    return merged, all_stats

if __name__ == '__main__':
    mp = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    t0 = time.time()
    tab, stats = build_all(mp)
    import resource
    print(f'TOTAL: {len(tab)} states in {time.time() - t0:.1f}s, '
          f'peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB')


def probe(table, b, w, k, stm):
    return table.get(canon(b, w, k, stm))
