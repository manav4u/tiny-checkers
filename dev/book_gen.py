# Offline opening book: for every ACF ballot, search White's ply-4 move (the
# first free move, White to move after the 3 ballot plies) at >= 1M nodes with
# the calibrated engine's search core. Output: dev/texel/book.json with the best
# move per ballot as an index into the sorted legal-move list (4-bit packable).
import importlib.util, json, sys, time
BASE = '/home/hatch/workspace/makefun-checkers'
spec = importlib.util.spec_from_file_location('eng', f'{BASE}/dev/engine_s3b.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
sys.path.insert(0, f'{BASE}/dev')
from gen_data import load_ballots, apply_ballot

def search_root(b, w, k, stm, nc, plies, budget=1_000_000):
    jm = E.jump_mask(b, w, k, stm)
    moves = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
    legal = sorted(m[5] for m in moves)
    by_str = {m[5]: m for m in moves}
    E._tt = {}
    E._hist = [0] * 2048
    E._k1 = [0] * 128
    E._k2 = [0] * 128
    E._nodes = 0
    E._limit = budget
    q = 0 if jm else nc + 1
    order = list(legal)
    best, best_score = order[0], 0
    for depth in range(1, 30):
        if depth > 1 and E._nodes >= budget:
            break
        alpha = -E.INF
        cur_best, cur_score = None, -E.INF - 1
        try:
            for i, ms in enumerate(order):
                mv = by_str[ms]
                if i == 0:
                    s = -E._ab(mv[0], mv[1], mv[2], stm ^ 1, depth - 1, -E.INF, -alpha, q, 1, plies + 1)
                else:
                    s = -E._ab(mv[0], mv[1], mv[2], stm ^ 1, depth - 1, -alpha - 1, -alpha, q, 1, plies + 1)
                    if alpha < s:
                        s = -E._ab(mv[0], mv[1], mv[2], stm ^ 1, depth - 1, -E.INF, -alpha, q, 1, plies + 1)
                if s > cur_score:
                    cur_score = s; cur_best = ms
                if s > alpha:
                    alpha = s
        except E._Stop:
            break
        if cur_best is not None:
            best, best_score = cur_best, cur_score
            order.remove(best); order.insert(0, best)
        if abs(best_score) > 25000:
            break
    return best, best_score, legal, E._nodes

def main():
    ballots = load_ballots()
    out = {}
    if len(sys.argv) > 1 and sys.argv[1] == '--resume':
        try:
            out = json.load(open(f'{BASE}/dev/texel/book.json'))
        except Exception:
            out = {}
    t0 = time.time()
    for i, (name, moves) in enumerate(ballots):
        if name in out:
            continue
        b, w, k, stm, nc = apply_ballot(moves)
        assert stm == 1, name
        best, score, legal, nodes = search_root(b, w, k, stm, nc, 3)
        out[name] = {'b': b, 'w': w, 'k': k, 'move': best, 'idx': legal.index(best),
                     'legal': legal, 'score': score, 'nodes': nodes}
        print(f'{len(out)}/156 {name}: {best} (idx {legal.index(best)}/{len(legal)}) score {score} nodes {nodes} '
              f'[{time.time() - t0:.0f}s]', flush=True)
        json.dump(out, open(f'{BASE}/dev/texel/book.json', 'w'))
    print('DONE', len(out))

if __name__ == '__main__':
    main()
