# -*- coding: utf-8 -*-
"""§4 기간·연도 분해와 사후 최적화 위험. 사용: python -X utf8 -B periods.py <cache>"""
import glob, itertools, pickle, sys
from core import *

cache = Path(sys.argv[1]); P = panel(cache); real = pickle.load(open(cache / "real.pkl", "rb")); X = pd.read_pickle(cache / "pf_excess.pkl"); F = pd.concat([pd.read_pickle(x) for x in glob.glob(str(cache / "pf_fake_*.pkl"))]); S = {}
MM = ("분기 블록", "연도 묶음 t", "Newey-West 20", "Newey-West 40 fixed-b")
S["원 P29(하루 171종목)"] = real["전체"]; S["원 P29 · 5억+"] = real["5억+"]
for nm, k in (("★대표: 상위20·sue·5억·40일", "5|전체|sue|20|40"), ("상위10·sue·5억·40일", "5|전체|sue|10|40"), ("상위30·sue·5억·40일", "5|전체|sue|30|40"), ("상위20·sue·10억·40일", "10|전체|sue|20|40"), ("상위20·sue·30억·40일", "30|전체|sue|20|40"), ("상위20·결합순위·5억·40일", "5|전체|sue+저변동|20|40"), ("상위20·sue·5억·코스피", "5|코스피|sue|20|40"), ("상위20·sue·5억·코스닥", "5|코스닥|sue|20|40")):
    v = X[k].values; ok = ~np.isnan(v); S[nm] = (v[ok], P.I[ok], P.d[ok])
rows, yr = [], []
for nm, (v, i, d) in S.items():
    for p in PERIODS:
        m = pmask(d, p); I_ = intervals(v[m], i[m], d[m]); rows.append(dict(계열=nm, 구간=p, 날=int(m.sum()), 평균=v[m].mean(), 양수날=(v[m] > 0).mean(), **{f"{a}_{b}": I_[a][c] for a in MM for b, c in (("하단", 0), ("상단", 1))}, 비겹침_유의시작점=sum(x[0] > 0 for x in I_["_시작점"])))
        if nm[0] == "★": a = F["대표|" + p]; rows[-1]["p_가짜"] = (1 + (np.abs(a - a.mean()) >= abs(v[m].mean() - a.mean())).sum()) / (1 + len(a))
    y = np.array([x[:4] for x in d]); a = {u: v[y == u].mean() for u in np.unique(y)}; w = {f"뺀 {u}": v[y != u].mean() for u in a}; yr.append(dict(계열=nm, **a, 양인해=f"{sum(x > 0 for x in a.values())}/{len(a)}", 한해뺀_최저=min(w.values()), 최저일때_뺀해=min(w, key=w.get)[2:], 해평균의평균=np.mean(list(a.values()))))
A, B = pd.DataFrame(rows), pd.DataFrame(yr); A.to_csv(OUT / "s4_periods.csv", index=False, float_format="%.4f", encoding="utf-8-sig"); B.to_csv(OUT / "s4_years.csv", index=False, float_format="%.4f", encoding="utf-8-sig")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); print(A.round(2).to_string(index=False)); print(B.round(2).to_string(index=False))
# 사후 최적화: 162개 가운데 날 100 이상인 것 — 앞반 1등의 뒷반 순위 · 연도 반쪽 모든 조합(PBO)
C = [c for c in X if "변동성만" not in c and X[c].notna().sum() >= 100]; d = P.d; Y = np.array([x[:4] for x in d]); sh = lambda Z: Z.mean() / Z.std(); f, b = X[C][pmask(d, "앞반")], X[C][pmask(d, "뒷반")]; r = {}
for nm, fn in (("평균", lambda Z: Z.mean()), ("평균÷표준편차", sh)):
    x, y = fn(f), fn(b); t = x.idxmax(); r[nm] = dict(앞반1등=t, 앞반값=float(f[t].mean()), 뒷반값=float(b[t].mean()), 뒷반순위=f"{int(y.rank(ascending=False)[t])}/{y.notna().sum()}", 앞뒤_순위상관=float(x.rank().corr(y.rank())), 뒷반중앙=float(b.mean().median())); L = []; us = np.unique(Y)
    M1 = X[C].notna().values.astype(float); V = X[C].fillna(0).values; s1 = np.array([V[Y == u].sum(0) for u in us]); s2 = np.array([(V[Y == u] ** 2).sum(0) for u in us]); n1 = np.array([M1[Y == u].sum(0) for u in us])
    def q(ix): n = n1[ix].sum(0); m = s1[ix].sum(0) / n; return m if nm == "평균" else m / np.sqrt(s2[ix].sum(0) / n - m ** 2)
    for c in itertools.combinations(range(len(us)), len(us) // 2): o = [a for a in range(len(us)) if a not in c]; i_, o_ = q(list(c)), q(o); k = int(np.nanargmax(i_)); L.append(((o_ < o_[k]).sum() + .5) / (np.isfinite(o_).sum()))
    r[nm]["PBO(한쪽 1등이 다른 쪽 중간 아래)"] = float(np.mean(np.array(L) < .5)); r[nm]["다른 쪽 백분위 중앙"] = float(np.median(L)); r[nm]["가른 경우 수"] = len(L)
json.dump(r, open(OUT / "s4_overfit.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(json.dumps(r, ensure_ascii=False, indent=1))
# 계좌 모의 해별(대표 · 비용 0.50% · 시작 8개 중앙)
z = pd.read_csv(OUT / "s2_prime_daily.csv", index_col=0); z.index = z.index.astype(str); y = np.array([x[:4] for x in z.index]); w = (1 + z).groupby(y).prod() - 1; t = pd.DataFrame({"대표 중앙": w[[c for c in w if c.startswith("20|")]].median(axis=1), "대표 최저": w[[c for c in w if c.startswith("20|")]].min(axis=1), "같은 바닥 전체 중앙": w[[c for c in w if c.startswith("0|")]].median(axis=1), "코스피": w["코스피"], "코스닥": w["코스닥"]}) * 100; t.to_csv(OUT / "s4_account_years.csv", float_format="%.2f", encoding="utf-8-sig"); print(t.round(1).to_string())
