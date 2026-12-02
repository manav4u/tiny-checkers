import importlib.util, random, sys
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m
A = load('engine_min.py', 'emin')    # baseline
B = load('engine_cand.py', 'ecand')  # candidate
A.BASE_NODES = 12000
B.BASE_NODES = 12000
G = A  # shared rules/movegen (identical in both)

def pos_str(b, w, k, stm, nc):
    s = ''.join(('B' if (k >> i) & 1 else 'b') if (b >> i) & 1 else
                ('W' if (k >> i) & 1 else 'w') if (w >> i) & 1 else '.'
                for i in range(32))
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"

def legal(b, w, k, stm):
    jm = G.jump_mask(b, w, k, stm)
    mv = G.gen_caps(b, w, k, stm, jm, True) if jm else G.gen_quiets(b, w, k, stm, True)
    return jm, mv

def play_game(engines, opening):
    """engines: {0: (mod, eng), 1: (mod, eng)} by colour. Returns outcome for colour 0: 1 win, 0.5 draw, 0 loss."""
    b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
    rng = opening
    for _ in range(6):
        jm, mv = legal(b, w, k, stm)
        if not mv: return 0.0 if stm == 0 else 1.0
        pick = rng.choice(mv)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
    plies = 6
    while plies < 400:
        if nc >= 40: return 0.5
        jm, mv = legal(b, w, k, stm)
        if not mv: return 0.0 if stm == 0 else 1.0
        mod, eng = engines[stm]
        choice = eng.choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mv), 1385, plies)
        pick = next(m for m in mv if m[5] == choice)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies += 1
    return 0.5

ea, eb = A.Engine(), B.Engine()
score = 0.0; W = D = L = 0
N = 40
for g in range(N):
    seed = 1000 + g
    # game 1: candidate is black; game 2: baseline is black (same opening seed)
    for cand_black in (True, False):
        rng = random.Random(seed)
        engines = {0: (B, eb) if cand_black else (A, ea), 1: (A, ea) if cand_black else (B, eb)}
        out_black = play_game(engines, rng)
        out_cand = out_black if cand_black else 1.0 - out_black
        score += out_cand
        if out_cand == 1.0: W += 1
        elif out_cand == 0.5: D += 1
        else: L += 1
    print(f'after pair {g+1}: cand W{W} D{D} L{L} score {score/(2*(g+1)):.3f}', flush=True)
print(f'FINAL: candidate vs baseline over {2*N} games: W{W} D{D} L{L}, score rate {score/(2*N):.3f}')
