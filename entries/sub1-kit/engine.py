import json,os
ZZ=4294967295
E1=7368816
E2=235802112
EE=235802126
EO=1886417008
CT=417792
DG=2172748161
CN=285212808
G1=10
G2=1342177280
G3=38
G4=1677721600
IN=40000
MS=30000
ND=24000
CR=tuple(((i>>2,(i&3)<<1|i>>2&1)for i in range(32)))
NM=tuple((f"{'abcdefgh'[f]}{r+1}"for r,f in CR))
ZI={rc:i for i,rc in enumerate(CR)}
MD=tuple((tuple((abs(r1-r2)+abs(f1-f2)for r2,f2 in CR))for r1,f1 in CR))
CD=tuple((abs(2*r-7)+abs(2*f-7)for r,f in CR))
TU,TD,TA=([],[],[])
for _i,(_r,_f)in enumerate(CR):
 u,d=([],[])
 for dr,df in((1,-1),(1,1)):
  m,l=(ZI.get((_r+dr,_f+df)),ZI.get((_r+2*dr,_f+2*df)))
  if m is not None and l is not None:
   u.append((1<<m,l,1<<l))
 for dr,df in((-1,-1),(-1,1)):
  m,l=(ZI.get((_r+dr,_f+df)),ZI.get((_r+2*dr,_f+2*df)))
  if m is not None and l is not None:
   d.append((1<<m,l,1<<l))
 TU.append(tuple(u))
 TD.append(tuple(d))
 TA.append(tuple(u+d))
JU,JD,JA=(tuple(TU),tuple(TD),tuple(TA))
class TO(Exception):
 pass
MU=((4,4294967295),(3,EE),(5,E1))
MW=((-4,4294967295),(-3,EO),(-5,E2))
MA=MU+MW
def jm(a,b,c,d,e=None):
 if e is None:
  e=~(a|b)&ZZ
 if d==0:
  k,l=(b&E1,b&E2)
  i=e>>4&b
  g=((e>>5&k)>>4|(i&E2)>>5|(i&E1)>>3|(e>>3&l)>>4)&a
  j=a&c
  if j:
   f=e<<4&b
   g|=((e<<5&l)<<4|(f&E1)<<5|(f&E2)<<3|(e<<3&k)<<4)&j
  return g
 k,l=(a&E1,a&E2)
 f=e<<4&a
 g=((e<<5&l)<<4|(f&E1)<<5|(f&E2)<<3|(e<<3&k)<<4)&b
 h=b&c
 if h:
  i=e>>4&a
  g|=((e>>5&k)>>4|(i&E2)>>5|(i&E1)>>3|(e>>3&l)>>4)&h
 return g
def qm(a,b,c,d,e=None):
 if e is None:
  e=~(a|b)&ZZ
 if d==0:
  if(e>>4|e>>3&EE|e>>5&E1)&a:
   return True
  g=a&c
  if g and(e<<4|e<<3&EO|e<<5&E2)&g:
   return True
  return False
 if(e<<4|e<<3&EO|e<<5&E2)&b:
  return True
 f=b&c
 if f and(e>>4|e>>3&EE|e>>5&E1)&f:
  return True
 return False
def cx(a,b,c,d,e,f,g,h,i,j,k,l,m):
 n=~(f|b)&ZZ
 o=False
 for p,q,r in i[a]:
  if b&p and n&r:
   o=True
   w=b^p
   x=c&~p
   y=e+NM[q]if l else''
   if not g and r&h:
    t=f|r
    v=(t,w,x|r,j<<5|q,d+2)if k==0 else(w,t,x|r,j<<5|q,d+2)
    m.append(v+(y,)if l else v)
   else:
    cx(q,w,x,d+1,y,f,g,h,i,j,k,l,m)
 if not o and d:
  s=1<<a
  t=f|s
  u=c|s if g else c
  v=(t,b,u,j<<5|a,d)if k==0 else(b,t,u,j<<5|a,d)
  m.append(v+(e,)if l else v)
def cg(a,b,c,d,e,f=False):
 g=[]
 if d==0:
  n,o,p,q=(a,b,4026531840,JU)
 else:
  n,o,p,q=(b,a,15,JD)
 while e:
  h=e&-e
  e^=h
  i=h.bit_length()-1
  j=bool(c&h)
  k=n^h
  l=c^h if j else c
  m=JA if j else q
  cx(i,o,l,0,NM[i]if f else'',k,j,p,m,i,d,f,g)
 return g
def qg(a,b,c,d,e=False,f=None):
 if f is None:
  f=~(a|b)&ZZ
 g=[]
 if d==0:
  l,m,n,o=(a,b,4026531840,MU)
 else:
  l,m,n,o=(b,a,15,MW)
 h=l&c
 for i,j,k in((l^h,o,0),(h,MA,1)):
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
    g.append(y+(NM[t]+NM[u],)if e else y)
 return g
def sc(a,b,c,d,e,f=None):
 if f is None:
  f=~(a|b)&ZZ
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
 r+=((a&CT).bit_count()-(b&CT).bit_count())*8
 r-=((g&DG).bit_count()-(h&DG).bit_count())*10
 r-=((i&DG).bit_count()-(j&DG).bit_count())*2
 r+=((i&268369920).bit_count()-(j&65520).bit_count())*8
 r+=((i&267386880).bit_count()-(j&4080).bit_count())*10
 r+=((i&251658240).bit_count()-(j&240).bit_count())*18
 r+=((i&65280).bit_count()-(j&16711680).bit_count())*4
 if i&251658240:
  r+=((f>>4|f>>3&EE)&i&251658240).bit_count()*(26 if d==0 else 16)
 if j&240:
  r-=((f<<4|f<<3&EO)&j&240).bit_count()*(26 if d==1 else 16)
 if l:
  r+=(i&15).bit_count()*6
  if i&G1==G1:
   r+=14
  if i&G3==G3:
   r+=8
 if k:
  r-=(j&4026531840).bit_count()*6
  if j&G2==G2:
   r-=14
  if j&G4==G4:
   r-=8
 if o<=10 and(q>=60 or q<=-60):
  if q>0 and g:
   r+=kd(g,b,h,m,l+n)
  elif q<0 and h:
   r-=kd(h,a,g,n,k+m)
 r+=5 if d==0 else-5
 if e>=24:
  r=r*(40-e)>>4
 return r if d==0 else-r
def kd(a,b,c,d,e):
 f=0
 g=a
 while g:
  j=g&-g
  g^=j
  k=MD[j.bit_length()-1]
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
  h+=CD[l.bit_length()-1]*2
 return h-(c&CN).bit_count()*14
TT={}
HI=[0]*2048
K1=[0]*128
K2=[0]*128
NN=0
NB=0
TM=0
KM1=0
KM2=0
HS=0
def k1f(a):
 return a[4]+100 if a[3]==TM else a[4]
def k2f(a):
 b=a[3]
 if b==TM:
  return 10000000
 if a[4]:
  return 500000
 if b==KM1:
  return 200000
 if b==KM2:
  return 190000
 return HI[HS|b]
def AB(a,b,c,d,e,f,g,h,i,j):
 global NN,NB,TM,KM1,KM2,HS
 NN+=1
 if NN>=NB:
  raise TO
 if h>=40:
  return 0
 k=~(a|b)&ZZ
 l=jm(a,b,c,d,k)
 if e<=0 and(not l):
  if not qm(a,b,c,d,k):
   return-MS+i
  if j>=400:
   return 0
  return sc(a,b,c,d,h,k)
 m=f
 n=h<28
 o=0
 p=TT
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
  D=cg(a,b,c,d,l)
  E=True
 else:
  D=qg(a,b,c,d,False,k)
  E=False
  if not D:
   return-MS+i
 if j>=400:
  return 0
 r=len(D)
 s=1 if r==1 and i<40 else 0
 t=e+s
 u=K1
 v=K2
 w=HI
 if r>1:
  TM=o
  if E:
   D.sort(key=k1f,reverse=True)
  else:
   KM1=u[i]
   KM2=v[i]
   HS=d<<10
   D.sort(key=k2f,reverse=True)
 x=False
 if not E and(not s)and(t==1)and(f>-25000)and(g<25000)and(h<24)and((a|b).bit_count()>8):
  F=sc(a,b,c,d,h,k)
  if F+115<=f:
   x=True
 y=d^1
 z=0 if E else h+1
 A=-IN
 B=D[0][3]
 for G,(J,K,L,M,N)in enumerate(D):
  if x and G>=2 and(not N):
   continue
  if G==0:
   O=-AB(J,K,L,y,t-1,-g,-f,z,i+1,j+1)
  else:
   P=0
   if not E and(not N)and(not s)and(t>=3)and(G>=3):
    P=2 if t>=6 and G>=8 else 1
   O=-AB(J,K,L,y,t-1-P,-f-1,-f,z,i+1,j+1)
   if O>f and P:
    O=-AB(J,K,L,y,t-1,-f-1,-f,z,i+1,j+1)
   if f<O<g:
    O=-AB(J,K,L,y,t-1,-g,-f,z,i+1,j+1)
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
class Eng:
 def __init__(self):
  self.tt={}
  self.hist=[0]*2048
  self.ka=[0]*128
  self.kb=[0]*128
  self.nodes=0
  self.cb=0
  self.left=0
  self.lp=999
  self.lo=-1
 def bank(self,a):
  for b,c in((750,5),(1000,9),(1250,34),(1450,50)):
   if a<=b:
    return ND*c
  return ND*43
 def alloc(self,a,b,c,d):
  e=self.left//max(14,32-(a>>1))
  if b<=6 and-80<c<80:
   e>>=1
  if d<=2:
   e=e*3>>2
  if self.left>500 and e>self.left:
   e=self.left
  return max(500,e)
 def choose_move(self,a,b,c,d):
  global TT,HI,K1,K2,NN,NB
  self.nodes=0
  if d<=self.lp or c!=self.lo:
   self.left=self.bank(c)
  self.lp=d
  self.lo=c
  if len(b)==1:
   return b[0]
  if len(self.tt)>160000:
   self.tt.clear()
  self.ka=[0]*128
  self.kb=[0]*128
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
  j=jm(e,f,g,h)
  k=bool(j)
  l=cg(e,f,g,h,j,True)if k else qg(e,f,g,h,True)
  m=set(b)
  l=[F for F in l if F[5]in m]
  if not l:
   return b[0]
  if len(l)==1:
   return l[0][5]
  if not self.hist:
   self.hist=[0]*2048
  TT=self.tt
  HI=self.hist
  K1=self.ka
  K2=self.kb
  NN=0
  n=(e|f).bit_count()
  o=((e&~g).bit_count()-(f&~g).bit_count())*100+((e&g).bit_count()-(f&g).bit_count())*(178 if n<=10 else 164)
  NB=self.cb=self.alloc(d,n,o,len(l))
  p=h^1
  q=0 if k else i+1
  r=l[0][5]
  s=0
  t=0
  for u in range(1,30):
   if u>1 and NN*2>=NB:
    break
   A=40 if u>=4 else IN
   B=max(-IN,s-A)
   C=min(IN,s+A)
   D=None
   try:
    while True:
     H=0
     I=-IN
     J=-IN
     D=None
     K=B
     for y,(L,M,N,O,P,Q)in enumerate(l):
      if y==0:
       R=-AB(L,M,N,p,u-1,-C,-K,q,1,d+1)
      else:
       R=-AB(L,M,N,p,u-1,-K-1,-K,q,1,d+1)
       if K<R<C:
        R=-AB(L,M,N,p,u-1,-C,-K,q,1,d+1)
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
     if I<=B and B>-IN:
      B=-IN
     elif I>=C and C<IN:
      C=IN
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
     if NN*20>=NB*7:
      break
     NB=min(NB,max(NN+1,NB*7//20))
   except TO:
    if D is not None:
     r=D
    break
  self.nodes=NN
  self.left=max(0,self.left-NN)
  return r
def main():
 import urllib.request
 url=os.environ['MAKEFUN_ENV_URL']
 hdr={'Content-Type':'application/json'}
 def rq(a,b):
  c=json.dumps(b).encode()
  for d in range(2):
   try:
    e=urllib.request.Request(url+a,data=c,headers=hdr)
    with urllib.request.urlopen(e,timeout=60)as f:
     return json.loads(f.read())
   except Exception:
    pass
  raise SystemExit
 eng=Eng()
 while True:
  st=rq('/game',{})
  if st.get('status')=='done':
   break
  eng.tt.clear()
  eng.hist[:]=[0]*2048
  eng.lp=999
  gid=st['game']
  opp=st.get('opponent_rating',1200)
  while st.get('status')=='your_move':
   mv=eng.choose_move(st['position'],st['legal_moves'],opp,st.get('plies',0))
   st=rq('/move',{'game':gid,'move':mv})
if __name__=='__main__':
 main()
