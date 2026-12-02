# Texel dataset generator: games across all 156 ACF ballots.
# Our engine (engine_s3b) vs the house port (dev/house.py), colours swapped per
# game. Harvests quiet positions (no capture for the side to move) every 4 plies
# from ply 8, labelled with the game outcome from White's perspective.
# Appends to the output JSONL incrementally; resumable via a progress file.
import argparse, importlib.util, json, os, re, sys

BASE = '/home/hatch/workspace/makefun-checkers'
spec = importlib.util.spec_from_file_location('eng', f'{BASE}/dev/engine_s3b.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
spec2 = importlib.util.spec_from_file_location('house', f'{BASE}/dev/house.py')
H = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(H)

def load_ballots():
    src = open(f'{BASE}/kitdl2/tiny-checkers-01-run-20261201-kit/program/env/server.mjs').read()
    deck = re.search(r'var ACF_DECK = \[(.*?)\];', src, re.S).group(1)
    names = re.findall(r'"([^"]+)"', deck)
    def sq(n):
        return ((n - 1) >> 2) * 4 + (3 - ((n - 1) & 3))
    ballots = []
    for name in names:
        moves = []
        for mv in name.split(' '):
            a, b = mv.split('-')
            moves.append((sq(int(a)), sq(int(b))))
        ballots.append((name, moves))
    return ballots

def pos_str(b, w, k, stm, nc):
    s = ''.join(('B' if (k >> i) & 1 else 'b') if (b >> i) & 1 else
                ('W' if (k >> i) & 1 else 'w') if (w >> i) & 1 else '.' for i in range(32))
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"

def apply_ballot(moves):
    b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
    for (f, t) in moves:
        jm = E.jump_mask(b, w, k, stm)
        mv = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
        pick = next(m for m in mv if ((m[3] >> 5) & 31) == f and (m[3] & 31) == t)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
    return b, w, k, stm, nc

def play_game(ballot_moves, our_colour, house_nodes, harvest):
    b, w, k, stm, nc = apply_ballot(ballot_moves)
    plies = 3
    eng = E.Engine()
    house = H.House(house_nodes)
    opp_rating = 1385 if house_nodes <= 125000 else 1586
    seen = set()
    while plies < 400 and nc < 40:
        jm = E.jump_mask(b, w, k, stm)
        mv = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
        if not mv:
            return (0.0 if stm == 1 else 1.0)  # side to move (stm) loses; outcome for White
        if not jm and plies >= 8 and plies % 4 == 0:
            key = (b, w, k, stm)
            if key not in seen:
                seen.add(key)
                harvest.append(key)
        if stm == our_colour:
            choice = eng.choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mv), opp_rating, plies)
            pick = next(m for m in mv if m[5] == choice)
        else:
            pick = house.choose(b, w, k, stm, nc, plies)
        nc = 0 if jm else nc + 1
        b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
        plies += 1
    return 0.5

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--house-nodes', type=int, default=25000)
    ap.add_argument('--games-per-ballot', type=int, default=2)
    ap.add_argument('--out', default=f'{BASE}/dev/texel/positions.jsonl')
    ap.add_argument('--ballot-start', type=int, default=0)
    ap.add_argument('--ballot-end', type=int, default=156)
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    ballots = load_ballots()
    done_path = args.out + '.progress'
    done = set()
    if os.path.exists(done_path):
        done = set(json.load(open(done_path)))
    out = open(args.out, 'a')
    total = 0
    for bi in range(args.ballot_start, min(args.ballot_end, len(ballots))):
        name, moves = ballots[bi]
        for g in range(args.games_per_ballot):
            tag = f'{bi}:{g}:{args.house_nodes}'
            if tag in done:
                continue
            our_colour = g % 2  # game 0: we are Black (0); game 1: we are White (1)
            harvest = []
            outcome = play_game(moves, our_colour, args.house_nodes, harvest)
            for (b, w, k, stm) in harvest:
                out.write(json.dumps({'b': b, 'w': w, 'k': k, 'stm': stm,
                                      'y': outcome, 'ballot': name, 'hn': args.house_nodes}) + '\n')
            out.flush()
            total += len(harvest)
            done.add(tag)
            json.dump(sorted(done), open(done_path, 'w'))
            print(f'ballot {bi} game {g}: outcome {outcome}, +{len(harvest)} positions (total new {total})', flush=True)
    print('DONE', total)

if __name__ == '__main__':
    main()
