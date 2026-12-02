import importlib.util, itertools, time, resource
D = '/home/hatch/workspace/makefun-checkers/dev/'
spec = importlib.util.spec_from_file_location('tb', D + 'tb.py')
T = importlib.util.module_from_spec(spec); spec.loader.exec_module(T)
def kings4():
    for combo in itertools.combinations(range(32), 4):
        for nb in (1, 2, 3):
            for bset in itertools.combinations(combo, nb):
                b = sum(1 << s for s in bset)
                w = sum(1 << s for s in combo) ^ b
                yield b, w, b | w
tabs = []
for n in (2, 3):
    t, s = T.build(n, tabs); tabs.append(t)
T.enumerate_states = lambda n: kings4()
t, s = T.build(4, tabs)
print('kings-only 4-piece:', s)
print(f'peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB')
