# -*- coding: utf-8 -*-
"""prereg_review_retire.py — 소각 사전등록 초안(PREREG_buyback_cancel_20261228.md)의 숫자를 **검토자가 따로 짠 코드**로 다시 센다 (2026-12-28)

초안 쪽 스크립트(prereg_counts_retire.py)를 import 하지 않고 함수도 옮기지 않았다. 세는 길을 일부러 다르게 잡았다:
  - 깔때기는 색인 제목을 정규식으로 갈라 세고, 사건 표는 SQL 로 따로 센 뒤 접수번호 집합을 맞춘다.
  - 같은 날 동반은 (회사, 날짜) → 제목 집합을 pandas 로 묶어 본다. 머리표가 붙은 B 공시([첨부추가] 등)도 따로 센다.
  - 대리 달력은 세 가지(초안과 같은 정의 · 문턱 다르게 · 연말 휴장 어림을 뺀 것)로 만들어 건수가 얼마나 흔들리는지 본다.
연 것: pilot_retire.db · kr_events_pilot.db — 둘 다 mode=ro + query_only.   안 연 것: 시세 DB 전부 · raw/ · 다른 축 DB.
수익률·주가 없음 · 네트워크 없음 · kr_dart import 없음 · 파일을 쓰지 않는다(화면에만).
돌리는 법: python -X utf8 prereg_review_retire.py
"""
import bisect
import datetime as dt
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
K41 = ["자기주식취득결정", "자기주식취득신탁계약체결결정", "자기주식처분결정", "자기주식취득신탁계약해지결정",
       "감자결정", "무상증자결정", "유상증자결정", "전환사채권발행결정"]
FIN = ['금융', '은행', '증권', '보험', '캐피탈', '캐피털', '카드', '손해보험', '생명', '화재', '저축', '여신', '신탁', '리츠', 'REIT', '부동산투자', '스팩', 'SPAC']
FIN_T = {'055550', '001450'}       # research/lib/tenyr.py 를 눈으로 읽고 옮겨 적음(import 하면 시세 DB 경로가 따라온다)
CHECKS = []                         # (이름, 초안 값, 내 값)


def ro(name):
    c = sqlite3.connect(f"file:{(HERE / name).as_posix()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def chk(name, draft, mine):
    CHECKS.append((name, draft, mine))


def norm(s):
    return re.sub(r"[\sㆍ·]", "", s or "")


def is_fin(name, code):
    u = (name or "").upper()
    return code in FIN_T or any((k in u) if k in ("SPAC", "REIT") else (k in (name or "")) for k in FIN)


def main():
    P, X = ro("pilot_retire.db"), ro("kr_events_pilot.db")

    # ── 1. 깔때기: 색인 제목
    idx = pd.read_sql("SELECT rcept_no, pblntf_ty ty, corp_code cc, corp_name nm, stock_code code, corp_cls cls, report_nm t, rcept_dt d, rm FROM filing_index "
                      "WHERE pblntf_ty IN ('B','I')", X)
    idx["tn"] = idx.t.map(norm)
    I = idx[(idx.ty == "I") & idx.tn.str.contains("주식소각결정")].copy()
    I["sub"] = I.tn.str.contains("자회사|종속회사")
    I["pre"] = I.tn.str.extract(r"^\[([^\]]+)\]")[0].fillna("")
    chk("제목 주식소각결정(I)", 1952, len(I))
    chk("자회사 줄 원/정정", (98, 10), (int((I["sub"] & (I.pre == "")).sum()), int((I["sub"] & (I.pre != "")).sum())))
    own = I[~I["sub"]]
    chk("본인 정정 기재/첨부", (230, 12), (int((own.pre == "기재정정").sum()), int((own.pre == "첨부정정").sum())))
    chk("본인 원공시 맨제목/첨부추가", (1583, 19), (int((own.pre == "").sum()), int((own.pre == "첨부추가").sum())))
    roots_idx = set(own[own.pre.isin(["", "첨부추가"])].rcept_no)
    chk("뿌리 공시", 1602, len(roots_idx))

    ev = pd.read_sql("SELECT root_rcept_no rn, subject_corp_code cc, subject_stock_code code, subject_code_src csrc, event_dt d, entry_basis eb, excl_reason ex "
                     "FROM event WHERE rule_ver='retire_r1'", P)
    chk("event 뿌리 = 색인 뿌리(차집합 크기)", 0, len(roots_idx ^ set(ev.rn)))
    exc = Counter(ev.ex)
    chk("뺀 것 코넥스·상환우선주·우선주만·못 가림·같은 날 둘째", (50, 53, 14, 3, 8),
        (exc["konex"], exc["rcps"], exc["pref_treasury"], exc["other_kind:unknown_common"], exc["same_day_dup"]))
    E = ev[ev.ex == ""].copy()
    chk("깨끗한 사건 · 회사 · 사건일", (1474, 784, 759), (len(E), E.cc.nunique(), E.d.nunique()))
    chk("접수번호 앞 8자리 = 사건일", 1474, int((E.rn.str[:8] == E.d.str.replace("-", "")).sum()))
    chk("진입 기준 assumed_next_day", 1474, int((E.eb == "assumed_next_day").sum()))
    E["y"] = E.d.str[:4]
    chk("연도별", [28, 25, 21, 19, 40, 28, 60, 101, 170, 282, 700], [int((E.y == str(y)).sum()) for y in range(2016, 2027)])

    # ── 사건마다 값 붙이기(뿌리 번호 · src=doc 만)
    ff = pd.read_sql("SELECT rcept_no rn, field, val_num, val_text, src FROM filing_fact WHERE parser_ver='retire_p1'", P)
    chk("filing_fact 의 src 가 doc 아닌 행", 0, int((ff.src != "doc").sum()))
    num = ff[ff.field.isin(["pct_ostk", "n_ostk", "tot_ostk", "n_estk"])].pivot_table(index="rn", columns="field", values="val_num", aggfunc="first")
    txt = ff[ff.field.isin(["source", "acq_mth"])].pivot_table(index="rn", columns="field", values="val_text", aggfunc="first")
    fil = pd.read_sql("SELECT rcept_no rn, corp_name_seen nm, corp_cls_seen cls, rm_seen rm FROM filing", P).set_index("rn")
    mk = pd.read_sql("SELECT rcept_no rn, mkt_then, mkt_src FROM filing_class WHERE rule_ver='retire_r1'", P).set_index("rn")
    E = E.join(num, on="rn").join(txt, on="rn").join(fil, on="rn").join(mk, on="rn")
    chk("규모 값 있음", 1474, int(E.pct_ostk.notna().sum()))
    amended = set(pd.read_sql("SELECT to_rcept_no r FROM filing_link WHERE link_kind='amends' AND to_rcept_no<>''", P).r)
    E["amended"] = E.rn.isin(amended); E["jeong"] = E.rm.fillna("").str.contains("정")
    E["fin"] = [is_fin(n, c) for n, c in zip(E.nm, E.code)]
    E["dd"] = E.d.str.replace("-", "")

    # ── 2. 창
    B = E[(E.d >= "2016-01-01") & (E.d <= "2025-12-31")]
    Y26 = E[E.y == "2026"]
    chk("본체 · 앞 · 뒤", (774, 221, 553), (len(B), int((B.y <= "2022").sum()), int((B.y >= "2023").sum())))
    chk("2026 · 1/1~3/5 · 3/6~", (700, 121, 579), (len(Y26), int((Y26.d < "2026-03-06").sum()), int((Y26.d >= "2026-03-06").sum())))
    k41w = (E.d >= "2023-06-26") & (E.d <= "2026-11-10")
    chk("K41 창 안 전체 · 본체∧창 안 · 본체 창 밖", (1063, 501, 273), (int(k41w.sum()), int((k41w & E.rn.isin(B.rn)).sum()), int((~k41w & E.rn.isin(B.rn)).sum())))
    wide = (E.d >= "2023-06-01") & (E.d <= "2026-11-30")
    chk("1/1~3/5 건수 2024·2025·2026", (36, 63, 121), tuple(int(((E.y == y) & (E.d.str[5:] <= "03-05")).sum()) for y in ("2024", "2025", "2026")))
    chk("3월 건수 2025 → 2026", (27, 94), (int((E.d.str[:7] == "2025-03").sum()), int((E.d.str[:7] == "2026-03").sum())))

    # ── 3. 규모
    q = lambda s, ps: [round(float(np.percentile(s, p)), 2) for p in ps]
    chk("본체 규모 분위 10·25·50·75·90·최대", [0.69, 1.02, 1.99, 3.22, 5.15, 48.8], q(B.pct_ostk, (10, 25, 50, 75, 90)) + [round(float(B.pct_ostk.max()), 1)])
    cut = lambda s: [int(x) for x in np.histogram(s, bins=[-1, 0.1, 0.5, 1, 2, 5, 1e9])[0]]      # 왼쪽 닫힘: [0.1, 0.5) …
    chk("본체 규모 칸", [3, 31, 126, 233, 290, 91], cut(B.pct_ostk))
    chk("1% 이상 본체/전체", (614, 1119), (int((B.pct_ostk >= 1).sum()), int((E.pct_ostk >= 1).sum())))
    chk("0.1% 미만 전체/본체/3-6 뒤", (98, 3, 93), (int((E.pct_ostk < 0.1).sum()), int((B.pct_ostk < 0.1).sum()), int(((E.d >= "2026-03-06") & (E.pct_ostk < 0.1)).sum())))
    print("본체 0.1% 미만:", [(r.d, r.nm, round(r.pct_ostk, 4)) for r in B[B.pct_ostk < 0.1].itertuples()])
    chk("우선주 같이 소각 전체/본체", (55, 17), (int((E.n_estk.fillna(0) > 0).sum()), int((B.n_estk.fillna(0) > 0).sum())))

    # ── 4. 같은 날 K41 8종 — B 원공시(맨제목)와, 머리표 붙은 B 공시를 따로
    Bx = idx[idx.ty == "B"].copy()
    Bx["k"] = Bx.tn.map(lambda t: next((k for k in sorted(K41, key=len, reverse=True) if k in t), ""))
    Bx = Bx[Bx.k != ""]
    Bx["pre"] = Bx.tn.str.extract(r"^\[([^\]]+)\]")[0].fillna("")
    plain = Bx[Bx.pre == ""].groupby(["cc", "d"]).k.agg(set).to_dict()
    added = Bx[Bx.pre == "첨부추가"].groupby(["cc", "d"]).k.agg(set).to_dict()
    other = Bx[~Bx.pre.isin(["", "첨부추가"])].groupby(["cc", "d"]).k.agg(set).to_dict()
    E["k41"] = [plain.get((c, d), set()) for c, d in zip(E.cc, E.dd)]
    E["k41_added"] = [added.get((c, d), set()) for c, d in zip(E.cc, E.dd)]
    E["k41_amend"] = [other.get((c, d), set()) for c, d in zip(E.cc, E.dd)]
    E["solo"] = E.k41.map(len) == 0
    B = E[E.rn.isin(B.rn)]; Y26 = E[E.y == "2026"]
    def kk(D):
        c = Counter(k for s in D.k41 for k in s)
        return (int((~D.solo).sum()), int(D.solo.sum()), c[K41[0]], c[K41[1]], c[K41[2]], c[K41[3]], c[K41[4]], c[K41[5]], c[K41[6]], c[K41[7]])
    chk("전체 동반: 하나라도·없음·취득·체결·처분·해지·감자·무증·유증·CB", (466, 1008, 160, 125, 100, 73, 16, 12, 4, 0), kk(E))
    chk("본체 동반(같은 순)", (301, 473, 121, 76, 65, 33, 9, 11, 1, 0), kk(B))
    chk("2016~2022 하나라도/없음/취득/체결/처분/해지", (96, 125, 57, 8, 17, 10), kk(B[B.y <= "2022"])[:6])
    chk("2023~2025 하나라도/없음/취득/체결/처분/해지", (205, 348, 64, 68, 48, 23), kk(B[B.y >= "2023"])[:6])
    chk("2026 하나라도/없음/취득/체결/처분/해지", (165, 535, 39, 49, 35, 40), kk(Y26)[:6])
    chk("K41 창 안 전체 동반 · 본체∧창 안 동반", (319, 183), (int((~E.solo & k41w).sum()), int((~E.solo & k41w & E.rn.isin(B.rn)).sum())))
    chk("넓은 창(2023-06-01~2026-11-30) 안 · 동반", (1128, 336), (int(wide.sum()), int((~E.solo & wide).sum())))
    grp = lambda s: "취득·체결" if (K41[0] in s or K41[1] in s) else ("그 밖" if s else "단독")
    E["grp"] = E.k41.map(grp); B = E[E.rn.isin(B.rn)]
    g = B.groupby(["grp", "source"]).size().to_dict()
    chk("본체 묶음×갈래 단독(가진 것·새로 삼·못 가름)", (459, 13, 1), (g.get(("단독", "held"), 0), g.get(("단독", "new_buy"), 0), g.get(("단독", "unknown"), 0)))
    chk("본체 취득·체결 동반(계·새로 삼·가진 것)", (197, 135, 62), (int((B.grp == "취득·체결").sum()), g.get(("취득·체결", "new_buy"), 0), g.get(("취득·체결", "held"), 0)))
    chk("본체 그 밖 6종만(계·가진 것)", (104, 103), (int((B.grp == "그 밖").sum()), g.get(("그 밖", "held"), 0)))
    chk("본체 새로 삼 합", 149, int((B.source == "new_buy").sum()))

    # ── 6. 쓰면 안 되는 표시의 건수
    chk("뒤에 정정 붙음 전체/본체", (180, 130), (int(E.amended.sum()), int(B.amended.sum())))
    chk("rm '정' 본체", 131, int(B.jeong.sum()))
    chk("지금 상장 아님(E) 전체/본체", (43, 34), (int((E.cls == "E").sum()), int((B.cls == "E").sum())))
    chk("시장 구분 출처가 rm 아닌 깨끗한 사건", 0, int((E.mkt_src != "rm").sum()))

    # ── 8. 대리 달력 셋
    ic = pd.read_sql("SELECT rcept_dt d, count(*) n FROM filing_index WHERE pblntf_ty='I' GROUP BY 1", X).set_index("d").n
    wd = lambda s: dt.date(int(s[:4]), int(s[4:6]), int(s[6:])).weekday()
    def make_cal(min_i, drop_yearend=False):
        cal = sorted(d for d, n in ic.items() if wd(d) < 5 and n >= min_i)
        if drop_yearend:                                   # 연말 휴장일 어림: 해마다 마지막 평일 하루를 뺀다(12/31 이 주말이면 그 앞 평일)
            last = {}
            for d in cal:
                last[d[:4]] = d
            cal = [d for d in cal if d not in set(last.values()) or d[:4] == "2026"]
        return cal
    # '문턱 100'은 진짜 거래일도 390일쯤 빠지는 거친 흔들기다(2016년엔 I 공시가 하루 100건이 안 되는 날이 많다) — 어림의 폭을 보려는 것이지 더 맞는 달력이 아니다
    cals = {"초안과 같은 정의(I≥30)": make_cal(30), "문턱 100(거친 흔들기)": make_cal(100), "연말 하루 뺌": make_cal(30, True)}
    chk("대리 달력 날 수", 2703, len(cals["초안과 같은 정의(I≥30)"]))

    def funnel(cal, gap=40, verbose=False):
        D = E.copy()
        D["t"] = [bisect.bisect_left(cal, d) for d in D.dd]
        keep = set()
        for _, sub in D.sort_values(["t", "rn"]).groupby("cc", sort=False):
            last = None
            for rn, t in zip(sub.rn, sub.t):
                if last is None or t > last + 1 + gap:
                    keep.add(rn); last = t
        D["kept"] = D.rn.isin(keep)
        b = D[(D.d >= "2016-01-01") & (D.d <= "2025-12-31")]
        s1 = b[b.solo]; s2 = s1[s1.pct_ostk >= 0.1]; s3 = s2[s2.kept]; s4 = s3[~s3.fin]
        return D, (len(b), len(s1), len(s2), len(s3), len(s4)), s4

    for nm_, cal in cals.items():
        D, f, M = funnel(cal)
        print(f"깔때기[{nm_}] 774→단독→바닥→간격→금융 뺌 = {f} · 사건일 {M.t.nunique()} · 회사 {M.cc.nunique()}")
    cal = cals["초안과 같은 정의(I≥30)"]
    D, f, M = funnel(cal)
    chk("주 표본 깔때기 774·473·470·457·432", (774, 473, 470, 457, 432), f)
    chk("주 표본 사건일·달·회사", (336, 98, 299), (M.t.nunique(), M.d.str[:7].nunique(), M.cc.nunique()))
    chk("주 표본 연도별", [8, 8, 11, 10, 15, 18, 37, 57, 95, 173], [int((M.y == str(y)).sum()) for y in range(2016, 2026)])
    chk("주 표본 앞/뒤", (107, 325), (int((M.y <= "2022").sum()), int((M.y >= "2023").sum())))
    mk41 = (M.d >= "2023-06-26") & (M.d <= "2026-11-10")
    chk("주 표본 K41 창 안/밖", (297, 135), (int(mk41.sum()), int((~mk41).sum())))
    chk("주 표본 가진 것/새로 삼", (419, 12), (int((M.source == "held").sum()), int((M.source == "new_buy").sum())))
    chk("주 표본 코스닥/코스피", (251, 181), (int((M.mkt_then == "K").sum()), int((M.mkt_then == "Y").sum())))
    chk("주 표본 지금 상장 아님", 20, int((M.cls == "E").sum()))
    chk("금융 낱말 본체/단독", (84, 25), (int(B.fin.sum()), int((B.fin & B.solo).sum())))
    print("본체 금융 많은 순:", Counter(B[B.fin].nm).most_common(4))
    per_day = M.groupby("t").size()
    chk("주 표본 하루 2건 이상인 날", 71, int((per_day >= 2).sum()))
    chk("사건 20건 이상인 해", ["2022", "2023", "2024", "2025"], [y for y in map(str, range(2016, 2026)) if (M.y == y).sum() >= 20])
    chk("주 표본 규모 세 칸 <1·1~3·≥3", (78, 208, 146), (int((M.pct_ostk < 1).sum()), int(((M.pct_ostk >= 1) & (M.pct_ostk < 3)).sum()), int((M.pct_ostk >= 3).sum())))
    chk("주 표본 1% 이상", 354, int((M.pct_ostk >= 1).sum()))
    chk("2025 뺀 값", 259, int((M.y <= "2024").sum()))

    # 같은 날 실적·배당·밸류업(주 표본)
    oth = idx[(~idx.tn.str.startswith("[")) & (~idx.tn.str.contains("주식소각결정"))]
    kw = {"실적": r"잠정\)실적|손익구조", "배당": r"배당결정", "밸류업": r"기업가치제고"}
    flags = {}
    for name, pat in kw.items():
        s = oth[oth.tn.str.contains(pat)]
        flags[name] = set(zip(s.cc, s.d))
    M = M.copy()
    for name in kw:
        M[name] = [(c, d) in flags[name] for c, d in zip(M.cc, M.dd)]
    anyo = M[list(kw)].any(axis=1)
    chk("주 표본 같은 날 실적·배당·밸류업·하나라도·없음", (61, 56, 5, 86, 346), (int(M["실적"].sum()), int(M["배당"].sum()), int(M["밸류업"].sum()), int(anyo.sum()), int((~anyo).sum())))

    # 병기 건수
    b = D[(D.d >= "2016-01-01") & (D.d <= "2025-12-31") & (D.pct_ostk >= 0.1) & ~D.fin]
    chk("병기 1·2·3(동반 포함 전체·취득체결 동반·그 밖 동반)", (661, 137, 92), (int(b.kept.sum()), int((b.kept & (b.grp == "취득·체결")).sum()), int((b.kept & (b.grp == "그 밖")).sum())))
    chk("병기 4 금융 포함", 457, f[3])
    bs = b[b.solo]
    _, _, M120 = funnel(cal, 120); _, _, Mfirst = funnel(cal, 10 ** 6)
    chk("병기 7·8 간격 없이·120·회사 첫 공시", (445, 406, 263), (len(bs), len(M120), len(Mfirst)))

    # 2026 창에서 잴 수 있는 수(시세 끝 2026-09-11 · 대리 달력)
    end_i = cal.index("20260911")
    y26 = D[D.y == "2026"]
    can = lambda S, h: int((S.t + 1 + h <= end_i).sum())
    chk("2026 h=40 잴 수 있는 수 전체·1/1~3/5·3/6~", (341, 121, 220), (can(y26, 40), can(y26[y26.d < "2026-03-06"], 40), can(y26[y26.d >= "2026-03-06"], 40)))
    s26 = y26[y26.solo & (y26.pct_ostk >= 0.1) & y26.kept]
    chk("2026 주 조건(단독·바닥·간격) h=40", 232, can(s26, 40))
    chk("2026-09-11 뒤 접수", 265, int((y26.d > "2026-09-11").sum()))
    print("h=40 을 잴 수 있는 마지막 접수일(대리 달력):", cal[end_i - 41])

    # 같은 날 쌍
    dup = ev[ev.ex == "same_day_dup"]
    chk("같은 날 쌍 전체/본체", (8, 6), (len(dup), int((dup.d <= "2025-12-31").sum())))
    pair = dup.merge(ev[ev.ex == ""], on=["cc", "d"], suffixes=("_x", "_keep")).join(num[["n_ostk", "tot_ostk"]], on="rn_x").join(num[["n_ostk", "pct_ostk"]], on="rn_keep", rsuffix="_k")
    pair["in_main"] = pair.rn_keep.isin(M.rn)
    pair["pct_sum"] = (pair.n_ostk + pair.n_ostk_k) / pair.tot_ostk * 100
    print("같은 날 쌍(날짜 · 남긴 % · 합 % · 뺀 쪽이 큼 · 주 표본 안):",
          [(r.d, round(r.pct_ostk, 2), round(r.pct_sum, 2), bool(r.n_ostk > r.n_ostk_k), bool(r.in_main)) for r in pair.itertuples()])
    chk("뺀 쪽이 더 큰 쌍", 4, int((pair.n_ostk > pair.n_ostk_k).sum()))

    # ── 검토자가 새로 본 것(초안에 없던 숫자)
    print("\n== 검토자가 새로 센 것 ==")
    s = E[E.solo]
    a1 = s[s.k41_added.map(len) > 0]
    print(f"[가] '단독'인데 같은 날 K41 8종 B 공시가 지금 제목 [첨부추가]로 있는 사건: 전체 {len(a1)} · 본체 {int(a1.rn.isin(B.rn).sum())} · 주 표본 {int(a1.rn.isin(M.rn).sum())}"
          f" · 종류 {dict(Counter(k for x in a1.k41_added for k in x))} · 연도 {dict(Counter(a1.y))}")
    a2 = s[(s.k41_amend.map(len) > 0) & (s.k41_added.map(len) == 0)]
    print(f"[나] '단독'인데 같은 날 K41 8종의 정정·연장 B 공시만 있는 사건: 전체 {len(a2)} · 본체 {int(a2.rn.isin(B.rn).sum())} · 주 표본 {int(a2.rn.isin(M.rn).sum())}")
    # [가]를 동반으로 고쳐 센 주 표본
    E2 = E.copy(); E2["solo"] = E2.solo & (E2.k41_added.map(len) == 0)
    def funnel2(cal, gap=40):
        D2 = E2.copy(); D2["t"] = [bisect.bisect_left(cal, d) for d in D2.dd]
        D2["kept"] = D2.rn.isin(set(D[D.kept].rn))
        b2 = D2[(D2.d >= "2016-01-01") & (D2.d <= "2025-12-31")]
        s1 = b2[b2.solo]; s2 = s1[s1.pct_ostk >= 0.1]; s3 = s2[s2.kept]; s4 = s3[~s3.fin]
        return (len(b2), len(s1), len(s2), len(s3), len(s4)), s4
    f2, M2 = funnel2(cal)
    print(f"[가]를 동반으로 넣은 깔때기: {f2} · 사건일 {M2.t.nunique()} · 회사 {M2.cc.nunique()} · 앞/뒤 {(int((M2.y <= '2022').sum()), int((M2.y >= '2023').sum()))}"
          f" · 연도별 {[int((M2.y == str(y)).sum()) for y in range(2016, 2026)]}")
    # 가까운 날의 K41 공시(앞뒤 달력 N일) — 이미 본 K41 표본과 사실상 같은 사건인가
    orig = Bx[Bx.pre.isin(["", "첨부추가"])]
    byc = defaultdict(list)
    for c, d, k in zip(orig.cc, orig.d, orig.k):
        byc[c].append((dt.date(int(d[:4]), int(d[4:6]), int(d[6:])), k))
    def near(c, d, lo, hi, kinds=None):
        d0 = dt.date(int(d[:4]), int(d[4:6]), int(d[6:]))
        return any(lo <= (x - d0).days <= hi and (x - d0).days != 0 and (kinds is None or k in kinds) for x, k in byc.get(c, []))
    for lab, lo, hi in (("앞 7일(달력)", -7, -1), ("뒤 7일", 1, 7), ("앞뒤 7일", -7, 7), ("앞 30일", -30, -1)):
        n_all = sum(near(c, d, lo, hi) for c, d in zip(M.cc, M.dd))
        n_tr = sum(near(c, d, lo, hi, {K41[1]}) for c, d in zip(M.cc, M.dd))
        n_k = sum(near(c, d, lo, hi) for c, d in zip(M[mk41].cc, M[mk41].dd))
        print(f"[다] 주 표본 432 중 {lab} 안에 K41 8종 원공시: {n_all} (신탁 체결만 {n_tr}) · 그중 K41 창 안 사건 {n_k}")
    # 접수일이 거래일이 아닌 사건(달력 날짜 '같은 날'과 거래일 칸이 어긋나는 자리)
    cs = set(cal)
    off = E[~E.dd.isin(cs)]
    print(f"[라] 접수일이 대리 달력의 거래일이 아닌 깨끗한 사건: 전체 {len(off)} · 본체 {int(off.rn.isin(B.rn).sum())} · 주 표본 {int(off.rn.isin(M.rn).sum())} · 날짜 {sorted(set(off.dd))[:12]}")
    # 왼쪽 끝: 2016 첫 41거래일 안 사건(2015 사건을 모르므로 간격 규칙이 안 걸린다)
    print(f"[마] 주 표본 중 색인 시작 뒤 41거래일 안 사건: {int((M.t <= 41).sum())}")
    # 해별 사건일 수(연도 묶음 t 의 묶음 크기)
    print(f"[바] 주 표본 해별 사건일 수: {[int(M[M.y == str(y)].t.nunique()) for y in range(2016, 2026)]}")
    # 코드
    print(f"[사] 주 표본 코드 끝이 0 아님: {int((~M.code.str.endswith('0')).sum())} · 코드 출처: {dict(Counter(M.csrc))} · 종목 수 {M.code.nunique()}")
    # 표본 조건(사건일 200·사건 300)까지 남은 여유
    print(f"[아] 표본 조건까지 여유: 사건 432→300 은 {round((1 - 300 / 432) * 100, 1)}% · 사건일 336→200 은 {round((1 - 200 / 336) * 100, 1)}%")

    print("\n== 초안 숫자 대조 ==")
    bad = 0
    for name, draft, mine in CHECKS:
        same = (list(draft) == list(mine)) if isinstance(draft, (list, tuple)) else (draft == mine)
        bad += (not same)
        print(("같음 " if same else "다름 ") + f"{name}: 초안 {draft} / 내 값 {mine}")
    n_num = sum(len(d) if isinstance(d, (list, tuple)) else 1 for _, d, _ in CHECKS)
    print(f"\n대조 묶음 {len(CHECKS)}개(숫자 {n_num}개) · 다른 묶음 {bad}개 — 수익률·주가 없음 · 쓴 파일 없음 · 연 DB: pilot_retire.db · kr_events_pilot.db(mode=ro)")
    P.close(); X.close()


if __name__ == "__main__":
    main()
