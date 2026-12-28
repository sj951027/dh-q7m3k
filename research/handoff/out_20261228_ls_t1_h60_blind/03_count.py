# 먼저 할 일: 갈래 개수(순위 상관 없음)
from core import *
A=anchors(); W=A['weekly']; K=A['keep']
print('runs',len(A['runs']),'median',A['med'],'partial',A['part'],'double',A['dbl']); print('daily',len(K),'drop',A['drop'])
print('weekly',[(a,K[a]) for a in W]); print('non-trading runs',[(a,r) for a,r in K.items() if a!=r])
print('no run day',[d for d in CAL if d>=REG and d not in A['runs']],'no anchor',[d for d in CAL if d>=REG and d not in K])
allc=[]
for h in (60,120):
    C=[a for a in W if closed(a,h)]; print('h',h,'closed',len(C),[(a,CAL[IX[a]+1],CAL[IX[a]+1+h]) for a in C])
    if C: allc.append(pd.concat([cells(a,K[a],h) for a in C]))
c=pd.concat(allc,ignore_index=True); print(c.groupby('why').size())
s=official(c[c.why=='']); print(s.groupby(['h','br']).size()); 
print('이어짐 목록',s[s.br=='확인 안 됨 — 이어짐'][['h','a','ticker','m']].to_string())
print(s[s.br!='공식'].groupby(['ticker','br']).agg(n=('a','size'),mlo=('m','min'),mhi=('m','max')).to_string())
c.to_pickle(os.path.join(D,'cells_w.pkl')); s.to_pickle(os.path.join(D,'sample_w.pkl'))
