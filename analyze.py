import json, numpy as np, pandas as pd
from aebsim import MUTANTS
df=pd.DataFrame(json.load(open('results.json'))); df['first']=df['first'].fillna(np.inf)
HARD=[1,2,9,11]; EASY=[m for m in MUTANTS if m not in HARD]
out={}
for N in (10,25,50,100,150):
    g=df.assign(hit=(df['first']<=N)).groupby(['method','mut']).hit.mean().unstack(0)
    out[N]=g
    print('N=',N, '| all:',g.mean().round(3).to_dict(),'| hard:',g.loc[HARD].mean().round(3).to_dict())
g=out[100]; print(g.round(2).T.to_string())
g=out[50]; print(g.round(2).T.to_string())
# bootstrap CI for hard-mutant detection at N=100, per method (over seeds*mutants)
rng=np.random.default_rng(1)
for m in ('random','search','boundary_1500','boundary_6000','suite'):
    s=df[(df.method==m)&(df.mut.isin(HARD))&(df['first']<=100)]
    allr=df[(df.method==m)&(df.mut.isin(HARD))]
    x=(allr['first']<=100).values.astype(float)
    bs=[rng.choice(x,len(x)).mean() for _ in range(2000)]
    print(m,'hard@100 mean %.3f CI [%.3f, %.3f]'%(x.mean(),*np.percentile(bs,[2.5,97.5])))
# median sims-to-first-detection (cond. on detect within 150) overall
for m in ('random','search','boundary_1500','boundary_6000','suite'):
    a=df[df.method==m]; print(m,'median first (all mutants, inf if never):',np.median(a['first']), ' hard:',np.median(a[a.mut.isin(HARD)]['first']))
df.to_pickle('df.pkl')
