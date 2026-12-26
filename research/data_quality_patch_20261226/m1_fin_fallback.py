# -*- coding: utf-8 -*-
"""이슈 #15 ① 실측 — 재무 조회가 옛 연도·옛 분기·별도재무로 되돌아간 행을 센다(읽기 전용 · 수익 안 붙임 · 네트워크 없음).

실행: python -X utf8 m1_fin_fallback.py   (저장소 루트 = 환경변수 DQ_ROOT, 없으면 두 칸 위)
산출: 화면 + m1_annual_reverted.csv(되돌아간 연간 행 목록)
"""
import os, sqlite3, collections
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("DQ_ROOT") or HERE.parents[1])
con = sqlite3.connect(f"file:{(ROOT / 'history.db').as_posix()}?mode=ro", uri=True)
d = pd.read_sql('''SELECT run_id, LOWER(market) market, ticker, name, annual_year, annual_fs_div, "annual_latest_억" alat, "ocf_latest_억" ocf,
   dart_annual_status, dart_annual_message, dart_q_message, dart_ocf_message, q_period, q_fs_div, q_source_api, ocf_pattern FROM stage3_final''', con)
d["run_id"] = d.run_id.astype(str); d["ticker"] = d.ticker.astype(str).str.zfill(6)
d["annual_year"] = pd.to_numeric(d.annual_year, errors="coerce")
d = d.sort_values(["ticker", "run_id"]).reset_index(drop=True)
g = d.groupby("ticker")
print("stage3_final", len(d), "행 · run", d.run_id.nunique(), d.run_id.min(), "~", d.run_id.max(), "· 연도 분포", d.annual_year.value_counts(dropna=False).to_dict())

# ── 연간: 앞 run 에서 더 새 연도를 쓴 적이 있는데 옛 연도로 되돌아간 행
d["prev_max"] = g["annual_year"].transform(lambda s: s.cummax().shift(1).ffill())
new_all = d.annual_year.max()
rev = d.annual_year.notna() & (d.annual_year < d.prev_max)
old = d.annual_year.notna() & (d.annual_year < new_all)
print("\n== 연간")
print("옛 연도 행 전체", int(old.sum()), "행", d[old].ticker.nunique(), "종목")
print("  ㄱ. 되돌아간 행(앞 run 에서 최신 연도를 쓴 적 있음):", int(rev.sum()), "행 ·", d[rev].ticker.nunique(), "종목 · run", sorted(d[rev].run_id.unique()))
print("     run 별", d[rev].groupby("run_id").size().to_dict(), "· 시장별", d[rev].market.value_counts().to_dict())
print("     8/04 이후", int((rev & (d.run_id >= "20260804")).sum()))
first = old & ~rev
ever = g["annual_year"].transform("max")
print("  ㄴ. 첫 등장 때부터 옛 연도(진짜 자료 없음일 수 있음):", int(first.sum()), "행 ·", d[first].ticker.nunique(), "종목")
back = first & (ever == new_all)
print("     그중 나중에 최신 연도로 바뀐 종목:", int(back.sum()), "행 ·", d[back].ticker.nunique(), "종목 · run", d[back].run_id.min(), "~", d[back].run_id.max(), "· run 수", d[back].run_id.nunique())
print("     그중 되돌아간 10 run 과 겹치는 날의 행:", int((back & d.run_id.isin(d[rev].run_id.unique())).sum()))
print("     8/04 이후 ㄴ:", int((first & (d.run_id >= '20260804')).sum()), "행", d[first & (d.run_id >= '20260804')].ticker.nunique(), "종목")
later = d[::-1].groupby("ticker")["annual_year"].transform(lambda s: s.cummax().shift(1).ffill())[::-1]
print("  되돌아간 행 중 그 뒤 최신 연도로 회복된 행:", int((rev & (later == new_all)).sum()))
print("  되돌아간 행의 메시지:", d[rev].dart_annual_message.value_counts().to_dict(), "· REQUEST_ERROR 가 남은 행", int(d[rev][["dart_annual_message", "dart_q_message", "dart_ocf_message"]].astype(str).apply(lambda s: s.str.contains("REQUEST_ERROR")).any(axis=1).sum()))

# ── 연간 CFS → OFS 로 잠깐 바뀌었다 돌아온 행(같은 연도)
ofs = d.annual_fs_div.eq("OFS") & (d.annual_year == new_all)
c25 = d.annual_fs_div.eq("CFS") & (d.annual_year == new_all)
bef = c25.groupby(d.ticker).transform(lambda s: s.cummax().shift(1, fill_value=False)).astype(bool)
aft = c25[::-1].groupby(d.ticker[::-1]).transform(lambda s: s.cummax().shift(1, fill_value=False))[::-1].astype(bool)
flick = ofs & bef & aft
print("  같은 연도 CFS → OFS → CFS 로 잠깐 바뀐 행:", int(flick.sum()), "행 ·", d[flick].ticker.nunique(), "종목 · run", d[flick].groupby("run_id").size().to_dict())
print("  CFS 였다가 OFS 로 바뀌고 안 돌아온 행:", int((ofs & bef & ~aft).sum()), d[ofs & bef & ~aft].ticker.nunique(), "종목")

# ── 연간: 값이 있다가 통째로 빈 행
print("  연간 값이 통째로 빈 행:", int(d.annual_year.isna().sum()))

# ── 분기
PER = {"Q1": 1, "H1": 2, "Q3": 3}
def qn(s):
    try:
        y, p = str(s).split(); return int(y) * 10 + PER[p]
    except Exception:
        return float("nan")
d["qn"] = d.q_period.map(qn)
g = d.groupby("ticker")
qprev = g["qn"].transform(lambda s: s.cummax().shift(1).ffill())
qrev = d.qn.notna() & (d.qn < qprev)
print("\n== 분기"); print("기간 분포", d.q_period.value_counts(dropna=False).to_dict())
print("  되돌아간 행(앞 run 에서 더 새 분기를 씀 · 엄밀):", int(qrev.sum()), "행 ·", d[qrev].ticker.nunique(), "종목", d[qrev].groupby(["run_id", "ticker", "q_period"]).size().to_dict())
def top(rid):
    y, m = int(rid[:4]), int(rid[4:6])
    return y * 10 + 3 if m >= 12 else y * 10 + 2 if m >= 9 else y * 10 + 1 if m >= 6 else (y - 1) * 10 + 3
want = d.run_id.map(top)
notop = d.qn.notna() & (d.qn < want)
print("  그날 물어본 가장 새 분기보다 옛 분기를 쓴 행(상한 — 늦은 공시·3월 결산 아닌 회사가 섞임):", int(notop.sum()), "행 ·", d[notop].ticker.nunique(), "종목")
qlast = d[::-1].groupby("ticker")["qn"].transform(lambda s: s.cummax().shift(1).ffill())[::-1]
nb = notop & (qlast >= want)
print("     그중 나중 run 에서 그 분기를 얻은 행:", int(nb.sum()), "행 ·", d[nb].ticker.nunique(), "종목 · 월별", d[nb].run_id.str[:6].value_counts().sort_index().to_dict())
s1 = d.q_source_api.eq("fnlttSinglAcnt")
print("  주요계정(SINGLE)으로 내려가 얻은 행:", int(s1.sum()))
qofs = d.q_fs_div.eq("OFS"); qcfs = d.q_fs_div.eq("CFS")
kq = [d.ticker, d.q_period]
b2 = qcfs.groupby(kq).transform(lambda s: s.cummax().shift(1, fill_value=False)).astype(bool)
a2 = qcfs[::-1].groupby([d.ticker[::-1], d.q_period[::-1]]).transform(lambda s: s.cummax().shift(1, fill_value=False))[::-1].astype(bool)
qf = qofs & b2 & a2
print("  같은 분기 CFS → OFS → CFS:", int(qf.sum()), "행 ·", d[qf].ticker.nunique(), "종목", d[qf].groupby("run_id").size().to_dict())

# ── 메시지에 REQUEST_ERROR 가 남은 행
M = {k: d[c].astype(str).str.contains("REQUEST_ERROR") for k, c in (("연간", "dart_annual_message"), ("분기", "dart_q_message"), ("OCF", "dart_ocf_message"))}
anyerr = M["연간"] | M["분기"] | M["OCF"]
t = pd.DataFrame({"행": d[anyerr].groupby("run_id").size(), "연간": M["연간"].groupby(d.run_id).sum(), "분기": M["분기"].groupby(d.run_id).sum(),
                  "분기만": (M["분기"] & ~M["연간"]).groupby(d.run_id).sum(), "분기만&OCF있음": (M["분기"] & ~M["연간"] & d.ocf.notna()).groupby(d.run_id).sum(),
                  "연간만": (M["연간"] & ~M["분기"]).groupby(d.run_id).sum()}).dropna().astype(int)
print("\n== REQUEST_ERROR 가 메시지에 남은 행:", int(anyerr.sum())); print(t[t["행"] > 0].to_string())
# 그 8 run 에서 '남지 않은' 되돌아감이 있었나(남은 후보에서 성공 → ok 로 감춰짐)
rr = set(t.index[t["행"] > 0])
print("  REQUEST_ERROR run 에서 되돌아간 연간 행", int((rev & d.run_id.isin(rr)).sum()), "· 분기", int((qrev & d.run_id.isin(rr)).sum()))
# 마지막 후보 결과만 남기므로, 013 메시지로 끝난 행도 앞 후보가 연결 실패였을 수 있다: 앞뒤 run 에서 값이 있던 종목인데 그날만 빈 행
hv = d.annual_year.notna()
hb = hv.groupby(d.ticker).transform(lambda s: s.cummax().shift(1, fill_value=False)).astype(bool)
ha = hv[::-1].groupby(d.ticker[::-1]).transform(lambda s: s.cummax().shift(1, fill_value=False))[::-1].astype(bool)
gap = ~hv & hb & ha
print("  앞뒤 run 엔 연간 값이 있는데 그날만 빈 행:", int(gap.sum()), "· 그중 메시지에 REQUEST_ERROR 없는 행", int((gap & ~anyerr).sum()), d[gap & ~anyerr].groupby("run_id").size().to_dict())

# ── v30 상위 10 에 든 칸
sc = pd.read_sql("SELECT run_id, LOWER(market) market, ticker, final_score_v3 FROM v3_scores WHERE model_id='v30'", con)
sc["run_id"] = sc.run_id.astype(str); sc["ticker"] = sc.ticker.astype(str).str.zfill(6)
x = sc[sc.final_score_v3 > -999].sort_values(["run_id", "market", "final_score_v3", "ticker"], ascending=[True, True, False, True])
x["rk"] = x.groupby(["run_id", "market"]).cumcount() + 1
t10 = x[x.rk <= 10]
r = d[rev].merge(t10, on=["run_id", "market", "ticker"], how="inner")
print("\n== v30 시장별 상위 10 에 든 되돌아간 연간 행:", len(r)); print(r[["run_id", "market", "ticker", "name", "rk", "final_score_v3"]].to_string(index=False))
r2 = d[qrev | flick | qf].merge(t10, on=["run_id", "market", "ticker"], how="inner")
print("   되돌아간 분기·잠깐 OFS 행 중 상위 10:", len(r2))
out = d[rev][["run_id", "market", "ticker", "name", "annual_year", "annual_fs_div", "alat", "ocf"]].merge(x[["run_id", "market", "ticker", "rk"]].rename(columns={"rk": "v30_rank"}), on=["run_id", "market", "ticker"], how="left")
out.sort_values(["run_id", "market", "ticker"]).to_csv(HERE / "m1_annual_reverted.csv", index=False, encoding="utf-8-sig")

# ── 별도재무 회사가 며칠 만에 다시 나왔나 — 013 답을 며칠까지 믿어야 끊긴 날 지켜지나(patch15a 의 14일 근거)
dt = pd.to_datetime(d.run_id); gap = dt.groupby(d.ticker).diff().dt.days; o = d.annual_fs_div.eq("OFS")
print("\n== 별도재무 행", int(o.sum()), "· 직전 등장이 N일 안인 비율(%, 7월 이후", int((o & (d.run_id >= "20260701")).sum()), "행):", {k: round(float((gap[o & (d.run_id >= "20260701")] <= k).mean() * 100), 1) for k in (1, 4, 7, 14, 30)})
