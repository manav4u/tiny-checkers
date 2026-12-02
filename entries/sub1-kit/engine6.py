import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core6 as C
from core6 import JM, GC, GQ, AB, BN, INF, SP
class Eng:
 def __init__(self):
  C.ET()
  self.tt = {}
  self.hist = [0] * 2048
  self.k1 = [0] * 128
  self.k2 = [0] * 128
  self.nodes = 0
  self.limit = 0
  self.bank_left = 0
  self.last_ply = 999
  self.last_opp = -1
 def game_bank(self, opp):
  for lim, mult in ((750, 5), (1000, 9), (1250, 34), (1450, 50)):
   if opp <= lim:
    return BN * mult
  return BN * 43
 def budget(self, plies, pieces, mat, n_legal):
  lim = self.bank_left // max(14, 32 - (plies >> 1))
  if pieces <= 6 and -80 < mat < 80:
   lim >>= 1
  if n_legal <= 2:
   lim = (lim * 3) >> 2
  if self.bank_left > 500 and lim > self.bank_left:
   lim = self.bank_left
  return max(500, lim)
 def choose_move(self, pos_str, legal_moves, opp, plies):
  self.nodes = 0
  if plies <= self.last_ply or opp != self.last_opp:
   self.bank_left = self.game_bank(opp)
  self.last_ply = plies
  self.last_opp = opp
  if len(legal_moves) == 1:
   return legal_moves[0]
  if len(self.tt) > 160000:
   self.tt.clear()
  self.k1 = [0] * 128
  self.k2 = [0] * 128
  board_s, side_s, nc_s = pos_str.split()
  b = w = k = 0
  for i, ch in enumerate(board_s):
   if ch != ".":
    bit = 1 << i
    if ch in "bB":
     b |= bit
    else:
     w |= bit
    if ch.isupper():
     k |= bit
  stm = 0 if side_s == "b" else 1
  nc = int(nc_s)
  jm = JM(b, w, k, stm)
  is_cap = bool(jm)
  rmoves = GC(b, w, k, stm, jm, True) if is_cap else GQ(b, w, k, stm, True)
  legal_set = set(legal_moves)
  rmoves = [m for m in rmoves if m[5] in legal_set]
  if not rmoves:
   return legal_moves[0]
  if len(rmoves) == 1:
   return rmoves[0][5]
  if not self.hist:
   self.hist = [0] * 2048
  C.TT = self.tt
  C.HI = self.hist
  C.K1 = self.k1
  C.K2 = self.k2
  C.ND = 0
  pieces = (b | w).bit_count()
  mat = ((b & ~k).bit_count() - (w & ~k).bit_count()) * 100 + ((b & k).bit_count() - (w & k).bit_count()) * (178 if pieces <= 10 else 164)
  C.LM = self.limit = self.budget(plies, pieces, mat, len(rmoves))
  nstm = stm ^ 1
  nnc = 0 if is_cap else (nc + 1)
  best_mv = rmoves[0][5]
  prev_sc = 0
  same_cnt = 0
  for depth in range(1, 30):
   if depth > 1 and C.ND * 2 >= C.LM:
    break
   win = 40 if depth >= 4 else INF
   alpha = max(-INF, prev_sc - win)
   beta = min(INF, prev_sc + win)
   part_mv = None
   try:
    while True:
     cbi = 0
     cbs = -INF
     sec_sc = -INF
     part_mv = None
     a = alpha
     for i, (nb, nw, nk, code, pr, mstr) in enumerate(rmoves):
      if i == 0:
       sc = -AB(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
      else:
       sc = -AB(nb, nw, nk, nstm, depth - 1, -a - 1, -a, nnc, 1, plies + 1)
       if a < sc < beta:
        sc = -AB(nb, nw, nk, nstm, depth - 1, -beta, -a, nnc, 1, plies + 1)
      if sc > cbs:
       if i > 0:
        sec_sc = cbs
        part_mv = mstr
       cbs = sc
       cbi = i
       if sc > a:
        a = sc
        if a >= beta:
         break
      elif i > 0 and sc > sec_sc:
       sec_sc = sc
     if cbs <= alpha and alpha > -INF:
      alpha = -INF
     elif cbs >= beta and beta < INF:
      beta = INF
     else:
      break
    new_mv = rmoves[cbi][5]
    same_cnt = (same_cnt + 1) if (depth > 1 and new_mv == best_mv) else 1
    best_mv = new_mv
    prev_sc = cbs
    if cbi:
     rmoves.insert(0, rmoves.pop(cbi))
    if abs(prev_sc) > 25000:
     break
    if depth >= 7 and same_cnt >= 3 and cbi == 0 and cbs - sec_sc >= 150:
     if C.ND * 20 >= C.LM * 7:
      break
     C.LM = min(C.LM, max(C.ND + 1, (C.LM * 7) // 20))
   except SP:
    if part_mv is not None:
     best_mv = part_mv
    break
  self.nodes = C.ND
  self.bank_left = max(0, self.bank_left - C.ND)
  return best_mv
def main():
 import urllib.request
 url = os.environ["MAKEFUN_ENV_URL"]
 hdrs = {"Content-Type": "application/json"}
 def post(path, payload):
  body = json.dumps(payload).encode()
  for _ in range(2):
   try:
    req = urllib.request.Request(url + path, data=body, headers=hdrs)
    with urllib.request.urlopen(req, timeout=60) as resp:
     return json.loads(resp.read())
   except Exception:
    pass
  raise SystemExit
 eng = Eng()
 while True:
  st = post("/game", {})
  if st.get("status") == "done":
   break
  eng.tt.clear()
  eng.hist[:] = [0] * 2048
  eng.last_ply = 999
  gid = st["game"]
  opp = st.get("opponent_rating", 1200)
  while st.get("status") == "your_move":
   mv = eng.choose_move(st["position"], st["legal_moves"], opp, st.get("plies", 0))
   st = post("/move", {"game": gid, "move": mv})
if __name__ == "__main__":
 main()
