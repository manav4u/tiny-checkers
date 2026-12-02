# Faithful Python port of the make.fun house engine (kit program/env/server.mjs):
# evaluateMasks + negamax alphabetaMove, UNPERTURBED style, on our bitboards.
# Eval: material (man 100, king 130) + PST + trade term trunc(mat*(24-pieces)/96).
# Search: plain alpha-beta, TT, killers+history ordering, capture extension at
# the horizon, iterative deepening that drops an over-budget iteration whole.
import importlib.util, math

spec = importlib.util.spec_from_file_location('eng', '/home/hatch/workspace/makefun-checkers/dev/engine_s3b.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)

MAN_VALUE = 100
KING_VALUE = 130
MATE = 100000
ADV = [0, 0, 2, 4, 7, 11, 16, 0]

def _pst():
    man = [0] * 32
    king = [0] * 32
    for sq in range(32):
        r = sq >> 2
        f = ((sq & 3) << 1) | ((sq >> 2) & 1)
        m = ADV[r]
        if 2 <= r <= 5 and 2 <= f <= 5:
            m += 3
        if f == 0 or f == 7:
            m -= 1
        if r == 0:
            m += 8 if f in (2, 6) else (4 if f == 4 else 0)
        man[sq] = m
        c = min(f, 7 - f) + min(r, 7 - r)
        king[sq] = 3 * c - 6
    return man, king

MAN_PST, KING_PST = _pst()

def evaluate(b, w, k, stm):
    mat = 0
    pos = 0
    m = b
    while m:
        sq = (m & -m).bit_length() - 1
        m &= m - 1
        if (k >> sq) & 1:
            mat += KING_VALUE; pos += KING_PST[sq]
        else:
            mat += MAN_VALUE; pos += MAN_PST[sq]
    m = w
    while m:
        sq = (m & -m).bit_length() - 1
        m &= m - 1
        if (k >> sq) & 1:
            mat -= KING_VALUE; pos -= KING_PST[31 - sq]
        else:
            mat -= MAN_VALUE; pos -= MAN_PST[31 - sq]
    pieces = (b | w).bit_count()
    trade = math.trunc(mat * (24 - pieces) / 96)
    score = mat + pos + trade
    return score if stm == 0 else -score

class House:
    def __init__(self, node_budget):
        self.budget = node_budget
        self.tt = {}
        self.nodes = 0
        self.limit = 0
        self.aborted = False

    def _negamax(self, b, w, k, stm, nc, ply, depth, alpha, beta, game_ply):
        self.nodes += 1
        if self.limit > 0 and self.nodes >= self.limit:
            self.aborted = True
            return 0
        if nc >= 40:
            return 0
        jm = E.jump_mask(b, w, k, stm)
        if jm:
            moves = E.gen_caps(b, w, k, stm, jm, False)
            capture = True
        else:
            moves = E.gen_quiets(b, w, k, stm, False)
            capture = False
            if not moves:
                return -MATE + ply
        if game_ply >= 400:
            return 0
        if depth <= 0 and not capture:
            return evaluate(b, w, k, stm)
        if depth < 0:
            depth = 0
        key = (b, w, k, stm, nc)
        ent = self.tt.get(key)
        tt_move = None
        if ent is not None and ent[0] >= depth:
            _, flag, val, tt_move = ent
            if flag == 0 or (flag == 1 and val >= beta) or (flag == 2 and val <= alpha):
                return val
        # ordering: TT move, captures by victims, crowning, then rest
        def okey(mv):
            if tt_move is not None and mv[3] == tt_move:
                return (4, 0)
            if capture:
                return (3, 0)
            if mv[4]:
                return (2, 0)
            return (1, 0)
        moves.sort(key=okey, reverse=True)
        alpha0 = alpha
        best = -MATE - 1
        best_code = moves[0][3]
        for (nb, nw, nk, code, crown) in moves:
            score = -self._negamax(nb, nw, nk, stm ^ 1, 0 if capture else nc + 1,
                                    ply + 1, depth - 1, -beta, -alpha, game_ply + 1)
            if self.aborted:
                return 0
            if score > best:
                best = score; best_code = code
            if score > alpha:
                alpha = score
            if alpha >= beta:
                break
        flag = 2 if best <= alpha0 else (1 if best >= beta else 0)
        self.tt[key] = (depth, flag, best, best_code)
        return best

    def choose(self, b, w, k, stm, nc, plies):
        jm = E.jump_mask(b, w, k, stm)
        moves = E.gen_caps(b, w, k, stm, jm, True) if jm else E.gen_quiets(b, w, k, stm, True)
        if len(moves) == 1:
            return moves[0]
        order = list(moves)
        best = order[0]
        self.nodes = 0
        for d in range(1, 65):
            self.limit = 0 if d == 1 else self.budget
            self.aborted = False
            alpha = -MATE - 1
            scored = []
            for mv in order:
                self.nodes += 0  # root moves are not node-counted in the JS either (negamax counts children)
                s = -self._negamax(mv[0], mv[1], mv[2], stm ^ 1, 0 if jm else nc + 1,
                                   1, d - 1, -MATE - 1, -alpha, plies + 1)
                if self.aborted:
                    break
                scored.append((s, mv))
                if s > alpha:
                    alpha = s
            if self.aborted:
                break
            scored.sort(key=lambda t: -t[0])
            order = [mv for _, mv in scored]
            best = order[0]
            if scored and scored[0][0] >= MATE - 128:
                break
            if self.budget and self.nodes >= self.budget:
                break
        return best
