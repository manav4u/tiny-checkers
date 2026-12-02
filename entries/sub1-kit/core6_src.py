import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ALL = 0xFFFFFFFF
M1 = 0x00707070
M2 = 0x0E0E0E00
ME = 0x0E0E0E0E
MO = 0x70707070
CTR = 0x00066000
EDGE = 0x81818181
DC = 0x11000088
B_BR = 0x0000000A
W_BR = 0x50000000
B_OREO = 0x00000026
W_OREO = 0x64000000
INF = 40000
MATE = 30000
BN = 26400
RC = tuple(((i >> 2), ((i & 3) << 1) | ((i >> 2) & 1)) for i in range(32))
SQ = tuple(f"{'abcdefgh'[f]}{r + 1}" for r, f in RC)
POS = {rc: i for i, rc in enumerate(RC)}
DIST = tuple(tuple(abs(r1 - r2) + abs(f1 - f2) for r2, f2 in RC) for r1, f1 in RC)
CNTR_D = tuple(abs(2 * r - 7) + abs(2 * f - 7) for r, f in RC)
_ju, _jd, _jk = [], [], []
for _i, (_r, _f) in enumerate(RC):
 u, d = [], []
 for dr, df in ((1, -1), (1, 1)):
  m, l = POS.get((_r + dr, _f + df)), POS.get((_r + 2 * dr, _f + 2 * df))
  if m is not None and l is not None:
   u.append((1 << m, l, 1 << l))
 for dr, df in ((-1, -1), (-1, 1)):
  m, l = POS.get((_r + dr, _f + df)), POS.get((_r + 2 * dr, _f + 2 * df))
  if m is not None and l is not None:
   d.append((1 << m, l, 1 << l))
 _ju.append(tuple(u))
 _jd.append(tuple(d))
 _jk.append(tuple(u + d))
J_UP, J_DN, J_K = tuple(_ju), tuple(_jd), tuple(_jk)
class SP(Exception):
 pass
UP = ((4, 0xFFFFFFFF), (3, ME), (5, M1))
DN = ((-4, 0xFFFFFFFF), (-3, MO), (-5, M2))
UP_DN = UP + DN
def JM(b, w, k, stm, emp=None):
 if emp is None:
  emp = ~(b | w) & ALL
 if stm == 0:
  m1, m2 = w & M1, w & M2
  t4 = (emp >> 4) & w
  j = ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & b
  bk = b & k
  if bk:
   u4 = (emp << 4) & w
   j |= ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & bk
  return j
 m1, m2 = b & M1, b & M2
 u4 = (emp << 4) & b
 j = ((((emp << 5) & m2) << 4) | ((u4 & M1) << 5) | ((u4 & M2) << 3) | (((emp << 3) & m1) << 4)) & w
 wk = w & k
 if wk:
  t4 = (emp >> 4) & b
  j |= ((((emp >> 5) & m1) >> 4) | ((t4 & M2) >> 5) | ((t4 & M1) >> 3) | (((emp >> 3) & m2) >> 4)) & wk
 return j
def HQ(b, w, k, stm, emp=None):
 if emp is None:
  emp = ~(b | w) & ALL
 if stm == 0:
  if (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & b):
   return True
  bk = b & k
  if bk and (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & bk):
   return True
  return False
 if (((emp << 4) | ((emp << 3) & MO) | ((emp << 5) & M2)) & w):
  return True
 wk = w & k
 if wk and (((emp >> 4) | ((emp >> 3) & ME) | ((emp >> 5) & M1)) & wk):
  return True
 return False
def CD(s, cop, ck, cnt, path, base, isk, promo, tbl, sq, stm, ws, out):
 emp = ~(base | cop) & ALL
 found = False
 for mb, lsq, lb in tbl[s]:
  if (cop & mb) and (emp & lb):
   found = True
   nop = cop ^ mb
   nk = ck & ~mb
   npath = (path + SQ[lsq]) if ws else ""
   if not isk and (lb & promo):
    nmy = base | lb
    t = (nmy, nop, nk | lb, (sq << 5) | lsq, cnt + 2) if stm == 0 else (nop, nmy, nk | lb, (sq << 5) | lsq, cnt + 2)
    out.append(t + (npath,) if ws else t)
   else:
    CD(lsq, nop, nk, cnt + 1, npath, base, isk, promo, tbl, sq, stm, ws, out)
 if not found and cnt:
  eb = 1 << s
  nmy = base | eb
  nkk = (ck | eb) if isk else ck
  t = (nmy, cop, nkk, (sq << 5) | s, cnt) if stm == 0 else (cop, nmy, nkk, (sq << 5) | s, cnt)
  out.append(t + (path,) if ws else t)
def GC(b, w, k, stm, jmask, ws=False):
 out = []
 if stm == 0:
  my, op, promo, mtbl = b, w, 0xF0000000, J_UP
 else:
  my, op, promo, mtbl = w, b, 0x0000000F, J_DN
 while jmask:
  sb = jmask & -jmask
  jmask ^= sb
  sq = sb.bit_length() - 1
  isk = bool(k & sb)
  base = my ^ sb
  kb = (k ^ sb) if isk else k
  tbl = J_K if isk else mtbl
  CD(sq, op, kb, 0, SQ[sq] if ws else "", base, isk, promo, tbl, sq, stm, ws, out)
 return out
def GQ(b, w, k, stm, ws=False, emp=None):
 if emp is None:
  emp = ~(b | w) & ALL
 out = []
 if stm == 0:
  my, op, promo, fwd = b, w, 0xF0000000, UP
 else:
  my, op, promo, fwd = w, b, 0x0000000F, DN
 mk = my & k
 for pieces, dirs, isk in ((my ^ mk, fwd, 0), (mk, UP_DN, 1)):
  if not pieces:
   continue
  for d, mask in dirs:
   srcs = (((emp >> d) if d > 0 else (emp << -d)) & pieces) & mask
   while srcs:
    sb = srcs & -srcs
    srcs ^= sb
    sq = sb.bit_length() - 1
    to = sq + d
    tb = 1 << to
    nmy = (my ^ sb) | tb
    if isk:
     nk, pr = (k ^ sb) | tb, 0
    elif tb & promo:
     nk, pr = k | tb, 1
    else:
     nk, pr = k, 0
    code = (sq << 5) | to
    t = (nmy, op, nk, code, pr) if stm == 0 else (op, nmy, nk, code, pr)
    out.append(t + (SQ[sq] + SQ[to],) if ws else t)
 return out
def EV(b, w, k, stm, nc, emp=None):
 if emp is None:
  emp = ~(b | w) & ALL
 bk = b & k
 wk = w & k
 bm = b ^ bk
 wm = w ^ wk
 nbm = bm.bit_count()
 nwm = wm.bit_count()
 nbk = bk.bit_count()
 nwk = wk.bit_count()
 tot = nbm + nwm + nbk + nwk
 ph = tot if tot < 24 else 24
 md = (nbm - nwm) * 100
 mat = ((md + (nbk - nwk) * 164) * ph + (md + (nbk - nwk) * 178) * (24 - ph)) // 24
 sc = mat + (mat * (24 - tot)) // 48
 sc += ((b & CTR).bit_count() - (w & CTR).bit_count()) * 8
 sc += (bk & EDGE).bit_count() * -10 - (bm & EDGE).bit_count() * 2
 sc -= (wk & EDGE).bit_count() * -10 - (wm & EDGE).bit_count() * 2
 sc += (bm & 0x0FFF0000).bit_count() * 8 - (wm & 0x0000FFF0).bit_count() * 8
 sc += (bm & 0x0FF00000).bit_count() * 10 - (wm & 0x00000FF0).bit_count() * 10
 sc += (bm & 0x0F000000).bit_count() * 18 - (wm & 0x000000F0).bit_count() * 18
 sc += (bm & 0x0000FF00).bit_count() * 4 - (wm & 0x00FF0000).bit_count() * 4
 if bm & 0x0F000000:
  sc += (((emp >> 4) | ((emp >> 3) & ME)) & bm & 0x0F000000).bit_count() * (26 if stm == 0 else 16)
 if wm & 0x000000F0:
  sc -= (((emp << 4) | ((emp << 3) & MO)) & wm & 0x000000F0).bit_count() * (26 if stm == 1 else 16)
 if nwm:
  sc += (bm & 0x0000000F).bit_count() * 6
  if (bm & B_BR) == B_BR:
   sc += 14
  if (bm & B_OREO) == B_OREO:
   sc += 8
 if nbm:
  sc -= (wm & 0xF0000000).bit_count() * 6
  if (wm & W_BR) == W_BR:
   sc -= 14
  if (wm & W_OREO) == W_OREO:
   sc -= 8
 if tot <= 10 and (mat >= 60 or mat <= -60):
  if mat > 0 and bk:
   sc += MP(bk, w, wk, nbk, nwm + nwk)
  elif mat < 0 and wk:
   sc -= MP(wk, b, bk, nwk, nbm + nbk)
 sc += 5 if stm == 0 else -5
 if nc >= 24:
  sc = (sc * (40 - nc)) >> 4
 return sc if stm == 0 else -sc
def MP(myk, opa, opk, nmk, nop):
 ds = 0
 x = myk
 while x:
  lb = x & -x
  x ^= lb
  drow = DIST[lb.bit_length() - 1]
  ty = opa
  while ty:
   eb = ty & -ty
   ty ^= eb
   ds += drow[eb.bit_length() - 1]
 sc = -((ds * 4) // (nmk * nop))
 ty = opa
 while ty:
  eb = ty & -ty
  ty ^= eb
  sc += CNTR_D[eb.bit_length() - 1] * 2
 return sc - (opk & DC).bit_count() * 14
TT = {}
HI = [0] * 2048
K1 = [0] * 128
K2 = [0] * 128
ND = 0
LM = 0
MT = 0
MA = 0
MB = 0
MH = 0
TB = {}
R16 = [int(format(i, '016b')[::-1], 2) for i in range(65536)]
def R32(m):
 return (R16[m & 0xFFFF] << 16) | R16[m >> 16]
def CN(b, w, k, stm):
 mb, mw, mk = R32(w), R32(b), R32(k)
 if (b, w, k, stm) <= (mb, mw, mk, stm ^ 1):
  return (b, w, k, stm)
 return (mb, mw, mk, stm ^ 1)
def TP(b, w, k, stm, nc, ply):
 r = TB.get(CN(b, w, k, stm))
 if r is None:
  return None
 wdl, dtm = r
 if wdl == 0:
  return 0
 if nc + dtm >= 40:
  if k == (b | w):
   return 0
  return None
 return (MATE - ply - dtm) if wdl == 1 else (-MATE + ply + dtm)
def ET():
 if not TB:
  import tb as _m
  TB.update(_m.build(JM, GC, GQ, CN))
def AJ(s, p):
 return s + p if s > 25000 else (s - p if s < -25000 else s)
def CK(m):
 return (m[4] + 100) if m[3] == MT else m[4]
def MK(m):
 c = m[3]
 if c == MT:
  return 10000000
 if m[4]:
  return 500000
 if c == MA:
  return 200000
 if c == MB:
  return 190000
 return HI[MH | c]
def AB(b, w, k, stm, depth, alpha, beta, nc, ply, tply):
 global ND, MT, MA, MB, MH
 ND += 1
 if ND >= LM:
  raise SP
 if nc >= 40:
  return 0
 emp = ~(b | w) & ALL
 if TB and (b | w).bit_count() <= 3:
  tbs = TP(b, w, k, stm, nc, ply)
  if tbs is not None:
   return tbs
 jm = JM(b, w, k, stm, emp)
 if depth <= 0 and not jm:
  if not HQ(b, w, k, stm, emp):
   return -MATE + ply
  if tply >= 400:
   return 0
  return EV(b, w, k, stm, nc, emp)
 oa = alpha
 tmv = 0
 tcaps = 0
 tt = TT
 key = (b, w, k, stm)
 ent = tt.get(key)
 if ent is not None:
  td, tf, ts, tmv, tcaps, snc = ent
  if td >= depth:
   us = (nc + depth < 40 and snc + depth < 40 and nc < 24 and snc < 24)
   if not us:
    if ts > 0 and tf != 2 and nc <= snc:
     us = True
    elif ts <= 0 and tf != 1 and nc >= snc:
     us = True
   if us:
    ts = AJ(ts, -ply)
    if tf == 0:
     return ts
    if tf == 1 and ts >= beta:
     return ts
    if tf == 2 and ts <= alpha:
     return ts
 tsc = None
 if tmv and depth >= 1:
  frm = tmv >> 5
  to = tmv & 31
  fb = 1 << frm
  tb2 = 1 << to
  if stm == 0:
   nb2 = (b ^ fb) | tb2
   nw2 = w & ~tcaps
  else:
   nw2 = (w ^ fb) | tb2
   nb2 = b & ~tcaps
  nk2 = k & ~tcaps
  if k & fb:
   nk2 = (nk2 ^ fb) | tb2
  elif (tb2 & 0xF0000000) if stm == 0 else (tb2 & 0x0000000F):
   nk2 |= tb2
  sc2 = -AB(nb2, nw2, nk2, stm ^ 1, depth - 1, -beta, -alpha, 0 if jm else nc + 1, ply + 1, tply + 1)
  if sc2 >= beta:
   tt[key] = (depth, 1, AJ(sc2, ply), tmv, tcaps, nc)
   return sc2
  tsc = sc2
 if jm:
  moves = GC(b, w, k, stm, jm)
  is_cap = True
 else:
  moves = GQ(b, w, k, stm, False, emp)
  is_cap = False
  if not moves:
   return -MATE + ply
 if tply >= 400:
  return 0
 n_mv = len(moves)
 ext = 1 if (n_mv == 1 and ply < 40) else 0
 nd = depth + ext
 k1 = K1
 k2 = K2
 hist = HI
 if n_mv > 1:
  MT = tmv
  if is_cap:
   moves.sort(key=CK, reverse=True)
  else:
   MA = k1[ply]
   MB = k2[ply]
   MH = stm << 10
   moves.sort(key=MK, reverse=True)
 fut = False
 if not is_cap and not ext and nd == 1 and alpha > -25000 and beta < 25000 and nc < 24 and (b | w).bit_count() > 8:
  se = EV(b, w, k, stm, nc, emp)
  if se + 115 <= alpha:
   fut = True
 nstm = stm ^ 1
 nnc = 0 if is_cap else (nc + 1)
 bsc = -INF
 bc = moves[0][3]
 bcp = 0
 if tsc is not None and n_mv > 1:
  bsc = tsc
  bc = tmv
  bcp = tcaps
  if tsc > alpha:
   alpha = tsc
 for i, (nb, nw, nk, code, pr) in enumerate(moves):
  if tsc is not None and n_mv > 1 and code == tmv:
   continue
  if fut and i >= 2 and not pr:
   continue
  if i == 0:
   sc = -AB(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)
  else:
   r = 0
   if not is_cap and not pr and not ext and nd >= 3 and i >= 3:
    r = 2 if (nd >= 6 and i >= 8) else 1
   sc = -AB(nb, nw, nk, nstm, nd - 1 - r, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
   if sc > alpha and r:
    sc = -AB(nb, nw, nk, nstm, nd - 1, -alpha - 1, -alpha, nnc, ply + 1, tply + 1)
   if alpha < sc < beta:
    sc = -AB(nb, nw, nk, nstm, nd - 1, -beta, -alpha, nnc, ply + 1, tply + 1)
  if sc > bsc:
   bsc = sc
   bc = code
   bcp = (w & ~nw) if stm == 0 else (b & ~nb)
   if sc > alpha:
    alpha = sc
    if alpha >= beta:
     if not is_cap:
      if k1[ply] != code:
       k2[ply] = k1[ply]
       k1[ply] = code
      hk = (stm << 10) | code
      hist[hk] += nd * nd
     break
 tf = 2 if bsc <= oa else (1 if bsc >= beta else 0)
 tt[key] = (depth, tf, AJ(bsc, ply), bc, bcp, nc)
 return bsc
