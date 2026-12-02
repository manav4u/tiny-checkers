# Bellman-consistency audit of the tablebase: for sampled states, regenerate
# children and check the TB verdict/dtm against the children's verdicts.
import importlib.util, random, sys
D = '/home/hatch/workspace/makefun-checkers/dev/'
spec = importlib.util.spec_from_file_location('tb', D + 'tb.py')
T = importlib.util.module_from_spec(spec); spec.loader.exec_module(T)
E = T.E

tab, stats = T.build_all(3)
random.seed(7)
keys = list(tab)
sample = random.sample(keys, 20000)
bad = 0
for (b, w, k, stm) in sample:
    wdl, dtm = tab[(b, w, k, stm)]
    jm = E.jump_mask(b, w, k, stm)
    moves = E.gen_caps(b, w, k, stm, jm) if jm else E.gen_quiets(b, w, k, stm)
    childs = []
    for (nb, nw, nk, code, pr) in moves:
        if (nw if stm == 0 else nb) == 0:
            childs.append((2, 0))
        else:
            childs.append(tab[T.canon(nb, nw, nk, stm ^ 1)])
    if not moves:
        ok = (wdl == 2 and dtm == 0)
    elif wdl == 1:
        ok = any(c[0] == 2 for c in childs) and dtm == min(c[1] for c in childs if c[0] == 2) + 1
    elif wdl == 2:
        ok = all(c[0] == 1 for c in childs) and dtm == max(c[1] for c in childs) + 1
    else:
        ok = not any(c[0] == 2 for c in childs) and any(c[0] == 0 for c in childs)
    if not ok:
        bad += 1
        if bad <= 5:
            print('INCONSISTENT', (b, w, k, stm), (wdl, dtm), 'children:', childs[:8])
print(f'audited {len(sample)} states: {bad} inconsistent')
