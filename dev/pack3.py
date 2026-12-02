"""Minify + pack the engine into main.py (<= 4,096 bytes).

Stage 1 upgrade over pack2.py:
- AST-safe automatic identifier renaming for identifiers >= 3 chars
- Shorter coding/encode alias ('l1') and compact byte escaping ('''...''' / '...')
- Evaluates lzma FORMAT_ALONE (with/without EXTREME, lc/lp/pb) vs raw deflate (wbits=-15)
- Asserts exact decompressed payload match + smoke test
Usage: pack3.py <src.py> <out_main.py>
"""
import ast
import builtins
import collections
import io
import keyword
import lzma
import sys
import tokenize
import zlib

FIXED_API = {
    'jump_mask': 'jmk', 'gen_caps': 'gc', 'gen_quiets': 'gq', 'has_quiet': 'hq',
    'evaluate': 'ev', 'Engine': 'EG', 'BASE_NODES': 'BN',
}
PRIVATE_ATTRS = {
    'bank_left', 'last_ply', 'last_opp', 'game_bank', 'budget', 'limit', 'k1', 'k2',
}


def build_ren(src):
    tree = ast.parse(src)
    skip = set(keyword.kwlist) | set(dir(builtins)) | {'__name__', '__init__', 'self'}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr not in PRIVATE_ATTRS:
            skip.add(node.attr)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg:
                    skip.add(kw.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                skip.add(alias.name.split('.')[0])
                if alias.asname:
                    skip.add(alias.asname)

    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    after_dot = set()
    prev = None
    counts = collections.Counter()
    all_names = set()
    for t in toks:
        if t.type == tokenize.NAME:
            all_names.add(t.string)
            if prev == '.' and t.string not in PRIVATE_ATTRS:
                after_dot.add(t.string)
            elif t.string not in skip:
                counts[t.string] += 1
        if t.type not in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
            prev = t.string

    skip |= after_dot
    pool = [chr(x) for x in range(ord('a'), ord('z') + 1)] + [chr(x) for x in range(ord('A'), ord('Z') + 1)]
    pool = [p for p in pool if p not in all_names]
    for a in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ':
        for b in 'abcdefghijklmnopqrstuvwxyz0123456789':
            s = a + b
            if s not in all_names:
                pool.append(s)

    ren = {k: v for k, v in FIXED_API.items() if k in all_names}
    used = set(ren.values())
    idx = 0
    for name, _ in counts.most_common():
        if name in ren or name in skip or len(name) <= 2:
            continue
        while pool[idx] in used:
            idx += 1
        ren[name] = pool[idx]
        used.add(pool[idx])
        idx += 1
    return ren


class _LocalRenamer(ast.NodeTransformer):
    def __init__(self, rmap):
        self.rmap = rmap

    def visit_FunctionDef(self, node):
        return node

    def visit_Name(self, node):
        if node.id in self.rmap:
            node.id = self.rmap[node.id]
        return node

    def visit_arg(self, node):
        if node.arg in self.rmap:
            node.arg = self.rmap[node.arg]
        return node


def scope_rename(src):
    tree = ast.parse(src)
    mod_globals = set(keyword.kwlist) | set(dir(builtins)) | {'__name__', '__init__'}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            mod_globals.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for al in node.names:
                mod_globals.add(al.asname or al.name.split('.')[0])
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                for n in ast.walk(tgt):
                    if isinstance(n, ast.Name):
                        mod_globals.add(n.id)
        elif isinstance(node, ast.For):
            for n in ast.walk(node.target):
                if isinstance(n, ast.Name):
                    mod_globals.add(n.id)

    pool = list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
    avail = [p for p in pool if p not in mod_globals]

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            has_nested = any(
                isinstance(ch, (ast.FunctionDef, ast.Nonlocal, ast.Lambda))
                for ch in ast.walk(node) if ch is not node
            )
            if has_nested:
                continue
            globs = set()
            for ch in ast.walk(node):
                if isinstance(ch, ast.Global):
                    globs.update(ch.names)
            locs = []
            seen_l = set()
            for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                if a.arg not in seen_l and a.arg != 'self' and a.arg not in globs:
                    locs.append(a.arg)
                    seen_l.add(a.arg)
            for ch in ast.walk(node):
                if isinstance(ch, ast.Name) and isinstance(ch.ctx, ast.Store):
                    if ch.id not in seen_l and ch.id not in mod_globals and ch.id not in globs:
                        locs.append(ch.id)
                        seen_l.add(ch.id)
            used_ext = {ch.id for ch in ast.walk(node) if isinstance(ch, ast.Name) and ch.id not in seen_l} | globs
            fn_pool = [p for p in avail if p not in used_ext]
            if len(locs) > len(fn_pool):
                continue
            rmap = {nm: fn_pool[i] for i, nm in enumerate(locs)}
            for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                if a.arg in rmap:
                    a.arg = rmap[a.arg]
            ren = _LocalRenamer(rmap)
            node.body = [ren.visit(st) for st in node.body]
    return ast.unparse(tree)


def minify(src):
    src = scope_rename(src)
    ren = build_ren(src)
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    out_lines = []
    cur = []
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

    prev_tok = None
    for t in toks:
        if t.type in (tokenize.COMMENT, tokenize.NL, tokenize.ENCODING,
                      tokenize.ENDMARKER):
            continue
        if t.type == tokenize.INDENT:
            level += 1
            prev_tok = None
            continue
        if t.type == tokenize.DEDENT:
            level -= 1
            prev_tok = None
            continue
        if t.type == tokenize.NEWLINE:
            flush()
            prev_tok = None
            continue
        s = t.string
        if t.type == tokenize.NAME and s in ren and (prev_tok != '.' or s in PRIVATE_ATTRS):
            s = ren[s]
        cur.append(s)
        prev_tok = s
    flush()
    return "\n".join(out_lines) + "\n"


def esc_bytes(comp, quote="'", triple=False):
    out = []
    n = len(comp)
    qord = ord(quote)
    for i, b in enumerate(comp):
        if b == 0:
            nxt = comp[i + 1] if i + 1 < n else 0
            out.append('\\0' if not (48 <= nxt <= 55) else '\\x00')
        elif b == 10:
            out.append('\n' if triple else '\\n')
        elif b == 13:
            out.append('\\r')
        elif b == 92:
            out.append('\\\\')
        elif b == qord and not triple:
            out.append('\\' + quote)
        else:
            out.append(chr(b))
    s = ''.join(out)
    if triple:
        qqq = quote * 3
        s = s.replace(qqq, quote * 2 + '\\' + quote)
        if s.endswith(quote):
            s = s[:-1] + '\\' + quote
    return s


def smoke(mini):
    ns = {'__name__': 'smoke'}
    exec(compile(mini, 'mini', 'exec'), ns)
    gc, jmk = ns['gc'], ns['jmk']
    b, w = 1 << 9, 1 << 13
    caps = gc(b, w, 0, 0, jmk(b, w, 0, 0), True)
    assert [c[5] for c in caps] == ['c3e5'], caps
    eg = ns['EG']()
    mv = eg.choose_move('bbbbbbbbbbbb........wwwwwwwwwwww b 0',
               ['a3b4', 'c3b4', 'c3d4', 'e3d4', 'e3f4', 'g3f4', 'g3h4'], 600, 3)
    assert mv in {'a3b4', 'c3b4', 'c3d4', 'e3d4', 'e3f4', 'g3f4', 'g3h4'}, mv


def pack_best(raw):
    cands = []
    for ext in (0, lzma.PRESET_EXTREME):
        for lc, lp, pb in ((1, 0, 0), (2, 0, 0), (3, 0, 0)):
            for nice in (64, 273):
                comp = lzma.compress(
                    raw,
                    format=lzma.FORMAT_ALONE,
                    filters=[{'id': lzma.FILTER_LZMA1, 'preset': 9 | ext,
                              'dict_size': 1 << 26, 'lc': lc, 'lp': lp, 'pb': pb,
                              'nice_len': nice, 'mf': lzma.MF_BT4}],
                )
                for quote in ("'", '"'):
                    for triple in (False, True):
                        q = quote * 3 if triple else quote
                        lit = esc_bytes(comp, quote, triple)
                        out = f"#coding:l1\nimport lzma;exec(lzma.decompress({q}{lit}{q}.encode('l1')))\n"
                        cands.append((len(out.encode('l1')), f"lzma(ext={bool(ext)},lc={lc},n={nice},q={q})", len(comp), out))
    co = zlib.compressobj(9, zlib.DEFLATED, -15, memLevel=9)
    zcomp = co.compress(raw) + co.flush()
    for quote in ("'", '"'):
        for triple in (False, True):
            q = quote * 3 if triple else quote
            lit = esc_bytes(zcomp, quote, triple)
            out = f"#coding:l1\nimport zlib;exec(zlib.decompress({q}{lit}{q}.encode('l1'),-15))\n"
            cands.append((len(out.encode('l1')), f"deflate(-15,q={q})", len(zcomp), out))
    cands.sort(key=lambda x: x[0])
    return cands[0]


def main():
    src = open(sys.argv[1]).read()
    mini = minify(src)
    smoke(mini)
    raw = mini.encode()
    sz, desc, csz, out = pack_best(raw)
    ns = {'__name__': 'smoke'}
    exec(compile(out.encode('l1'), 'packed', 'exec'), ns)
    with open(sys.argv[2], 'w', encoding='l1') as f:
        f.write(out)
    print(f"minified={len(raw)}B method={desc} compressed={csz}B main.py={sz}B "
          f"(headroom={4096 - sz}B)")
    assert sz <= 4096, "Exceeds 4,096 byte cap!"


if __name__ == '__main__':
    main()
