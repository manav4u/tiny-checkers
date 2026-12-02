# Texel tuning: fit eval weights to game outcomes by sigmoid-MSE.
# Features mirror the engine's existing eval terms (so tuned weights drop back
# into ev()) plus the new candidate features (mobility, supported men, runaway
# men, long-diagonal kings, corner trap). All features are White-perspective.
# Usage: python3.13 texel.py [positions.jsonl] [--epochs N] [--holdout 0.2]
import argparse, importlib.util, json, math, random

BASE = '/home/hatch/workspace/makefun-checkers'
spec = importlib.util.spec_from_file_location('eng', f'{BASE}/dev/engine_s3b.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)

CT = 417792; DG = 2172748161; CN = 285212808
G1 = 10; G2 = 1342177280; G3 = 38; G4 = 1677721600

# supporter squares: one rank behind, both diagonals (per colour)
SUP_B = [0] * 32; SUP_W = [0] * 32
CONE_B = [0] * 32; CONE_W = [0] * 32
for i, (r, f) in enumerate(E.RC):
    for dr, sup, cone in ((-1, SUP_B, CONE_B), (1, SUP_W, CONE_W)):
        pass
    for df in (-1, 1):
        j = E.POS.get((r - 1, f + df))
        if j is not None: SUP_B[i] |= 1 << j
        j = E.POS.get((r + 1, f + df))
        if j is not None: SUP_W[i] |= 1 << j
    for r2 in range(r + 1, 8):
        for f2 in range(8):
            if abs(f2 - f) <= r2 - r:
                j = E.POS.get((r2, f2))
                if j is not None: CONE_B[i] |= 1 << j
    for r2 in range(0, r):
        for f2 in range(8):
            if abs(f2 - f) <= r - r2:
                j = E.POS.get((r2, f2))
                if j is not None: CONE_W[i] |= 1 << j

def _bits(x):
    while x:
        s = x & -x
        yield s.bit_length() - 1
        x ^= s

def features(b, w, k, stm):
    bk = b & k; wk = w & k; bm = b ^ bk; wm = w ^ wk
    n_bm = bm.bit_count(); n_wm = wm.bit_count()
    n_bk = bk.bit_count(); n_wk = wk.bit_count()
    pieces = n_bm + n_wm + n_bk + n_wk
    t = max(0.0, min(1.0, (pieces - 6) / 18.0))  # 1 = middlegame, 0 = endgame
    empty = ~(b | w) & 0xFFFFFFFF
    f = {}
    f['man'] = n_wm - n_bm
    f['king_mg'] = (n_wk - n_bk) * t
    f['king_eg'] = (n_wk - n_bk) * (1 - t)
    f['center'] = ((w & CT).bit_count() - (b & CT).bit_count())
    f['diag_man'] = ((wm & DG).bit_count() - (bm & DG).bit_count())
    f['diag_king'] = ((wk & DG).bit_count() - (bk & DG).bit_count())
    f['adv1'] = ((wm & 65520).bit_count() - (bm & 268369920).bit_count())
    f['adv2'] = ((wm & 4080).bit_count() - (bm & 267386880).bit_count())
    f['adv3'] = ((wm & 240).bit_count() - (bm & 251658240).bit_count())
    f['adv4'] = ((wm & 16711680).bit_count() - (bm & 65280).bit_count())
    f['backrank'] = ((wm & 4026531840).bit_count() - (bm & 15).bit_count())
    f['bridge'] = ((1 if wm & G2 == G2 else 0) + (0.5 if wm & G4 == G4 else 0)
                   - (1 if bm & G1 == G1 else 0) - (0.5 if bm & G3 == G3 else 0))
    # mobility: quiet moves (or captures if forced) for each side
    def mob(bb, ww, kk, side):
        jm = E.jump_mask(bb, ww, kk, side)
        if jm:
            return len(E.gen_caps(bb, ww, kk, side, jm, False))
        return len(E.gen_quiets(bb, ww, kk, side, False, empty if side == stm else None))
    f['mobility'] = mob(b, w, k, 1) - mob(b, w, k, 0)
    # supported men: a friendly man diagonally behind
    sup_w = sum(1 for i in _bits(wm) if wm & SUP_W[i])
    sup_b = sum(1 for i in _bits(bm) if bm & SUP_B[i])
    f['supported'] = sup_w - sup_b
    # runaway men: promotion cone free of enemies and own pieces
    run_w = sum(1 for i in _bits(wm) if not (CONE_W[i] & b) and not (CONE_W[i] & wm))
    run_b = sum(1 for i in _bits(bm) if not (CONE_B[i] & w) and not (CONE_B[i] & bm))
    f['runaway'] = run_w - run_b
    f['trap'] = (wk & CN).bit_count() - (bk & CN).bit_count()
    f['tempo'] = 1 if stm == 1 else -1
    mat = f['man'] * 100 + (n_wk - n_bk) * 164
    f['trade'] = mat * (24 - pieces) / 24.0 / 100.0
    return f

NAMES = ['man', 'king_mg', 'king_eg', 'center', 'diag_man', 'diag_king',
         'adv1', 'adv2', 'adv3', 'adv4', 'backrank', 'bridge', 'mobility',
         'supported', 'runaway', 'trap', 'tempo', 'trade']
# current engine weights expressed on these features (for the baseline + init)
INIT = {'man': 100, 'king_mg': 164, 'king_eg': 178, 'center': 8, 'diag_man': -2,
        'diag_king': -10, 'adv1': 8, 'adv2': 10, 'adv3': 18, 'adv4': 4,
        'backrank': -6, 'bridge': 11, 'mobility': 0, 'supported': 0,
        'runaway': 0, 'trap': 0, 'tempo': 5, 'trade': 0}
K = 100.0  # sigmoid scale: P = 1 / (1 + exp(-eval / K))

def sig(x):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data', nargs='?', default=f'{BASE}/dev/texel/positions.jsonl')
    ap.add_argument('--epochs', type=int, default=300)
    ap.add_argument('--holdout', type=float, default=0.2)
    ap.add_argument('--lr', type=float, default=0.5)
    args = ap.parse_args()
    rows = [json.loads(l) for l in open(args.data)]
    seen = {}
    for r in rows:
        seen[(r['b'], r['w'], r['k'], r['stm'])] = r['y']
    data = [(features(b, w, k, stm), y) for (b, w, k, stm), y in seen.items()]
    print(f'{len(data)} unique positions')
    rng = random.Random(7)
    rng.shuffle(data)
    cut = int(len(data) * (1 - args.holdout))
    train, test = data[:cut], data[cut:]
    def mse(ds, wts):
        s = 0.0
        for f, y in ds:
            ev = sum(wts[n] * f[n] for n in NAMES)
            p = sig(ev / K)
            s += (p - y) ** 2
        return s / len(ds)
    wts = dict(INIT)
    print(f'baseline (current eval weights): train MSE {mse(train, wts):.4f}  test MSE {mse(test, wts):.4f}')
    m = {n: 0.0 for n in NAMES}; v = {n: 0.0 for n in NAMES}
    b1, b2, eps = 0.9, 0.999, 1e-8
    for ep in range(1, args.epochs + 1):
        g = {n: 0.0 for n in NAMES}
        for f, y in train:
            ev = sum(wts[n] * f[n] for n in NAMES)
            p = sig(ev / K)
            d = 2 * (p - y) * p * (1 - p) / K
            for n in NAMES:
                g[n] += d * f[n]
        for n in NAMES:
            g[n] /= len(train)
            m[n] = b1 * m[n] + (1 - b1) * g[n]
            v[n] = b2 * v[n] + (1 - b2) * g[n] * g[n]
            mh = m[n] / (1 - b1 ** ep); vh = v[n] / (1 - b2 ** ep)
            wts[n] -= args.lr * mh / (math.sqrt(vh) + eps)
        if ep % 60 == 0:
            print(f'epoch {ep}: train MSE {mse(train, wts):.4f}  test MSE {mse(test, wts):.4f}')
    print(f'final: train MSE {mse(train, wts):.4f}  test MSE {mse(test, wts):.4f}')
    print('\nTuned weights (feature: init -> tuned):')
    for n in NAMES:
        print(f'  {n:10s} {INIT[n]:7.1f} -> {wts[n]:8.2f}')
    json.dump(wts, open(f'{BASE}/dev/texel/tuned_weights.json', 'w'), indent=1)
    print('\nsaved dev/texel/tuned_weights.json')

if __name__ == '__main__':
    main()
