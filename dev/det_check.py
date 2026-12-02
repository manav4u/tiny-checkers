import importlib.util, random, sys, types
def load_packed(path, name):
    src = open(path, 'rb').read()
    mod = types.ModuleType(name)
    mod.__dict__['__name__'] = name
    exec(compile(src, path, 'exec'), mod.__dict__)
    for canon, short in {'jump_mask': 'jmk', 'gen_caps': 'gc', 'gen_quiets': 'gq',
                         'has_quiet': 'hq', 'evaluate': 'ev', 'Engine': 'EG',
                         'BASE_NODES': 'BN'}.items():
        if not hasattr(mod, canon) and hasattr(mod, short):
            setattr(mod, canon, getattr(mod, short))
    return mod
P = load_packed(sys.argv[1], 'packed')
# harvest positions with the packed engine's own movegen
rng = random.Random(42)
eng = P.Engine()
out = []
games = 0
while games < 14:
    b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
    opp = [594, 911, 1235, 1285, 1385, 1586, 2022][games % 7]
    plies = 0
    while plies < 400 and nc < 40:
        jm = P.jump_mask(b, w, k, stm)
        mv = P.gen_caps(b, w, k, stm, jm, True) if jm else P.gen_quiets(b, w, k, stm, True)
        if not mv: break
        board = ''.join(('B' if (k >> i) & 1 else 'b') if (b >> i) & 1 else
                        ('W' if (k >> i) & 1 else 'w') if (w >> i) & 1 else '.'
                        for i in range(32))
        ps = f"{board} {'b' if stm == 0 else 'w'} {nc}"
        choice = eng.choose_move(ps, sorted(m[5] for m in mv), opp, plies)
        out.append(f"{games}:{plies}:{choice}:{eng.nodes}")
        pick = next(m for m in mv if m[5] == choice)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies += 1
    games += 1
sys.stdout.write('\n'.join(out) + '\n')
