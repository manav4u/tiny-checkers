# Fixed-node A/B: both engines search exactly N nodes per move (root driver
# over each module's own _ab), isolating search quality per node from speed.
# Usage: ab_fixed.py <engineA.py> <engineB.py> [nodes] [n_ballots] [tag]
import importlib.util, sys, time
BASE = '/home/hatch/workspace/makefun-checkers'
def load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
A = load(sys.argv[1], 'fa')
B = load(sys.argv[2], 'fb')
NODES = int(sys.argv[3]) if len(sys.argv) > 3 else 8000
NB = int(sys.argv[4]) if len(sys.argv) > 4 else 10
TAG = sys.argv[5] if len(sys.argv) > 5 else 'fixed'
sys.path.insert(0, f'{BASE}/dev')
from gen_data import load_ballots, apply_ballot

def root_move(M, b, w, k, stm, nc, plies):
    if hasattr(M, 'ensure_tb'):
        M.ensure_tb()
    M._hist = [0] * 2048; M._k1 = [0] * 128; M._k2 = [0] * 128
    M._nodes = 0; M._limit = NODES
    jm = M.jump_mask(b, w, k, stm)
    mv = M.gen_caps(b, w, k, stm, jm) if jm else M.gen_quiets(b, w, k, stm)
    if not mv:
        return None
    if len(mv) == 1:
        return mv[0]
    # iterative deepening until node budget is spent
    best = mv[0]
    depth = 2
    while True:
        try:
            alpha = -M.INF; cur = best
            scored = []
            for m in mv:
                s = -M._ab(m[0], m[1], m[2], stm ^ 1, depth - 1, -M.INF, -alpha,
                           0 if jm else nc + 1, 1, plies + 1)
                scored.append((s, m))
                if s > alpha: alpha = s
            scored.sort(key=lambda t: -t[0])
            best = scored[0][1]
            mv = [m for _, m in scored]
        except M._Stop:
            break
        depth += 1
        if M._nodes >= NODES or depth > 40:
            break
    return best

def play(ballot_moves, MA, MB):
    b, w, k, stm, nc = apply_ballot(ballot_moves)
    plies = 3
    for M in (MA, MB):
        if hasattr(M, 'ensure_tb'):
            M.ensure_tb()
        M._tt = {}
    while plies < 400 and nc < 40:
        M = MA if stm == 0 else MB
        pick = root_move(M, b, w, k, stm, nc, plies)
        if pick is None:
            return 0 if stm == 1 else 1
        jm = M.jump_mask(b, w, k, stm)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies += 1
    return -1

ballots = load_ballots()
score = 0.0; W = D = L = 0; games = 0
t0 = time.time()
for i in range(NB):
    name, moves = ballots[i * 7 % 156]
    for swap in (0, 1):
        win = play(moves, A, B) if swap == 0 else play(moves, B, A)
        a_colour = 0 if swap == 0 else 1
        games += 1
        if win == -1:
            score += 0.5; D += 1; res = 'draw'
        elif win == a_colour:
            score += 1.0; W += 1; res = 'A win'
        else:
            L += 1; res = 'A loss'
        print(f'{TAG} {name} swap{swap}: {res} | A {W}W {D}D {L}L ({score/games:.3f}) [{time.time()-t0:.0f}s]', flush=True)
print(f'FINAL {TAG}: A scored {score}/{games} = {score/games:.3f} (W{W} D{D} L{L})')
