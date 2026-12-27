# 독립 재계산 A - 통계 눈금 · 상위 N 바구니 · 계좌 모의 (읽기 전용 · 탐색)
# 사용: python -X utf8 -B a_stats_portfolio.py <임시폴더> load|p1|p2|p3|merge
import sys, os, json, sqlite3, time
import numpy as np, pandas as pd
from scipy import stats
HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.dirname(os.path.dirname(HERE)); REPO = os.path.dirname(RES)
PX = os.path.join(os.path.dirname(REPO), 'dh-q7m3k-data', 'ohlcv_10y.db').replace('\\', '/')
EQ = os.path.join(RES, 'dart_history', 'earnings_q_10y.db').replace('\\', '/')
TMP, MODE = sys.argv[1], sys.argv[2]
END, T0 = '20260911', '20160501'


def ro(p):
    c = sqlite3.connect(f'file:{p}?mode=ro', uri=True); c.execute('PRAGMA query_only=ON'); return c


def load():
    sys.path.insert(0, os.path.join(RES, 'lib'))
    from tenyr import _is_universe
    c = ro(PX)
    meta = pd.read_sql('SELECT ticker,name,market,note FROM meta', c).fillna('')
    u = sorted(r.ticker for r in meta.itertuples() if _is_universe(r.ticker, r.market, r.name) and r.ticker not in ('052670', '084440'))
    D = [r[0] for r in c.execute('SELECT DISTINCT date FROM prices WHERE date<=? ORDER BY date', (END,))]
    di = {d: k for k, d in enumerate(D)}
    A = {k: np.full((len(D), len(u)), np.nan) for k in 'chlv'}; row = np.zeros((len(D), len(u)), bool)
    for j, t in enumerate(u):
        q = c.execute('SELECT date,high,low,close,volume FROM prices WHERE ticker=? AND date<=?', (t, END)).fetchall()
        if not q: continue
        ix = np.array([di[r[0]] for r in q]); m = np.array([[np.nan if x is None else x for x in r[1:]] for r in q], float)
        row[ix, j] = True
        for k, s in enumerate('hlcv'): A[s][ix, j] = m[:, k]
    hasrow = row.any(0); keep = np.where(hasrow)[0]
    print('유니버스', len(u), '시세 있는 것', len(keep), '날', len(D), D[0], D[-1])
    u = [u[k] for k in keep]; row = row[:, keep]; A = {k: v[:, keep] for k, v in A.items()}
    A['c'][~(A['c'] > 0)] = np.nan
    mm = meta.set_index('ticker').loc[u]
    ks = pd.Series(dict(c.execute("SELECT date,close FROM index_daily WHERE series='KOSPI' AND date<=?", (END,)).fetchall())).reindex(D)
    print('코스피 빈 날', ks.isna().sum())
    e = pd.read_sql('SELECT ticker,year,reprt_ord,rcept_dt,q_op,q_op_prev,equity FROM earnings_q_10y', ro(EQ))
    n0 = len(e); e = e[e.equity > 0].copy(); e['sue'] = (e.q_op - e.q_op_prev) / e.equity
    e = e[e.sue.abs() <= 2]; e['pos'] = np.searchsorted(np.array(D), e.rcept_dt.values.astype(str)) + 1
    e = e[e.pos < len(D)].sort_values(['ticker', 'rcept_dt', 'year', 'reprt_ord'])
    S = np.full((len(D), len(u)), np.nan); ui = {t: k for k, t in enumerate(u)}; used = 0
    for t, p, s in zip(e.ticker, e.pos, e.sue):   # 접수 순서대로 덮어쓰기 = 새 보고서가 오면 바뀜
        if t in ui:
            S[p:, ui[t]] = np.nan; S[p:p + 60, ui[t]] = s; used += 1
    print('보고서', n0, '쓴 것', used)
    np.savez(os.path.join(TMP, 'a.npz'), D=np.array(D), u=np.array(u), row=row, S=S, ks=ks.values.astype(float),
             dl=mm.note.str.contains('delisted').values, kospi=(mm.market == 'KOSPI').values, **A)


# ---------- 통계 ----------
def blk(v, g, B=2000, seed=7):
    _, k = np.unique(g, return_inverse=True); G = k.max() + 1
    s = np.bincount(k, v); n = np.bincount(k)
    p = np.random.default_rng(seed).integers(0, G, (B, G))
    return np.percentile(s[p].sum(1) / n[p].sum(1), [2.5, 97.5])


def yt(v, y):
    _, k = np.unique(y, return_inverse=True); G = k.max() + 1; m = v.mean()
    se = np.sqrt(G / (G - 1) * (np.bincount(k, v - m) ** 2).sum()) / len(v)
    q = stats.t.ppf(.975, G - 1) * se; return m - q, m + q


def nw(v, slot, L=20):
    m = v.mean(); e = np.zeros(slot.max() - slot.min() + 1); e[slot - slot.min()] = v - m
    s = (e * e).sum() + 2 * sum((1 - l / (L + 1)) * (e[l:] * e[:-l]).sum() for l in range(1, min(L, len(e) - 1) + 1))
    q = 1.96 * np.sqrt(max(s, 0)) / len(v); return m - q, m + q


def nonov(v, slot):
    w = v[slot % 8 == 0]; q = stats.t.ppf(.975, len(w) - 1) * w.std(ddof=1) / np.sqrt(len(w)); return w.mean() - q, w.mean() + q


def pack(name, v, I, extra=''):
    """v = %p 배열, I = 신호일 위치"""
    d = D[I]; v = np.asarray(v, float); y = np.array([x[:4] for x in d]); qt = np.array([x[:4] + str((int(x[4:6]) - 1) // 3) for x in d])
    a, b, c = blk(v, qt), yt(v, y), nw(v, (I - 260) // 5)
    r = dict(name=name, mean=v.mean(), n=len(v), Q_lo=a[0], Q_hi=a[1], Y_lo=b[0], Y_hi=b[1], NW_lo=c[0], NW_hi=c[1], extra=extra)
    r = {k: (round(float(x), 4) if isinstance(x, (float, np.floating)) else x) for k, x in r.items()}
    print(r, flush=True); return r


def save(part, L): json.dump(L, open(os.path.join(TMP, part + '.json'), 'w', encoding='utf8'), ensure_ascii=False)


if MODE == 'load': load(); sys.exit()
if MODE == 'merge':
    L = sum((json.load(open(os.path.join(TMP, p + '.json'), encoding='utf8')) for p in ('p1', 'p2', 'p3')), [])
    json.dump(L, open(os.path.join(HERE, 'a_values.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1); print(len(L)); sys.exit()

Z = np.load(os.path.join(TMP, 'a.npz')); D = Z['D']; C = Z['c']; V = np.nan_to_num(Z['v']); S = Z['S']; row = Z['row']; ks = Z['ks']; dl = Z['dl']
N, M = C.shape
r1 = np.full_like(C, np.nan); r1[1:] = C[1:] / C[:-1] - 1
VOL = pd.DataFrame(r1).rolling(60, min_periods=40).std(ddof=1).values
TV = pd.DataFrame(C * V).rolling(20, min_periods=15).mean().values / 1e8
R20 = np.full_like(C, np.nan); R20[20:] = C[20:] / C[:-20] - 1
FF = pd.DataFrame(C).ffill().values
GRID = np.array([i for i in range(260, N, 5) if D[i] >= T0])


def pct(x): return pd.Series(x).rank(pct=True).values


# ---------- 정의 가 ----------
if MODE == 'p1':
    P = np.where(dl[None, :], FF, C); days = []
    for i in GRID:
        if i + 41 > N - 1: continue
        with np.errstate(invalid='ignore'):
            ok = ~np.isnan(R20[i]) & (V[i] > 0) & (V[i + 1] > 0) & (C[i] >= 1000) & ~np.isnan(C[i + 1]) & ~np.isnan(P[i + 41]) & ~np.isnan(VOL[i]) & ~np.isnan(P[i + 11])
        if ok.sum() < 300: continue
        o = np.where(ok)[0]; st = o[pct(VOL[i, o]) <= .30]
        days.append((i, st, (P[i + 41, st] / C[i + 1, st] - 1) * 100, TV[i, st] >= 5))

    def series(Smat, liq, detail=False):
        I, v, k = [], [], []
        for i, st, f, big in days:
            if liq: st, f = st[big], f[big]
            s = Smat[i, st]; h = ~np.isnan(s)
            if h.sum() < 20: continue
            g = h & (np.nan_to_num(s, nan=-9e9) >= np.quantile(s[h], .7))
            if g.all(): continue
            I.append(i); v.append(f[g].mean() - f[~g].mean()); k.append((g.sum(), (~g).sum()))
        return (np.array(I), np.array(v), np.array(k)) if detail else (np.array(I), np.array(v))
    out = []; real = {}
    for liq in (0, 1):
        I, v, k = series(S, liq, True); real[liq] = v.mean(); dd = D[I]; nm = '5억+' if liq else '전체'
        ex = f'좋아짐 평균 {k[:,0].mean():.1f}종목 · 나머지 {k[:,1].mean():.1f}종목 · 신호일 {dd[0]}~{dd[-1]}'
        cuts = [('', dd > '0'), (' 새 기간(<=20230831)', dd <= '20230831')] + ([] if liq else [(' 앞반(<20210101)', dd < '20210101'), (' 뒷반', dd >= '20210101')])
        for c, m in cuts: out.append(pack('가 ' + nm + c, v[m], I[m], ex if not c else ''))
        a = nonov(v, (I - 260) // 5); mo = blk(v, np.array([x[:6] for x in dd]))
        out[-len(cuts)]['extra'] += f' · 월 블록 [{mo[0]:.3f},{mo[1]:.3f}] · 비겹침 [{a[0]:.3f},{a[1]:.3f}] (n={((I-260)//5%8==0).sum()}, 평균 {v[(I-260)//5%8==0].mean():.3f})'
    # 가짜 400벌
    B = 400; rng = np.random.default_rng(20261227); hit = {0: np.zeros((B, 5)), 1: np.zeros((B, 5))}; fm = {0: [], 1: []}; t = time.time()
    for b in range(B):
        p = rng.permutation(M); F = {}
        class PM:  # 필요한 날만 열을 바꿔 읽음
            def __getitem__(self, key): i, st = key; return S[i, p[st]]
        for liq in (0, 1):
            I, v = series(PM(), liq); dd = D[I]; sl = (I - 260) // 5; fm[liq].append(v.mean())
            cis = [blk(v, np.array([x[:6] for x in dd])), blk(v, np.array([x[:4] + str((int(x[4:6]) - 1) // 3) for x in dd])), yt(v, np.array([x[:4] for x in dd])), nw(v, sl), nonov(v, sl)]
            hit[liq][b] = [c[0] > 0 or c[1] < 0 for c in cis]
    print('가짜', time.time() - t, 's')
    for liq in (0, 1):
        f = np.array(fm[liq]); h = hit[liq].mean(0) * 100; p = (1 + (np.abs(f) >= abs(real[liq])).sum()) / (1 + B)
        out.append(dict(name='가짜400 ' + ('5억+' if liq else '전체'), mean=round(float(f.mean()), 4), n=B,
            extra=f'헛잡음률% 월블록 {h[0]:.2f} / 분기블록 {h[1]:.2f} / 연도묶음t {h[2]:.2f} / NW20 {h[3]:.2f} / 비겹침 {h[4]:.2f} · 가짜 평균의 표준편차 {f.std(ddof=1):.4f} · 진짜 {real[liq]:.4f} 의 양쪽 p {p:.4f} · |가짜| 최대 {np.abs(f).max():.3f} · |가짜| 95% 분위 {np.quantile(np.abs(f),.95):.3f}')); print(out[-1])
    save('p1', out)

# ---------- 정의 나 ----------
prev = np.vstack([np.full((1, M), np.nan), FF[:-1]])
adj = np.nan_to_num(C / prev - 1); adj[adj > .35] = 0.0
CUM = np.cumprod(1 + adj, axis=0)
ii = np.arange(N)[:, None]
LAST = np.where(row, ii, -1).max(0)
tr = (V > 0) & ~np.isnan(C)
NEXT = np.minimum.accumulate(np.where(tr, ii, N)[::-1], axis=0)[::-1]
with np.errstate(invalid='ignore'):
    LOCK = (Z['h'] == Z['l']) & (C / prev - 1 >= .29)
    ELIG = (V > 0) & (C >= 1000) & ~np.isnan(R20) & ~np.isnan(VOL)
STAB = {}
for i in GRID:
    o = np.where(ELIG[i])[0]; STAB[i] = o[pct(VOL[i, o]) <= .30]
KOSPI = Z['kospi']; cnt = dict(cash=0, resume=0, m90=0, ended=0, gap=0, tot=0)


def fwd(i, st, h):
    e, x = i + 1, i + 1 + h
    r = CUM[x, st] / CUM[e, st] - 1                     # 상폐·빈 행 = 마지막 종가
    halt = row[x, st] & (V[x, st] == 0); nx = NEXT[x, st]
    res = halt & (nx < N); r[res] = CUM[nx[res], st[res]] / CUM[e, st[res]] - 1
    dead = halt & (nx >= N); r[dead] = -.9
    cash = ~tr[e, st] | LOCK[e, st]; r[cash] = 0
    for k, m in dict(cash=cash, resume=res, m90=dead, ended=LAST[st] < x, gap=~row[x, st] & (LAST[st] >= x)).items(): cnt[k] += int(m.sum())
    cnt['tot'] += len(st); return r * 100


def floor(i, liq, mk):
    st = STAB[i]
    with np.errstate(invalid='ignore'): st = st[TV[i, st] >= liq]
    return st if mk == 'ALL' else st[KOSPI[st] == (mk == 'KOSPI')]


def pick(i, st, n, rank):
    s = S[i, st]; h = np.where(~np.isnan(s))[0]
    if len(h) < n: return None, len(h)
    key = s[h] if rank == 'sue' else pct(s[h]) + pct(-VOL[i, st[h]])
    return h[np.argsort(-np.round(key, 12), kind='stable')[:n]], len(h)   # st 는 종목코드 순


if MODE == 'p2':
    out = []
    for nm, n, liq, mk, h, rk in [('대표 N20·5억·전체·40일', 20, 5, 'ALL', 40, 'sue'), ('N10·5억·전체·40일', 10, 5, 'ALL', 40, 'sue'), ('N30·5억·전체·40일', 30, 5, 'ALL', 40, 'sue'),
            ('N20·5억·전체·20일', 20, 5, 'ALL', 20, 'sue'), ('N20·5억·전체·60일', 20, 5, 'ALL', 60, 'sue'), ('N20·10억·전체·40일', 20, 10, 'ALL', 40, 'sue'), ('N20·30억·전체·40일', 20, 30, 'ALL', 40, 'sue'),
            ('N20·5억·코스피·40일', 20, 5, 'KOSPI', 40, 'sue'), ('N20·5억·코스닥·40일', 20, 5, 'KOSDAQ', 40, 'sue'), ('N20·5억·전체·40일 결합순위', 20, 5, 'ALL', 40, 'comb')]:
        I, v, ab, kk, nc, nf, tot = [], [], [], [], [], [], 0
        for i in GRID:
            if i + 1 + h > N - 1: continue
            tot += 1; st = floor(i, liq, mk); g, c = pick(i, st, n, rk)
            if g is None: continue
            f = fwd(i, st, h); I.append(i); a = f[g].mean(); v.append(a - f.mean()); ab.append(a); kk.append((ks[i + 1 + h] / ks[i + 1] - 1) * 100); nc.append(c); nf.append(len(st))
        ab = np.array(ab)
        out.append(pack('나 ' + nm, v, np.array(I), f'비용 0.5% 뺀 절대 {ab.mean()-.5:.4f}% · 같은 날 코스피 {np.mean(kk):.4f}% · 바닥 평균(비용 전) {(ab-np.array(v)).mean():.4f}% · 산 날 {len(I)}/{tot} · 후보 평균 {np.mean(nc):.1f} · 바닥 평균 {np.mean(nf):.1f}종목'))
        if nm.startswith('대표'): print(cnt)
    for lo, hi, nm in [(0, 1, '0~1억'), (1, 5, '1~5억'), (5, 10, '5~10억'), (10, 30, '10~30억'), (30, 1e18, '30억+')]:
        I, v, k = [], [], []
        for i in GRID:
            if i + 41 > N - 1: continue
            st = STAB[i]
            with np.errstate(invalid='ignore'): st = st[(TV[i, st] >= lo) & (TV[i, st] < hi)]
            s = S[i, st]; h = ~np.isnan(s)
            if h.sum() < 20: continue
            g = h & (np.nan_to_num(s, nan=-9e9) >= np.quantile(s[h], .7)); f = fwd(i, st, 40)
            I.append(i); v.append(f[g].mean() - f[~g].mean()); k.append((g.sum(), len(st)))
        out.append(pack('나 거래대금 ' + nm + ' sue 상위30%−나머지', v, np.array(I), f'좋아짐 평균 {np.mean(k,0)[0]:.1f} / 구간 {np.mean(k,0)[1]:.1f}종목'))
    save('p2', out)

if MODE == 'p3':
    COST = .0025

    def sim(off, kind):
        i0 = GRID[off]; reb = {i + 1: i for i in GRID[off::8] if i + 1 <= N - 1}
        hold = np.zeros(M); cash = 1.0; eq = [1.0]; trn = 0.; stuck = 0; inv = 0
        for t in range(i0 + 1, N):
            if t > i0 + 1: hold = hold * (1 + adj[t])
            E = cash + hold.sum()
            if t in reb:
                i = reb[t]; st = floor(i, 5, 'ALL')
                if kind == 'top':
                    g, _ = pick(i, st, 20, 'sue'); tg = st[g] if g is not None else st[:0]
                else: tg = st
                w = np.zeros(M)
                if len(tg): w[tg] = 1 / len(tg)
                # 시세가 끝난 종목은 마지막 종가로 현금화, 그 밖에 오늘 거래 없는 종목은 그대로
                frz = ~tr[t] & ~(LAST < t); nobuy = frz | (LAST < t)
                w[nobuy | (LOCK[t] & (hold == 0))] = 0
                fz = hold * frz; stuck += int((fz > 0).sum()); old = hold * ~frz; En = E
                for _ in range(30):
                    tgt = w * En; room = En - fz.sum()
                    if tgt.sum() > room: tgt *= room / tgt.sum()
                    tgt = np.where(LOCK[t] & ~nobuy, np.minimum(tgt, old), tgt)
                    amt = np.abs(tgt - old).sum(); En = E - COST * amt
                hold = tgt + fz; cash = En - hold.sum(); trn += amt / E; E = En
            eq.append(E); inv += hold.sum() / E > .5
        eq = np.array(eq); n = N - 1 - (i0 + 1); y = n / 245
        return (eq[-1] ** (1 / y) - 1) * 100, (eq / np.maximum.accumulate(eq) - 1).min() * 100, trn / 2 / y * 100, inv / (N - i0 - 1) * 100, stuck

    def ksim(off):
        a = ks[GRID[off] + 1:]; y = (len(a) - 1) / 245; return (a[-1] / a[0]) ** (1 / y) * 100 - 100, (a / np.maximum.accumulate(a) - 1).min() * 100, 0., 100., 0
    out = []; med = {}
    for nm, fn in [('대표 상위20', lambda o: sim(o, 'top')), ('같은 바닥 전체', lambda o: sim(o, 'all')), ('코스피 지수', ksim)]:
        R = np.array([fn(o) for o in range(8)]); print(nm, R.round(2).tolist(), flush=True); med[nm] = R
        for j, s in enumerate(['연수익%', '최대낙폭%'] + ([] if nm.startswith('코스피') else ['연회전율%'])):
            x = R[:, j]; out.append(dict(name=f'계좌 {nm} {s}', mean=round(float(np.median(x)), 4), n=8,
                extra=f'mean 칸 = 여덟 가지의 중앙값 · 최저 {x.min():.3f} · 최고 {x.max():.3f} · 단순평균 {x.mean():.3f} · 시작칸별 {x.round(2).tolist()}' + (f' · 투자된 날 중앙 {np.median(R[:,3]):.1f}% · 못 팔고 든 건수 합 {int(R[:,4].sum())}' if j == 0 else '')))
    save('p3', out)
