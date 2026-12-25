"""Per-swing outcome and racket path (needs tools/simulate.py): python tools/contact.py <seed> <单打|双打> <难度> <视角>

Prints misses, score and how far racket head and wrist move per frame. Env: N = frames (7000), V=1 lists the worst swings."""
import sys,os,random,time
seed,mode,diff,view=sys.argv[1:5]; root=sys.argv[5] if len(sys.argv)>5 else '.'
N=int(os.environ.get('N','7000')); V=os.environ.get('V')
sys.argv=['x','--seed',seed,'--mode',mode,'--diff',diff,'--view',view,'--frames','1']
os.chdir(root)
src=open('tools/simulate.py',encoding='utf-8').read().split('for _ in range(args.frames):')[0]
src=src.replace('os.path.dirname(os.path.dirname(os.path.abspath(__file__)))','"."')
exec(compile(src,'sim','exec'))
from collections import defaultdict
Hx=defaultdict(list); swings=defaultdict(Counter); miss=[]; live={}
def pct(v,q): v=sorted(v); return v[min(len(v)-1,int(len(v)*q))] if v else 0
jump={'con':[], 'oth':[], 'wcon':[],'woth':[]}; hist=defaultdict(list); hits=[]; worst=[]
for f in range(N):
    pre={a.key:(dict(a.pending) if a.pending else None) for a in g.athletes}
    shp=Vec3(g.shuttle.pos); sid=g.shot_id; lastshot=g.last_shot
    struck.clear(); g.taskMgr.step()
    st={a.key for a,_ in struck}
    for a in g.athletes:
        r=a.char.root; sw=a.char.sweet.getPos(r); wr=a.char.wr['R'].getPos(r)
        hist[a.key].append((f,sw,wr,a.char.clip and a.char.clip.name,a.key in st,a.char.clip_t))
        p=pre[a.key]
        if p and not p.get('air') and a.pending is None and a.key not in st and a.intent is None and g.state=='rally' and a.dive is None:
            miss.append((f,a.key,g.last_shot if g.shuttle.last!=a.team else '-',p['kind'],p['clip'],round(p.get('total',0),2),'z%.2f d%.2f'%(shp.z,(shp.xy-a.pos.xy).length()), 'inc' if g.shuttle.last!=a.team else 'gone'))
    if g.state=='end': break
for k,h in hist.items():
    con=set()
    for i,x in enumerate(h):
        if x[4]: con.update(range(i-7,i+7))
    for i in range(1,len(h)):
        d=(h[i][1]-h[i-1][1]).length(); w=(h[i][2]-h[i-1][2]).length()
        if h[i][3] in ('cheer','sad'): continue
        if i in con: jump['con'].append(d); jump['wcon'].append(w); worst.append((d,w,k,h[i][3],h[i-1][3],round(h[i][5],3),h[i][0]))
        elif h[i][3]: jump['oth'].append(d); jump['woth'].append(w)
n=sum(played.values())
print(seed,mode,diff,view,'hits',n,'misses',len(miss),'score',g.match.score,'rally mean %.1f'%(st_mean:=sum(rallies)/max(1,len(rallies))))
print('  points',{"%s %s" % k: n for k, n in sorted(reasons.items())})
for a,b in (('con','head near contact'),('oth','head other clip'),('wcon','wrist near contact'),('woth','wrist other clip')):
    v=jump[a]; print('  %-20s p50 %.3f p90 %.3f p99 %.3f max %.3f'%(b,pct(v,.5),pct(v,.9),pct(v,.99),max(v or [0])))
if V:
    for w in sorted(worst,reverse=True)[:8]: print('   ',*('%.2f'%x if isinstance(x,float) else x for x in w))
    print('   wrist'); 
    for w in sorted(worst,key=lambda x:-x[1])[:8]: print('   ',*('%.2f'%x if isinstance(x,float) else x for x in w))
    for m in miss: print('   miss',*m)
