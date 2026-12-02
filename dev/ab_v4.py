# A/B match: engine_v4 vs engine_s3b, real games via choose_move from ballots,
# colours swapped per game pair. Usage: ab_v3.py [n_ballots] [out_tag]
import importlib.util, json, sys, time
BASE = '/home/hatch/workspace/makefun-checkers'
def load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
A = load(f'{BASE}/dev/engine_v4.py', 'va4')
B = load(f'{BASE}/dev/engine_s3b.py', 'vb')
sys.path.insert(0, f'{BASE}/dev')
from gen_data import load_ballots, apply_ballot, pos_str

def play(ballot_moves, eng_black, eng_white):
    b, w, k, stm, nc = apply_ballot(ballot_moves)
    plies = 3
    engs = [eng_black, eng_white]
    mods = {id(eng_black): A if eng_black is EA else B, id(eng_white): A if eng_white is EA else B}
    while plies < 400 and nc < 40:
        M = A if engs[stm] is EA else B
        jm = M.jump_mask(b, w, k, stm)
        mv = M.gen_caps(b, w, k, stm, jm, True) if jm else M.gen_quiets(b, w, k, stm, True)
        if not mv:
            return 0 if stm == 1 else 1  # winner colour: side to move loses
        choice = engs[stm].choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mv), 1385, plies)
        pick = next(m for m in mv if m[5] == choice)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies += 1
    return -1  # draw

EA = A.Engine(); EB = B.Engine()
ballots = load_ballots()
n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
score = 0.0; games = 0; W = D = L = 0
t0 = time.time()
for i in range(n):
    name, moves = ballots[i * 7 % 156]
    for swap in (0, 1):
        EA = A.Engine(); EB = B.Engine()
        if swap == 0:
            win = play(moves, EA, EB)   # v4 Black, s3b White
            v3_colour = 0
        else:
            win = play(moves, EB, EA)   # s3b Black, v4 White
            v3_colour = 1
        games += 1
        if win == -1:
            score += 0.5; D += 1; res = 'draw'
        elif win == v3_colour:
            score += 1.0; W += 1; res = 'v4 win'
        else:
            L += 1; res = 'v4 loss'
        print(f'{name} swap{swap}: {res} | v4 {W}W {D}D {L}L ({score/games:.3f}) [{time.time()-t0:.0f}s]', flush=True)
print(f'FINAL: v4 scored {score}/{games} = {score/games:.3f} (W{W} D{D} L{L})')
