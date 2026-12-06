"""NFL season-to-date backcheck of signals.jsonl. Grades every distinct pre-game NFL position
against nflverse final scores (games.csv from github.com/nflverse/nfldata). Stdlib only.
Refresh inputs: copy NFL rows of ~/.nightly-line/signals.jsonl to nfl_signals.json; update games.csv."""
import os; HERE=os.path.dirname(os.path.abspath(__file__))
import json, csv, re, random, collections, datetime as dt
VIG=0.015
NICK={'Cardinals':'ARI','Falcons':'ATL','Ravens':'BAL','Bills':'BUF','Panthers':'CAR','Bears':'CHI','Bengals':'CIN','Browns':'CLE','Cowboys':'DAL','Broncos':'DEN','Lions':'DET','Packers':'GB','Texans':'HOU','Colts':'IND','Jaguars':'JAX','Chiefs':'KC','Rams':'LA','Chargers':'LAC','Raiders':'LV','Dolphins':'MIA','Vikings':'MIN','Patriots':'NE','Saints':'NO','Giants':'NYG','Jets':'NYJ','Eagles':'PHI','Steelers':'PIT','Seahawks':'SEA','49ers':'SF','Buccaneers':'TB','Titans':'TEN','Commanders':'WAS'}
ABBR=set(NICK.values())|{'LAR'}
def team(s):
    s=s.strip()
    if s in NICK: return NICK[s]
    u=s.upper()
    if u=='LAR': return 'LA'
    if u in ABBR: return u
    for k,v in NICK.items():
        if s.endswith(k) or k in s: return v
    return None
games={}
for g in csv.DictReader(open(os.path.join(HERE,'games.csv'))):
    if g['season']!='2026' or g['home_score'] in ('','NA'): continue
    games.setdefault(frozenset([g['away_team'],g['home_team']]),[]).append(g)
def find_game(slug):
    p=slug.split('-'); a,b=p[1].upper(),p[2].upper(); d=dt.date.fromisoformat('-'.join(p[3:6]))
    for g in games.get(frozenset([a,b]),[]):
        if abs((dt.date.fromisoformat(g['gameday'])-d).days)<=1: return g
def amer2p(o):
    o=float(o); return 100/(o+100) if o>0 else -o/(-o+100)
def grade(r,g):
    m=r['market']; side=r['side']; hs,as_=int(g['home_score']),int(g['away_score']); H,A=g['home_team'],g['away_team']
    if re.search(r'\b(1H|2H|1Q|2Q|3Q|4Q|First Half|Half)\b',m,re.I): return None,'period'
    if 'O/U' in m:
        line=float(re.search(r'O/U ([\d.]+)',m).group(1)); tot=hs+as_
        if tot==line: return 'push','total'
        return ((tot>line)==(side.lower()=='over')),'total'
    if m.startswith('Spread'):
        mm=re.search(r'Spread:\s*(.+?)\s*\(([-+][\d.]+)\)',m)
        if not mm: return None,'?'
        fav=team(mm.group(1)); ln=float(mm.group(2)); st=team(side)
        if fav is None or st is None: return None,'?'
        marg={H:hs-as_,A:as_-hs}
        cover=marg[fav]+ln
        if cover==0: return 'push','spread'
        favwin=cover>0
        return (favwin if st==fav else not favwin),'spread'
    if ':' in m and 'vs' not in m.split(':')[-1]: return None,'other'
    st=team(side)
    if st is None: return None,'?'
    if hs==as_: return 'push','ml'
    return ((hs>as_)==(st==H)),'ml'
def mlclose(r,g):
    try:
        ph,pa=amer2p(g['home_moneyline']),amer2p(g['away_moneyline'])
    except: return None
    st=team(r['side']); 
    if st==g['home_team']: return ph/(ph+pa)
    if st==g['away_team']: return pa/(ph+pa)
def pl(p,won):
    p=min(0.97,p+VIG); return (1-p)/p if won else -1.0
rows=json.load(open(os.path.join(HERE,'nfl_signals.json')))
pre=[r for r in rows if 0<(r.get('entry') or 0)<1 and r['logged']<r['start']]
last={}
first={}
for r in sorted(pre,key=lambda r:r['logged']):
    k=(r['slug'],r['market'],r['side'],r['user'])
    first.setdefault(k,r); last[k]=r
out=[];miss=collections.Counter()
for k,r in last.items():
    g=find_game(r['slug'])
    if not g: miss['nogame']+=1; continue
    won,mt=grade(r,g)
    if won is None: miss[mt]+=1; continue
    if won=='push': miss['push']+=1; continue
    r=dict(r); r['won']=won; r['mtype']=mt; r['week']=int(g['week']); r['first_logged']=first[k]['logged']
    r['pl']=pl(r['entry'],won)
    r['usd']=r['stake']*((1/r['entry']-1) if won else -1)
    if r.get('move') is not None:
        fp=min(0.97,max(0.03,r['entry']+r['move']/100)); r['follow_price']=fp; r['fpl']=pl(fp,won)
    if mt=='ml':
        c=mlclose(r,g)
        if c: r['clv_close']=100*(c-r['entry'])
    out.append(r)
print('distinct pre-game positions',len(last),'graded',len(out),'skipped',dict(miss))
print('weeks',sorted(collections.Counter(r['week'] for r in out).items()))
json.dump(out,open(os.path.join(HERE,'graded.json'),'w'))
