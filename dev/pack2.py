"""Minify + pack the engine into main.py (<= 4,096 bytes).

Pipeline: tokenize-based rebuild (comments dropped, identifiers renamed,
1-space indentation, minimal spacing) -> lzma -> base85 wrapper.
Usage: pack2.py <src.py> <out_main.py>
"""
import base64
import io
import lzma
import sys
import tokenize

REN = {
    'jump_mask': 'jmk', 'gen_caps': 'gc', 'gen_quiets': 'gq', 'has_quiet': 'hq',
    'evaluate': 'ev', '_mop': 'mp', 'Engine': 'EG', 'choose_move': 'cm',
    'budget': 'bg', 'BASE_NODES': 'BN', 'B_OREO': 'BO', 'W_OREO': 'WO',
    'B_BR': 'BB', 'W_BR': 'WB', 'CNTR_D': 'CD', 'J_UP': 'JU', 'J_DN': 'JD',
    'J_K': 'JK', 'DIST': 'DS', 'with_str': 'ws', 'pos_str': 'ps',
    'legal_moves': 'lm', 'opp_rating': 'opr', 'board_s': 'bs', 'side_s': 'ss',
    'nc_s': 'ns', 'legal_set': 'ls', 'cur_best_idx': 'cbi', 'cur_best_sc': 'cbs',
    'best_mv': 'bmv', 'prev_sc': 'psc', 'best_sc': 'bsc', 'best_c': 'bc',
    'orig_a': 'oa', 'use_tt': 'ut', 'tt_mv': 'tm', 'is_cap': 'ic', 'n_mv': 'nmv',
    'nstm': 'nt', 'nnc': 'nn', 'my_base': 'myb', 'k_base': 'kbs', 'is_k': 'ik',
    'pieces': 'pc', 'promo': 'pm', 'srcs': 'sr', 'self': 's', 'emp': 'e',
    'moves': 'mv', 'depth': 'dp', 'alpha': 'al', 'beta': 'be', 'nodes': 'nd',
    'limit': 'li', 'tply': 'tp', 'found': 'fd', 'result': 'rs',
}


def minify(src):
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    out_lines = []
    cur = []          # tokens of the current logical line
    level = 0

    def flush():
        nonlocal cur
        if not cur:
            return
        txt = cur[0]
        for p in cur[1:]:
            a = txt[-1]
            need = (a.isalnum() or a == '_') and (p[0].isalnum() or p[0] == '_')
            txt += (' ' if need else '') + p
        out_lines.append(' ' * level + txt)
        cur = []

    for t in toks:
        if t.type in (tokenize.COMMENT, tokenize.NL, tokenize.ENCODING,
                      tokenize.ENDMARKER):
            continue
        if t.type == tokenize.INDENT:
            level += 1
            continue
        if t.type == tokenize.DEDENT:
            level -= 1
            continue
        if t.type == tokenize.NEWLINE:
            flush()
            continue
        s = t.string
        if t.type == tokenize.NAME and s in REN:
            s = REN[s]
        cur.append(s)
    flush()
    return "\n".join(out_lines) + "\n"


ESC = {0x00, 0x0A, 0x0D, 0x5C, 0x27}


def smoke(mini):
    ns = {'__name__': 'smoke'}
    exec(compile(mini, 'mini', 'exec'), ns)
    gc, jmk = ns['gc'], ns['jmk']
    b, w = 1 << 9, 1 << 13  # c3 man, d4 man: forced capture c3e5
    caps = gc(b, w, 0, 0, jmk(b, w, 0, 0), True)
    assert [c[5] for c in caps] == ['c3e5'], caps
    eg = ns['EG']()
    mv = eg.cm('bbbbbbbbbbbb........wwwwwwwwwwww b 0',
               ['a3b4', 'c3b4', 'c3d4', 'e3d4', 'e3f4', 'g3f4', 'g3h4'], 600, 3)
    assert mv in {'a3b4', 'c3b4', 'c3d4', 'e3d4', 'e3f4', 'g3f4', 'g3h4'}, mv


def main():
    src = open(sys.argv[1]).read()
    mini = minify(src)
    smoke(mini)
    raw = mini.encode()
    comp = lzma.compress(raw, format=lzma.FORMAT_ALONE, filters=[{'id': lzma.FILTER_LZMA1, 'dict_size': 1 << 26, 'lc': 2, 'lp': 0, 'pb': 0}])
    lit = ''.join(f'\\x{b:02x}' if b in ESC else chr(b) for b in comp)
    out = ("#coding:latin-1\nimport lzma;exec(lzma.decompress('"
           + lit + "'.encode('latin1')))\n")
    with open(sys.argv[2], 'w', encoding='latin-1') as f:
        f.write(out)
    print(f"minified={len(raw)}B compressed={len(comp)}B main.py={len(out.encode('latin-1'))}B "
          f"(headroom={4096 - len(out.encode('latin-1'))}B)")
    assert len(out.encode('latin-1')) <= 4096, "Exceeds 4,096 byte cap!"


if __name__ == '__main__':
    main()
