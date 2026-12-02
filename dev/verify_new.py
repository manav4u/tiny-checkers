import importlib.util, random, sys, types
def load(path, name, aliases=None):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    if aliases:
        for canon, mine in aliases.items():
            setattr(m, canon, getattr(m, mine))
    return m
REF = load(sys.argv[1], 'ref')
NEW = load(sys.argv[2], 'new', {'jump_mask': 'jm', 'gen_caps': 'cg', 'gen_quiets': 'qg',
                                'evaluate': 'sc', 'Engine': 'Eng'})
def pos_str(b, w, k, stm, nc):
    s = ''.join(('B' if (k >> i) & 1 else 'b') if (b >> i) & 1 else
                ('W' if (k >> i) & 1 else 'w') if (w >> i) & 1 else '.' for i in range(32))
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"
rng = random.Random(123)
positions, seen = [], set()
while len(positions) < 1038:
    b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
    for ply in range(150):
        ps = pos_str(b, w, k, stm, nc)
        jm_ = REF.jump_mask(b, w, k, stm)
        mv = REF.gen_caps(b, w, k, stm, jm_, True) if jm_ else REF.gen_quiets(b, w, k, stm, True)
        if not mv or nc >= 40: break
        if ps not in seen:
            seen.add(ps)
            positions.append((b, w, k, stm, nc, ply, ps, sorted(m[5] for m in mv)))
        pick = mv[rng.randrange(len(mv))]
        nc = 0 if jm_ else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
mv_errs = ev_errs = 0
for (b, w, k, stm, nc, ply, ps, legal) in positions:
    for M, tag in ((REF, 'ref'), (NEW, 'new')):
        jm_ = M.jump_mask(b, w, k, stm)
        mv = M.gen_caps(b, w, k, stm, jm_, True) if jm_ else M.gen_quiets(b, w, k, stm, True)
        got = sorted(m[5] for m in mv)
        if tag == 'ref': want = got
        elif got != want: mv_errs += 1
    if REF.evaluate(b, w, k, stm, nc) != NEW.evaluate(b, w, k, stm, nc): ev_errs += 1
print(f'positions={len(positions)} mv_errs={mv_errs} ev_errs={ev_errs}')
se = 0
eng_r, eng_n = REF.Engine(), NEW.Engine()
for idx, (b, w, k, stm, nc, ply, ps, legal) in enumerate(positions[:242]):
    opp = [594, 911, 1235, 1385, 1586, 2022][idx % 6]
    mr = eng_r.choose_move(ps, legal, opp, ply)
    mn = eng_n.choose_move(ps, legal, opp, ply)
    if mr != mn or eng_r.nodes != eng_n.nodes:
        se += 1
        if se <= 3: print('search diff at', idx, mr, mn, eng_r.nodes, eng_n.nodes)
print(f'searches=242 search_errs={se}')
