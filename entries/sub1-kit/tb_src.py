from collections import deque as D
from array import array as A
import itertools as I
def build(jm_, gc_, gq_, cn):
 T = {}
 P = []
 for nt in (2, 3):
  ix = {}
  S = []
  for cb_ in I.combinations(range(32), nt):
   for rl in I.product(range(4), repeat=nt):
    if not 0 < sum(1 for r in rl if r < 2) < nt:
     continue
    b = w = k = 0
    ok = 1
    for s, r in zip(cb_, rl):
     t = 1 << s
     if r == 0:
      b |= t; k |= t
     elif r == 1:
      if s >= 28: ok = 0; break
      b |= t
     elif r == 2:
      w |= t; k |= t
     else:
      if s < 4: ok = 0; break
      w |= t
    if not ok:
     continue
    for sm in (0, 1):
     st = (b, w, k, sm)
     if cn(*st) == st:
      ix[st] = len(S); S.append(st)
  n = len(S)
  W = bytearray(n)
  M = A('h', [0]) * n
  O = A('i', [0]) * n
  C = A('i')
  X = []
  R = A('i', [0]) * (n + 1)
  for i, (b, w, k, sm) in enumerate(S):
   j = jm_(b, w, k, sm)
   mv = gc_(b, w, k, sm, j) if j else gq_(b, w, k, sm)
   R[i] = len(C)
   if not mv:
    W[i] = 2
    continue
   dg = 0
   for cb, cw, ck, cd, pr in mv:
    if (cw if sm == 0 else cb) == 0:
     rs = (2, 0)
    elif (cb | cw).bit_count() == nt:
     C.append(ix[cn(cb, cw, ck, sm ^ 1)]); dg += 1; continue
    else:
     rs = (0, 0)
     q = cn(cb, cw, ck, sm ^ 1)
     for t in P:
      if q in t:
       rs = t[q]; break
    X.append(rs); C.append(-1 - (len(X) - 1))
    if rs[0] != 1:
     dg += 1
   O[i] = dg
  R[n] = len(C)
  PC = A('i', [0]) * n
  for i in range(n):
   for c in range(R[i], R[i + 1]):
    if C[c] >= 0:
     PC[C[c]] += 1
  PS = A('i', [0]) * (n + 1)
  for i in range(n):
   PS[i + 1] = PS[i] + PC[i]
  PA = A('i', [0]) * len(C)
  CU = A('i', PS[:-1])
  for i in range(n):
   for c in range(R[i], R[i + 1]):
    j = C[c]
    if j >= 0:
     PA[CU[j]] = i; CU[j] += 1
  BK = {}
  WQ = D()
  def pl(i):
   BK.setdefault(int(M[i]), D()).append(i)
  for i in range(n):
   if W[i] == 2:
    pl(i)
   else:
    bs = None
    for c in range(R[i], R[i + 1]):
     cc = C[c]
     if cc < 0 and X[-1 - cc][0] == 2:
      d = X[-1 - cc][1] + 1
      if bs is None or d < bs:
       bs = d
    if bs is not None:
     W[i] = 1; M[i] = bs; WQ.append(i)
  for i in range(n):
   if not W[i] and O[i] == 0 and R[i + 1] > R[i] and all(C[c] < 0 and X[-1 - C[c]][0] == 1 for c in range(R[i], R[i + 1])):
    W[i] = 2
    M[i] = max(X[-1 - C[c]][1] for c in range(R[i], R[i + 1])) + 1
    pl(i)
  def pw(j):
   for pi in range(PS[j], PS[j + 1]):
    i = PA[pi]
    if W[i]:
     continue
    O[i] -= 1
    if O[i] == 0:
     W[i] = 2
     M[i] = max(M[C[c]] if C[c] >= 0 else X[-1 - C[c]][1] for c in range(R[i], R[i + 1])) + 1
     pl(i)
  while 1:
   while WQ:
    pw(WQ.popleft())
   nx = None
   for d in sorted(BK):
    if BK[d]:
     nx = d; break
   if nx is None:
    break
   j = BK[nx].popleft()
   for pi in range(PS[j], PS[j + 1]):
    i = PA[pi]
    if W[i]:
     continue
    W[i] = 1; M[i] = M[j] + 1; WQ.append(i)
  cl = {}
  for i, s in enumerate(S):
   cl[s] = (W[i], int(M[i]))
  P.append(cl); T.update(cl)
 return T
