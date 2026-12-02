import http.client
import json
import os
import urllib.parse
ALL=0xFFFFFFFF
M1=0x00707070
M2=0x0E0E0E00
ME=0x0E0E0E0E
MO=0x70707070
CTR=0x00066000
ECTR=0x00666600
EDGE=0x81818181
DC=0x11000088
BB=0x0000000A
WB=0x50000000
BO=0x00000026
WO=0x64000000
INF=40000
MATE=30000
BN=24000
RC=tuple(((i>>2),((i&3)<<1)|((i>>2)&1))for i in range(32))
SQ=tuple(f"{'abcdefgh'[f]}{r+1}"for r,f in RC)
POS={rc:i for i,rc in enumerate(RC)}
DS=tuple(tuple(abs(r1-r2)+abs(f1-f2)for r2,f2 in RC)for r1,f1 in RC)
CD=tuple(abs(2*r-7)+abs(2*f-7)for r,f in RC)
_ju,_jd,_jk=[],[],[]
for _i,(_r,_f)in enumerate(RC):
    u,d=[],[]
    for dr,df in((1,-1),(1,1)):
        m,l=POS.get((_r+dr,_f+df)),POS.get((_r+2*dr,_f+2*df))
        if m is not None and l is not None:
            u.append((1<<m,l,1<<l))
    for dr,df in((-1,-1),(-1,1)):
        m,l=POS.get((_r+dr,_f+df)),POS.get((_r+2*dr,_f+2*df))
        if m is not None and l is not None:
            d.append((1<<m,l,1<<l))
    _ju.append(tuple(u))
    _jd.append(tuple(d))
    _jk.append(tuple(u+d))
JU,JD,JK=tuple(_ju),tuple(_jd),tuple(_jk)
class _Stop(Exception):
    pass
def jm(b,w,k,stm):
    ep=~(b|w)&ALL
    if stm==0:
        m1,m2=w&M1,w&M2
        t4=(ep>>4)&w
        j=((((ep>>5)&m1)>>4)|((t4&M2)>>5)|((t4&M1)>>3)|(((ep>>3)&m2)>>4))&b
        bk=b&k
        if bk:
            u4=(ep<<4)&w
            j|=((((ep<<5)&m2)<<4)|((u4&M1)<<5)|((u4&M2)<<3)|(((ep<<3)&m1)<<4))&bk
        return j
    m1,m2=b&M1,b&M2
    u4=(ep<<4)&b
    j=((((ep<<5)&m2)<<4)|((u4&M1)<<5)|((u4&M2)<<3)|(((ep<<3)&m1)<<4))&w
    wk=w&k
    if wk:
        t4=(ep>>4)&b
        j|=((((ep>>5)&m1)>>4)|((t4&M2)>>5)|((t4&M1)>>3)|(((ep>>3)&m2)>>4))&wk
    return j
def hq(b,w,k,stm):
    ep=~(b|w)&ALL
    if stm==0:
        if((ep>>4)&b)|((ep>>3)&b&ME)|((ep>>5)&b&M1):
            return True
        bk=b&k
        return bool(bk and(((ep<<4)&bk)|((ep<<3)&bk&MO)|((ep<<5)&bk&M2)))
    if((ep<<4)&w)|((ep<<3)&w&MO)|((ep<<5)&w&M2):
        return True
    wk=w&k
    return bool(wk and(((ep>>4)&wk)|((ep>>3)&wk&ME)|((ep>>5)&wk&M1)))
def gc(b,w,k,stm,jmask,ws=False):
    out=[]
    if stm==0:
        my,op,pm,mtbl=b,w,0xF0000000,JU
    else:
        my,op,pm,mtbl=w,b,0x0000000F,JD
    while jmask:
        sb=jmask&-jmask
        jmask^=sb
        sq=sb.bit_length()-1
        ik=bool(k&sb)
        mb=my^sb
        kb=(k^sb)if ik else k
        tbl=JK if ik else mtbl
        def dfs(s,cop,ck,cnt,path):
            ep=~(mb|cop)&ALL
            found=False
            for mb,lsq,lb in tbl[s]:
                if(cop&mb)and(ep&lb):
                    found=True
                    nop=cop^mb
                    nk=ck&~mb
                    npath=(path+SQ[lsq])if ws else""
                    if not ik and(lb&pm):
                        nmy=mb|lb
                        nk2=nk|lb
                        code=(sq<<5)|lsq
                        if stm==0:
                            out.append((nmy,nop,nk2,code,cnt+2,npath)if ws else(nmy,nop,nk2,code,cnt+2))
                        else:
                            out.append((nop,nmy,nk2,code,cnt+2,npath)if ws else(nop,nmy,nk2,code,cnt+2))
                    else:
                        dfs(lsq,nop,nk,cnt+1,npath)
            if not found and cnt:
                eb=1<<s
                nmy=mb|eb
                nk2=(ck|eb)if ik else ck
                code=(sq<<5)|s
                if stm==0:
                    out.append((nmy,cop,nk2,code,cnt,path)if ws else(nmy,cop,nk2,code,cnt))
                else:
                    out.append((cop,nmy,nk2,code,cnt,path)if ws else(cop,nmy,nk2,code,cnt))
        dfs(sq,op,kb,0,SQ[sq]if ws else"")
    return out
UP=((4,0xFFFFFFFF),(3,ME),(5,M1))
DN=((-4,0xFFFFFFFF),(-3,MO),(-5,M2))
def gq(b,w,k,stm,ws=False):
    ep=~(b|w)&ALL
    out=[]
    if stm==0:
        my,op,pm,fw=b,w,0xF0000000,UP
    else:
        my,op,pm,fw=w,b,0x0000000F,DN
    mk=my&k
    for pc,dr,ik2 in((my^mk,fw,0),(mk,UP+DN,1)):
        if not pc:
            continue
        for d,mask in dr:
            sr=(((ep>>d)if d>0 else(ep<<-d))&pc)&mask
            while sr:
                sb=sr&-sr
                sr^=sb
                sq=sb.bit_length()-1
                to=sq+d
                tb=1<<to
                nmy=(my^sb)|tb
                if ik2:
                    nk,pr=(k^sb)|tb,0
                elif tb&pm:
                    nk,pr=k|tb,1
                else:
                    nk,pr=k,0
                code=(sq<<5)|to
                if stm==0:
                    out.append((nmy,op,nk,code,pr,SQ[sq]+SQ[to])if ws else(nmy,op,nk,code,pr))
                else:
                    out.append((op,nmy,nk,code,pr,SQ[sq]+SQ[to])if ws else(op,nmy,nk,code,pr))
    return out
def ev(b,w,k,stm,nc):
    bk=b&k
    wk=w&k
    bm=b^bk
    wm=w^wk
    nbm=bm.bit_count()
    nwm=wm.bit_count()
    nbk=bk.bit_count()
    nwk=wk.bit_count()
    tot=nbm+nwm+nbk+nwk
    kv=178 if tot<=10 else 164
    mat=(nbm-nwm)*100+(nbk-nwk)*kv
    sc=mat+(mat*(24-tot))//48
    sc+=((b&CTR).bit_count()-(w&CTR).bit_count())*8
    sc+=((b&ECTR).bit_count()-(w&ECTR).bit_count())*4
    sc-=((bk&EDGE).bit_count()-(wk&EDGE).bit_count())*10
    sc-=((bm&EDGE).bit_count()-(wm&EDGE).bit_count())*2
    sc+=((bm&0x0FFF0000).bit_count()-(wm&0x0000FFF0).bit_count())*8
    sc+=((bm&0x0FF00000).bit_count()-(wm&0x00000FF0).bit_count())*10
    sc+=((bm&0x0F000000).bit_count()-(wm&0x000000F0).bit_count())*18
    sc+=((bm&0x0000FF00).bit_count()-(wm&0x00FF0000).bit_count())*4
    ep=~(b|w)&ALL
    if bm&0x0F000000:
        br=(((ep>>4)|((ep>>3)&ME))&bm&0x0F000000).bit_count()
        sc+=br*(26 if stm==0 else 16)
    if wm&0x000000F0:
        wr=(((ep<<4)|((ep<<3)&MO))&wm&0x000000F0).bit_count()
        sc-=wr*(26 if stm==1 else 16)
    if nwm:
        sc+=(bm&0x0000000F).bit_count()*6
        if(bm&BB)==BB:
            sc+=14
        if(bm&BO)==BO:
            sc+=8
    if nbm:
        sc-=(wm&0xF0000000).bit_count()*6
        if(wm&WB)==WB:
            sc-=14
        if(wm&WO)==WO:
            sc-=8
    if tot<=10 and(mat>=60 or mat<=-60):
        if mat>0 and bk:
            sc+=mp(bk,w,wk,nbk,nwm+nwk)
        elif mat<0 and wk:
            sc-=mp(wk,b,bk,nwk,nbm+nbk)
    sc+=5 if stm==0 else-5
    if nc>=24:
        sc=(sc*(40-nc))>>4
    return sc if stm==0 else-sc
def mp(myk,opa,opk,nmk,nop):
    dsum=0
    x=myk
    while x:
        lb=x&-x
        x^=lb
        drow=DS[lb.bit_length()-1]
        ty=opa
        while ty:
            eb=ty&-ty
            ty^=eb
            dsum+=drow[eb.bit_length()-1]
    sc=-((dsum*4)//(nmk*nop))
    ty=opa
    while ty:
        eb=ty&-ty
        ty^=eb
        sc+=CD[eb.bit_length()-1]*2
    return sc-(opk&DC).bit_count()*14
class EG:
    def __init__(self):
        self.tt={}
        self.hist={}
        self.k1=[0]*64
        self.k2=[0]*64
        self.nodes=0
        self.limit=0
    def ab(self,b,w,k,stm,depth,alpha,beta,nc,ply,tply):
        self.nodes+=1
        if self.nodes>=self.limit:
            raise _Stop
        if nc>=40:
            return 0
        jm=jm(b,w,k,stm)
        if depth<=0 and not jm:
            if not hq(b,w,k,stm):
                return-MATE+ply
            if tply>=400:
                return 0
            return ev(b,w,k,stm,nc)
        oa=alpha
        ut=nc<28
        tm=0
        key=(((b<<32)|w)<<33)|(k<<1)|stm
        if ut:
            ent=self.tt.get(key)
            if ent is not None:
                td,tf,ts,tm=ent
                if td>=depth:
                    if ts>25000:
                        ts-=ply
                    elif ts<-25000:
                        ts+=ply
                    if tf==0:
                        return ts
                    if tf==1 and ts>=beta:
                        return ts
                    if tf==2 and ts<=alpha:
                        return ts
        if jm:
            moves=gc(b,w,k,stm,jm)
            ic=True
        else:
            moves=gq(b,w,k,stm)
            ic=False
            if not moves:
                return-MATE+ply
        if tply>=400:
            return 0
        nmv=len(moves)
        ext=1 if(nmv==1 and ply<40)else 0
        nd=depth+ext
        if nmv>1:
            if ic:
                moves.sort(key=lambda m:(m[3]==tm,m[4]),reverse=True)
            else:
                ka=self.k1[ply]if ply<64 else 0
                kb=self.k2[ply]if ply<64 else 0
                hist=self.hist
                def mkey(m):
                    c=m[3]
                    if c==tm:
                        return 10000000
                    if m[4]:
                        return 500000
                    if c==ka:
                        return 200000
                    if c==kb:
                        return 190000
                    return hist.get((stm<<10)|c,0)
                moves.sort(key=mkey,reverse=True)
        fut=False
        se=0
        if not ic and not ext and nd==1 and alpha>-25000 and beta<25000 and nc<24 and(b|w).bit_count()>8:
            se=ev(b,w,k,stm,nc)
            if se+115<=alpha:
                fut=True
        nt=stm^1
        nn=0 if ic else(nc+1)
        bsc=-INF
        bc=moves[0][3]
        for i,(nb,nw,nk,code,pr)in enumerate(moves):
            if fut and i>=2 and not pr:
                continue
            if i==0:
                sc=-self.ab(nb,nw,nk,nt,nd-1,-beta,-alpha,nn,ply+1,tply+1)
            else:
                r=0
                if not ic and not pr and not ext and nd>=3 and i>=3:
                    r=2 if(nd>=6 and i>=8)else 1
                sc=-self.ab(nb,nw,nk,nt,nd-1-r,-alpha-1,-alpha,nn,ply+1,tply+1)
                if sc>alpha and r:
                    sc=-self.ab(nb,nw,nk,nt,nd-1,-alpha-1,-alpha,nn,ply+1,tply+1)
                if alpha<sc<beta:
                    sc=-self.ab(nb,nw,nk,nt,nd-1,-beta,-alpha,nn,ply+1,tply+1)
            if sc>bsc:
                bsc=sc
                bc=code
                if sc>alpha:
                    alpha=sc
                    if alpha>=beta:
                        if not ic:
                            if ply<64 and self.k1[ply]!=code:
                                self.k2[ply]=self.k1[ply]
                                self.k1[ply]=code
                            hk=(stm<<10)|code
                            self.hist[hk]=self.hist.get(hk,0)+nd*nd
                        break
        if ut:
            ts=bsc
            if ts>25000:
                ts+=ply
            elif ts<-25000:
                ts-=ply
            tf=2 if bsc<=oa else(1 if bsc>=beta else 0)
            self.tt[key]=(depth,tf,ts,bc)
        return bsc
    def bg(self,or_,plies,pc,n_legal):
        if or_<750:
            base=BN//14
        elif or_<1000:
            base=BN//6
        elif or_<1200:
            base=BN//3
        elif or_<1320:
            base=(BN*4)//5
        else:
            base=BN
        if plies<10:
            base=(base*3)//4
        elif plies<70 and pc>=10:
            base=(base*11)//10
        elif pc<=6:
            base=(base*4)//5
        if n_legal<=2:
            base=(base*3)//4
        return max(1000,base)
    def cm(self,ps,lm,or_,plies):
        if len(lm)==1:
            return lm[0]
        if len(self.tt)>160000:
            self.tt.clear()
        if len(self.hist)>4096:
            self.hist.clear()
        self.k1=[0]*64
        self.k2=[0]*64
        bs,ss,ns=ps.split()
        b=w=k=0
        for i,ch in enumerate(bs):
            if ch=="b":
                b|=1<<i
            elif ch=="B":
                bit=1<<i
                b|=bit
                k|=bit
            elif ch=="w":
                w|=1<<i
            elif ch=="W":
                bit=1<<i
                w|=bit
                k|=bit
        stm=0 if ss=="b"else 1
        nc=int(ns)
        jm=jm(b,w,k,stm)
        ic=bool(jm)
        rmoves=gc(b,w,k,stm,jm,True)if ic else gq(b,w,k,stm,True)
        ls=set(lm)
        rmoves=[m for m in rmoves if m[5]in ls]
        if not rmoves:
            return lm[0]
        if len(rmoves)==1:
            return rmoves[0][5]
        self.nodes=0
        self.limit=self.bg(or_,plies,(b|w).bit_count(),len(rmoves))
        nt=stm^1
        nn=0 if ic else(nc+1)
        bmv=rmoves[0][5]
        psc=0
        for depth in range(1,30):
            win=40 if depth>=4 else INF
            alpha=max(-INF,psc-win)
            beta=min(INF,psc+win)
            try:
                while True:
                    cbi=0
                    cbs=-INF
                    a=alpha
                    for i,(nb,nw,nk,code,pr,mstr)in enumerate(rmoves):
                        if i==0:
                            sc=-self.ab(nb,nw,nk,nt,depth-1,-beta,-a,nn,1,plies+1)
                        else:
                            sc=-self.ab(nb,nw,nk,nt,depth-1,-a-1,-a,nn,1,plies+1)
                            if a<sc<beta:
                                sc=-self.ab(nb,nw,nk,nt,depth-1,-beta,-a,nn,1,plies+1)
                        if sc>cbs:
                            cbs=sc
                            cbi=i
                            if sc>a:
                                a=sc
                                if a>=beta:
                                    break
                    if cbs<=alpha and alpha>-INF:
                        alpha=-INF
                    elif cbs>=beta and beta<INF:
                        beta=INF
                    else:
                        break
                bmv=rmoves[cbi][5]
                psc=cbs
                if cbi:
                    rmoves.insert(0,rmoves.pop(cbi))
                if abs(psc)>25000:
                    break
            except _Stop:
                break
        return bmv
def main():
    u=urllib.parse.urlsplit(os.environ["MAKEFUN_ENV_URL"])
    base=u.path.rstrip("/")
    cls=http.client.HTTPSConnection if u.scheme=="https"else http.client.HTTPConnection
    port=u.port or(443 if u.scheme=="https"else 80)
    conn=cls(u.hostname,port,timeout=60)
    hdrs={"Content-Type":"application/json","Connection":"keep-alive"}
    def post(path,payload):
        nonlocal conn
        body=json.dumps(payload)
        for _ in range(2):
            try:
                conn.request("POST",base+path,body,hdrs)
                resp=conn.getresponse()
                data=resp.read()
                if resp.status<400:
                    return json.loads(data)
                raise RuntimeError(f"HTTP {resp.status}: {data[:200]}")
            except(OSError,http.client.HTTPException):
                try:
                    conn.close()
                except Exception:
                    pass
                conn=cls(u.hostname,port,timeout=60)
        raise RuntimeError("env unreachable")
    eng=EG()
    while True:
        st=post("/game",{})
        if st.get("status")=="done":
            break
        eng.tt.clear()
        eng.hist.clear()
        gid=st["game"]
        opp=st.get("opponent_rating",1200)
        while st.get("status")=="your_move":
            mv=eng.cm(st["position"],st["legal_moves"],opp,st.get("plies",0))
            st=post("/move",{"game":gid,"move":mv})
if __name__=="__main__":
    main()