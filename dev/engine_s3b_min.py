import json,os
X=4294967295
M1=7368816
M2=235802112
ME=235802126
MO=1886417008
ak=417792
Y=2172748161
DC=285212808
al=10
am=1342177280
an=38
ao=1677721600
S=40000
ap=30000
BN=24000
RC=tuple(((i>>2,(i&3)<<1|i>>2&1)for i in range(32)))
SQ=tuple((f"{'abcdefgh'[f]}{r+1}"for r,f in RC))
Z={rc:i for i,rc in enumerate(RC)}
az=tuple((tuple((abs(r1-r2)+abs(f1-f2)for r2,f2 in RC))for r1,f1 in RC))
a0=tuple((abs(2*r-7)+abs(2*f-7)for r,f in RC))
aq,ar,at=([],[],[])
for _i,(_r,_f)in enumerate(RC):
 u,d=([],[])
 for dr,df in((1,-1),(1,1)):
  m,l=(Z.get((_r+dr,_f+df)),Z.get((_r+2*dr,_f+2*df)))
  if m is not None and l is not None:
   u.append((1<<m,l,1<<l))
 for dr,df in((-1,-1),(-1,1)):
  m,l=(Z.get((_r+dr,_f+df)),Z.get((_r+2*dr,_f+2*df)))
  if m is not None and l is not None:
   d.append((1<<m,l,1<<l))
 aq.append(tuple(u))
 ar.append(tuple(d))
 at.append(tuple(u+d))
a1,a2,a3=(tuple(aq),tuple(ar),tuple(at))
class au(Exception):
 pass
UP=((4,4294967295),(3,ME),(5,M1))
DN=((-4,4294967295),(-3,MO),(-5,M2))
a4=UP+DN
def jmk(a,b,c,d,e=None):
 if e is None:
  e=~(a|b)&X
 if d==0:
  k,l=(b&M1,b&M2)
  i=e>>4&b
  g=((e>>5&k)>>4|(i&M2)>>5|(i&M1)>>3|(e>>3&l)>>4)&a
  j=a&c
  if j:
   f=e<<4&b
   g|=((e<<5&l)<<4|(f&M1)<<5|(f&M2)<<3|(e<<3&k)<<4)&j
  return g
 k,l=(a&M1,a&M2)
 f=e<<4&a
 g=((e<<5&l)<<4|(f&M1)<<5|(f&M2)<<3|(e<<3&k)<<4)&b
 h=b&c
 if h:
  i=e>>4&a
  g|=((e>>5&k)>>4|(i&M2)>>5|(i&M1)>>3|(e>>3&l)>>4)&h
 return g
def hq(a,b,c,d,e=None):
 if e is None:
  e=~(a|b)&X
 if d==0:
  if(e>>4|e>>3&ME|e>>5&M1)&a:
   return True
  g=a&c
  if g and(e<<4|e<<3&MO|e<<5&M2)&g:
   return True
  return False
 if(e<<4|e<<3&MO|e<<5&M2)&b:
  return True
 f=b&c
 if f and(e>>4|e>>3&ME|e>>5&M1)&f:
  return True
 return False
def av(a,b,c,d,e,f,g,h,i,j,k,l,m):
 n=~(f|b)&X
 o=False
 for p,q,r in i[a]:
  if b&p and n&r:
   o=True
   w=b^p
   x=c&~p
   y=e+SQ[q]if l else''
   if not g and r&h:
    t=f|r
    v=(t,w,x|r,j<<5|q,d+2)if k==0 else(w,t,x|r,j<<5|q,d+2)
    m.append(v+(y,)if l else v)
   else:
    av(q,w,x,d+1,y,f,g,h,i,j,k,l,m)
 if not o and d:
  s=1<<a
  t=f|s
  u=c|s if g else c
  v=(t,b,u,j<<5|a,d)if k==0 else(b,t,u,j<<5|a,d)
  m.append(v+(e,)if l else v)
def gc(a,b,c,d,e,f=False):
 g=[]
 if d==0:
  n,o,p,q=(a,b,4026531840,a1)
 else:
  n,o,p,q=(b,a,15,a2)
 while e:
  h=e&-e
  e^=h
  i=h.bit_length()-1
  j=bool(c&h)
  k=n^h
  l=c^h if j else c
  m=a3 if j else q
  av(i,o,l,0,SQ[i]if f else'',k,j,p,m,i,d,f,g)
 return g
def gq(a,b,c,d,e=False,f=None):
 if f is None:
  f=~(a|b)&X
 g=[]
 if d==0:
  l,m,n,o=(a,b,4026531840,UP)
 else:
  l,m,n,o=(b,a,15,DN)
 h=l&c
 for i,j,k in((l^h,o,0),(h,a4,1)):
  if not i:
   continue
  for p,q in j:
   r=(f>>p if p>0 else f<<-p)&i&q
   while r:
    s=r&-r
    r^=s
    t=s.bit_length()-1
    u=t+p
    v=1<<u
    w=l^s|v
    if k:
     z,A=(c^s|v,0)
    elif v&n:
     z,A=(c|v,1)
    else:
     z,A=(c,0)
    x=t<<5|u
    y=(w,m,z,x,A)if d==0 else(m,w,z,x,A)
    g.append(y+(SQ[t]+SQ[u],)if e else y)
 return g
def ev(a,b,c,d,e,f=None):
 if f is None:
  f=~(a|b)&X
 g=a&c
 h=b&c
 i=a^g
 j=b^h
 k=i.bit_count()
 l=j.bit_count()
 m=g.bit_count()
 n=h.bit_count()
 o=k+l+m+n
 p=178 if o<=10 else 164
 q=(k-l)*100+(m-n)*p
 r=q+q*(24-o)//48
 r+=((a&ak).bit_count()-(b&ak).bit_count())*8
 r-=((g&Y).bit_count()-(h&Y).bit_count())*10
 r-=((i&Y).bit_count()-(j&Y).bit_count())*2
 r+=((i&268369920).bit_count()-(j&65520).bit_count())*8
 r+=((i&267386880).bit_count()-(j&4080).bit_count())*10
 r+=((i&251658240).bit_count()-(j&240).bit_count())*18
 r+=((i&65280).bit_count()-(j&16711680).bit_count())*4
 if i&251658240:
  r+=((f>>4|f>>3&ME)&i&251658240).bit_count()*(26 if d==0 else 16)
 if j&240:
  r-=((f<<4|f<<3&MO)&j&240).bit_count()*(26 if d==1 else 16)
 if l:
  r+=(i&15).bit_count()*6
  if i&al==al:
   r+=14
  if i&an==an:
   r+=8
 if k:
  r-=(j&4026531840).bit_count()*6
  if j&am==am:
   r-=14
  if j&ao==ao:
   r-=8
 if o<=10 and(q>=60 or q<=-60):
  if q>0 and g:
   r+=aw(g,b,h,m,l+n)
  elif q<0 and h:
   r-=aw(h,a,g,n,k+m)
 r+=5 if d==0 else-5
 if e>=24:
  r=r*(40-e)>>4
 return r if d==0 else-r
def aw(a,b,c,d,e):
 f=0
 g=a
 while g:
  j=g&-g
  g^=j
  k=az[j.bit_length()-1]
  i=b
  while i:
   l=i&-i
   i^=l
   f+=k[l.bit_length()-1]
 h=-(f*4//(d*e))
 i=b
 while i:
  l=i&-i
  i^=l
  h+=a0[l.bit_length()-1]*2
 return h-(c&DC).bit_count()*14
ad={}
aa=[0]*2048
ae=[0]*128
af=[0]*128
T=0
U=0
ab=0
ag=0
ah=0
ai=0
def a5(a):
 return a[4]+100 if a[3]==ab else a[4]
def a6(a):
 b=a[3]
 if b==ab:
  return 10000000
 if a[4]:
  return 500000
 if b==ag:
  return 200000
 if b==ah:
  return 190000
 return aa[ai|b]
def V(a,b,c,d,e,f,g,h,i,j):
 global T,ab,ag,ah,ai
 T+=1
 if T>=U:
  raise au
 if h>=40:
  return 0
 k=~(a|b)&X
 l=jmk(a,b,c,d,k)
 if e<=0 and(not l):
  if not hq(a,b,c,d,k):
   return-ap+i
  if j>=400:
   return 0
  return ev(a,b,c,d,h,k)
 m=f
 n=h<28
 o=0
 p=ad
 q=(a,b,c,d)
 if n:
  C=p.get(q)
  if C is not None:
   Q,I,H,o=C
   if Q>=e:
    if H>25000:
     H-=i
    elif H<-25000:
     H+=i
    if I==0:
     return H
    if I==1 and H>=g:
     return H
    if I==2 and H<=f:
     return H
 if l:
  D=gc(a,b,c,d,l)
  E=True
 else:
  D=gq(a,b,c,d,False,k)
  E=False
  if not D:
   return-ap+i
 if j>=400:
  return 0
 r=len(D)
 s=1 if r==1 and i<40 else 0
 t=e+s
 u=ae
 v=af
 w=aa
 if r>1:
  ab=o
  if E:
   D.sort(key=a5,reverse=True)
  else:
   ag=u[i]
   ah=v[i]
   ai=d<<10
   D.sort(key=a6,reverse=True)
 x=False
 if not E and(not s)and(t==1)and(f>-25000)and(g<25000)and(h<24)and((a|b).bit_count()>8):
  F=ev(a,b,c,d,h,k)
  if F+115<=f:
   x=True
 y=d^1
 z=0 if E else h+1
 A=-S
 B=D[0][3]
 for G,(J,K,L,M,N)in enumerate(D):
  if x and G>=2 and(not N):
   continue
  if G==0:
   O=-V(J,K,L,y,t-1,-g,-f,z,i+1,j+1)
  else:
   P=0
   if not E and(not N)and(not s)and(t>=3)and(G>=3):
    P=2 if t>=6 and G>=8 else 1
   O=-V(J,K,L,y,t-1-P,-f-1,-f,z,i+1,j+1)
   if O>f and P:
    O=-V(J,K,L,y,t-1,-f-1,-f,z,i+1,j+1)
   if f<O<g:
    O=-V(J,K,L,y,t-1,-g,-f,z,i+1,j+1)
  if O>A:
   A=O
   B=M
   if O>f:
    f=O
    if f>=g:
     if not E:
      if u[i]!=M:
       v[i]=u[i]
       u[i]=M
      R=d<<10|M
      w[R]+=t*t
     break
 if n:
  H=A
  if H>25000:
   H+=i
  elif H<-25000:
   H-=i
  I=2 if A<=m else 1 if A>=g else 0
  p[q]=(e,I,H,B)
 return A
class EG:
 def __init__(self):
  self.tt={}
  self.hist=[0]*2048
  self.k1=[0]*128
  self.k2=[0]*128
  self.nodes=0
  self.a7=0
  self.W=0
  self.aj=999
  self.ax=-1
 def a8(self,a):
  for b,c in((750,5),(1000,9),(1250,34),(1450,50)):
   if a<=b:
    return BN*c
  return BN*43
 def a9(self,a,b,c,d):
  e=self.W//max(14,32-(a>>1))
  if b<=6 and-80<c<80:
   e>>=1
  if d<=2:
   e=e*3>>2
  if self.W>500 and e>self.W:
   e=self.W
  return max(500,e)
 def choose_move(self,a,b,c,d):
  global ad,aa,ae,af,T,U
  self.nodes=0
  if d<=self.aj or c!=self.ax:
   self.W=self.a8(c)
  self.aj=d
  self.ax=c
  if len(b)==1:
   return b[0]
  if len(self.tt)>160000:
   self.tt.clear()
  self.k1=[0]*128
  self.k2=[0]*128
  v,w,x=a.split()
  e=f=g=0
  for y,z in enumerate(v):
   if z!='.':
    E=1<<y
    if z in'bB':
     e|=E
    else:
     f|=E
    if z.isupper():
     g|=E
  h=0 if w=='b'else 1
  i=int(x)
  j=jmk(e,f,g,h)
  k=bool(j)
  l=gc(e,f,g,h,j,True)if k else gq(e,f,g,h,True)
  m=set(b)
  l=[F for F in l if F[5]in m]
  if not l:
   return b[0]
  if len(l)==1:
   return l[0][5]
  if not self.hist:
   self.hist=[0]*2048
  ad=self.tt
  aa=self.hist
  ae=self.k1
  af=self.k2
  T=0
  n=(e|f).bit_count()
  o=((e&~g).bit_count()-(f&~g).bit_count())*100+((e&g).bit_count()-(f&g).bit_count())*(178 if n<=10 else 164)
  U=self.a7=self.a9(d,n,o,len(l))
  p=h^1
  q=0 if k else i+1
  r=l[0][5]
  s=0
  t=0
  for u in range(1,30):
   if u>1 and T*2>=U:
    break
   A=40 if u>=4 else S
   B=max(-S,s-A)
   C=min(S,s+A)
   D=None
   try:
    while True:
     H=0
     I=-S
     J=-S
     D=None
     K=B
     for y,(L,M,N,O,P,Q)in enumerate(l):
      if y==0:
       R=-V(L,M,N,p,u-1,-C,-K,q,1,d+1)
      else:
       R=-V(L,M,N,p,u-1,-K-1,-K,q,1,d+1)
       if K<R<C:
        R=-V(L,M,N,p,u-1,-C,-K,q,1,d+1)
      if R>I:
       if y>0:
        J=I
        D=Q
       I=R
       H=y
       if R>K:
        K=R
        if K>=C:
         break
      elif y>0 and R>J:
       J=R
     if I<=B and B>-S:
      B=-S
     elif I>=C and C<S:
      C=S
     else:
      break
    G=l[H][5]
    t=t+1 if u>1 and G==r else 1
    r=G
    s=I
    if H:
     l.insert(0,l.pop(H))
    if abs(s)>25000:
     break
    if u>=7 and t>=3 and(H==0)and(I-J>=150):
     if T*20>=U*7:
      break
     U=min(U,max(T+1,U*7//20))
   except au:
    if D is not None:
     r=D
    break
  self.nodes=T
  self.W=max(0,self.W-T)
  return r
def ba():
 import urllib.request
 bb=os.environ['MAKEFUN_ENV_URL']
 bc={'Content-Type':'application/json'}
 def ay(a,b):
  c=json.dumps(b).encode()
  for d in range(2):
   try:
    e=urllib.request.Request(bb+a,data=c,headers=bc)
    with urllib.request.urlopen(e,timeout=60)as f:
     return json.loads(f.read())
   except Exception:
    pass
  raise SystemExit
 ac=EG()
 while True:
  st=ay('/game',{})
  if st.get('status')=='done':
   break
  ac.tt.clear()
  ac.hist[:]=[0]*2048
  ac.aj=999
  bd=st['game']
  be=st.get('opponent_rating',1200)
  while st.get('status')=='your_move':
   mv=ac.choose_move(st['position'],st['legal_moves'],be,st.get('plies',0))
   st=ay('/move',{'game':bd,'move':mv})
if __name__=='__main__':
 ba()
