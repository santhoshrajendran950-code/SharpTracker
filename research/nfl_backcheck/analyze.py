import os; HERE=os.path.dirname(os.path.abspath(__file__))
import json,random,collections,statistics as st
R=json.load(open(os.path.join(HERE,'graded.json')))
def roi(rs,k='pl'): rs=[r for r in rs if k in r]; return 100*sum(r[k] for r in rs)/len(rs) if rs else float('nan')
def ci(rs,k='pl',B=2000):
    rs=[r for r in rs if k in r]
    g=collections.defaultdict(list)
    for r in rs: g[r['slug']].append(r)
    ks=list(g); 
    if len(ks)<3: return (float('nan'),)*2
    random.seed(7); o=[]
    for _ in range(B):
        s=[x for kk in random.choices(ks,k=len(ks)) for x in g[kk]]; o.append(roi(s,k))
    o.sort(); return o[int(.05*B)],o[int(.95*B)]
def line(name,rs):
    if not rs: return f'| {name} | 0 |'
    w=sum(r['won'] for r in rs); lo,hi=ci(rs); f=[r for r in rs if 'fpl' in r]; c=[r['clv_close'] for r in rs if 'clv_close' in r]
    return f"| {name} | {len(rs)} / {len({r['slug'] for r in rs})} | {w}-{len(rs)-w} | {roi(rs):+.1f}% [{lo:+.0f}, {hi:+.0f}] | {roi(f,'fpl'):+.1f}% ({len(f)}) | {(st.mean(c) if c else float('nan')):+.2f} ({len(c)}) |"
H='| cut | pos / games | W-L | ROI @ sharp entry [90% CI] | ROI @ follower price (n) | ML CLV vs book close, pts (n) |\n|---|---:|---|---|---|---|'
print('## Overall'); print(H); print(line('ALL',R))
for k in ['ml','spread','total']: print(line(k,[r for r in R if r['mtype']==k]))
print(line('Wk 1-7',[r for r in R if r['week']<=7])); print(line('Wk 8-12',[r for r in R if r['week']>=8]))
print(line('dog (entry<.50)',[r for r in R if r['entry']<.5])); print(line('fav .50-.643',[r for r in R if .5<=r['entry']<=.643])); print(line('fav >.643',[r for r in R if r['entry']>.643]))
print(line('hold<3%',[r for r in R if r['hold']<3])); print(line('hold 3-5%',[r for r in R if 3<=r['hold']<5])); print(line('hold 5%+',[r for r in R if r['hold']>=5]))
print(line('stake<10K',[r for r in R if r['stake']<1e4])); print(line('stake 10-50K',[r for r in R if 1e4<=r['stake']<5e4])); print(line('stake 50K+',[r for r in R if r['stake']>=5e4]))
print(line('contested (opposed>=1)',[r for r in R if (r.get('opposed') or 0)>=1])); print(line('uncontested',[r for r in R if r.get('opposed')==0]))
print(line('consensus>=2, uncontested',[r for r in R if (r.get('consensus') or 0)>=2 and r.get('opposed')==0]))
for t in ['toward','flat','away']: print(line('move '+t,[r for r in R if r.get('move_tier')==t]))
print(line('conv>=70',[r for r in R if (r.get('conv') or 0)>=70])); print(line('conv<70',[r for r in R if r.get('conv') is not None and r['conv']<70]))
# wallets
W=collections.defaultdict(list)
for r in R: W[r['user']].append(r)
print('\nwallets',len(W))
rows=[]
for u,rs in W.items():
    gms=len({r['slug'] for r in rs})
    if gms<8: continue
    w=sum(r['won'] for r in rs); lo,hi=ci(rs); c=[r['clv_close'] for r in rs if 'clv_close' in r]
    e=[r for r in rs if r['week']<=7]; l=[r for r in rs if r['week']>=8]
    rows.append(dict(u=u,n=len(rs),g=gms,w=w,roi=roi(rs),lo=lo,hi=hi,usd=sum(r['usd'] for r in rs),risk=sum(r['stake'] for r in rs),clv=(st.mean(c) if c else None),nc=len(c),hold=st.median(r['hold'] for r in rs),
        e=(len(e),roi(e)),l=(len(l),roi(l)),mix=collections.Counter(r['mtype'] for r in rs)))
rows.sort(key=lambda x:-x['roi'])
print('\n## Wallets with >=8 NFL games, season to date\n| wallet | pos/games | W-L | ROI @entry [90% CI] | $ P/L | $ risked | ML CLV (n) | Wk1-7 n / ROI | Wk8-12 n / ROI | hold | mix |\n|---|---|---|---|---:|---:|---|---|---|---:|---|')
for x in rows:
    print(f"| {x['u']} | {x['n']}/{x['g']} | {x['w']}-{x['n']-x['w']} | {x['roi']:+.1f}% [{x['lo']:+.0f}, {x['hi']:+.0f}] | {x['usd']/1e3:+,.0f}K | {x['risk']/1e3:,.0f}K | {('%+.2f'%x['clv']) if x['clv'] is not None else '—'} ({x['nc']}) | {x['e'][0]} / {x['e'][1]:+.0f}% | {x['l'][0]} / {x['l'][1]:+.0f}% | {x['hold']:.1f}% | {dict(x['mix'])} |")
json.dump(rows,open(os.path.join(HERE,'wallets.json'),'w'),default=str)
# persistence: pick on wk1-7, test wk8-12
E=collections.defaultdict(list); L=collections.defaultdict(list)
for r in R: (E if r['week']<=7 else L)[r['user']].append(r)
print('\n## Persistence: select on Weeks 1-7, grade Weeks 8-12')
print(H)
elig=[u for u in E if len({r['slug'] for r in E[u]})>=5]
for lab,pred in [('top ROI (>+15%) early',lambda u:roi(E[u])>15),('positive early',lambda u:roi(E[u])>0),('negative early',lambda u:roi(E[u])<=0),('bottom (< -15%) early',lambda u:roi(E[u])<-15)]:
    us=[u for u in elig if pred(u)]
    print(line(f'{lab} ({len(us)} wallets)',[r for u in us for r in L[u]]))
print(line('wallets with <5 early games / new',[r for u in L if u not in elig for r in L[u]]))
cl=[u for u in elig if any('clv_close' in r for r in E[u])]
for lab,pred in [('early ML CLV > 0',lambda u:st.mean([r['clv_close'] for r in E[u] if 'clv_close' in r])>0),('early ML CLV <= 0',lambda u:st.mean([r['clv_close'] for r in E[u] if 'clv_close' in r])<=0)]:
    us=[u for u in cl if pred(u)]; print(line(f'{lab} ({len(us)} wallets)',[r for u in us for r in L[u]]))
# early-vs-late wallet ROI correlation
pairs=[(roi(E[u]),roi(L[u])) for u in elig if len({r['slug'] for r in L[u]})>=5]
if len(pairs)>3:
    import math
    def rank(v): s=sorted(range(len(v)),key=lambda i:v[i]); r=[0]*len(v); 
    xs=[p[0] for p in pairs]; ys=[p[1] for p in pairs]
    rx=[sorted(xs).index(x) for x in xs]; ry=[sorted(ys).index(y) for y in ys]
    n=len(pairs); mx=sum(rx)/n; my=sum(ry)/n
    rho=sum((a-mx)*(b-my) for a,b in zip(rx,ry))/math.sqrt(sum((a-mx)**2 for a in rx)*sum((b-my)**2 for b in ry))
    print(f'\nSpearman early vs late wallet ROI: {rho:+.2f} over {n} wallets with >=5 games in both halves')
