# -*- coding: utf-8 -*-
"""원본(out/summary.json · out/*.csv) 과 독립 재계산(independent/recalc_out.json) 맞대기.

읽기만 한다(DB 를 열지 않는다). 쓰는 곳은 이 폴더의 compare_log.txt 하나.
실행:  PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 python compare.py

맞음 기준 = 표시 자리. 두 쪽의 표시 자리가 다르면 거친 쪽 자리에서 |차| <= 반 단위 로 본다(이중 반올림 회피).
어긋남 분류: (a) 부트스트랩 구간만 다르고 '0 을 포함하는지'는 같음 · (a!) 구간이 다르고 '0 포함'도 다름 · (b) 그 밖의 실제 수치 차.
"""
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "out"
S = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
R = json.loads((HERE / "recalc_out.json").read_text(encoding="utf-8"))

EVAL_START, SPLIT = "20160104", "20210101"
HALVES = ("all", "front", "back")
COSTS = (("0.0000", "0.00%", "c000"), ("0.0025", "0.25%", "c025"), ("0.0050", "0.50%", "c050"), ("0.0080", "0.80%", "c080"))
STR = (("CUR", "current"), ("A", "A"), ("OS", "fixed_oversold"), ("LV", "fixed_lowvol"))
CAD = (("main_step5", "main_5day_8slots", "주 주기(5일·8칸)"), ("ref_step1", "reference_daily_40slots", "참고 주기(매일·40칸)"))

LINES = []
ROWS = []          # dict(sec, item, o, r, ok, gap, kind, grp)
CI_GROUPS = {}     # grp -> dict(o=[lo,hi], r=[lo,hi])


def P(s=""):
    LINES.append(s)
    print(s)


def fmt(v):
    if isinstance(v, float):
        return f"{v:.6g}"
    return str(v)


def add(sec, item, o, r, dec=None, kind="num", grp=None, note=""):
    """dec = 맞댈 표시 자리(소수 자리). None 이면 글자/정수/참거짓 그대로 비교."""
    if dec is None:
        ok = (o == r)
        gap = None if ok or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (o, r)) else abs(o - r)
    else:
        gap = abs(float(o) - float(r))
        ok = gap <= 0.5 * 10 ** (-dec) + 1e-9 if note == "half" else (round(float(o), dec) == round(float(r), dec))
    ROWS.append(dict(sec=sec, item=item, o=o, r=r, ok=ok, gap=gap, kind=kind, grp=grp))
    P(f"  {'=' if ok else 'X'} {item:<58s} 원본 {fmt(o):>12s} | 재계산 {fmt(r):>12s}" + ("" if ok else f"   <-- 차 {fmt(gap) if gap is not None else '-'}"))


def add_ci(sec, item, o, r, dec, grp):
    CI_GROUPS[grp] = dict(o=list(o), r=list(r), sec=sec, item=item)
    add(sec, item + " 하한", o[0], r[0], dec, kind="ci", grp=grp)
    add(sec, item + " 상한", o[1], r[1], dec, kind="ci", grp=grp)


def has0(ci):
    return ci[0] <= 0 <= ci[1]


def sgn(x):
    return (x > 0) - (x < 0)


def read_csv(name):
    with open(OUT / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ───────────────────────────── 1. 자료 ─────────────────────────────
P("=" * 110)
P("원본 out/summary.json  vs  독립 재계산 independent/recalc_out.json  — 항목별 맞대기")
P("=" * 110)
P("\n[1] 자료·창")
m = R["meta"]
add("자료", "종목 첫날", S["stock_first"], m["stock_first"])
add("자료", "종목 마지막 날", S["stock_last"], m["stock_last"])
add("자료", "지수 마지막 날", S["index_last"], m["kospi_last"])
add("자료", "유니버스 종목 수", S["universe"], m["n_tickers"])
add("자료", "평가 시작일", S["eval_start"], m["eval_first"])
add("자료", "마감일 상수", S["cutoff"], m["cutoff"])
for so, ro, nm in CAD:
    add("자료", f"{nm} 신호일 수(전체 자료)", S[so]["info"]["signals"], R[ro]["n_signal_days"])
    add("자료", f"{nm} 신호일 수(평가 창)", S[so]["info"]["signals_eval"], R[ro]["differ"]["all"]["signal_days_in_segment"])

# ───────────────────────────── 2. 전략별 지표 ─────────────────────────────
MET = (("total_pct", "total_pct", 2, "누적%"), ("cagr_pct", "cagr_pct", 2, "연환산%"), ("sharpe", "sharpe", 3, "샤프"),
       ("mdd_pct", "mdd_pct", 2, "최대낙폭%"), ("worst_year", "worst_year", None, "최악 연도(해)"),
       ("worst_year_pct", "worst_year_pct", 2, "최악 연도%"), ("turnover_per_year", "turnover_per_year", 3, "회전율/년"),
       ("days", "n_days", None, "거래일 수"))
for so, ro, nm in CAD:
    for co, cr, _ in COSTS:
        P(f"\n[2] {nm} · 비용 {cr} · 전략별 지표")
        for h in HALVES:
            for s_o, s_r in STR:
                o = S[so]["by_cost"][co]["metrics"][s_o][h]
                r = R[ro]["costs"][cr][h]["strategies"][s_r]
                for ko, kr, dec, lab in MET:
                    add("전략 지표", f"{h:5s} {s_o:3s} {lab}", o[ko], r[kr], dec)
                yo, yr = o["by_year_pct"], r["year_returns_pct"]
                if set(yo) != set(yr):
                    add("연도별 수익", f"{h:5s} {s_o:3s} 연도 목록", sorted(yo), sorted(yr))
                for y in sorted(set(yo) & set(yr)):
                    add("연도별 수익", f"{h:5s} {s_o:3s} {y}년%", yo[y], yr[y], 2)

# ───────────────────────────── 3. A − 현행 ─────────────────────────────
def cmp_diff(sec, tag, o, r):
    add(sec, f"{tag} 연 %p", o["d_ann_pct"], r["diff_pp"], 3)
    add_ci(sec, f"{tag} 월 블록 95%", o["d_ci"], r["ci_month"], 3, f"{sec}|{tag}|월")
    add_ci(sec, f"{tag} 분기 블록 95%", o["d_ci_quarter_block"], r["ci_quarter"], 3, f"{sec}|{tag}|분기")
    add(sec, f"{tag} 샤프 차", o["d_sharpe"], r["sharpe_diff"], 3)
    add_ci(sec, f"{tag} 샤프 차 월 블록", o["d_sharpe_ci"], r["sharpe_ci_month"], 3, f"{sec}|{tag}|샤프")
    add(sec, f"{tag} 최대낙폭 차 %p", o["d_mdd_pct"], r["mdd_diff_pp"], 2)
    add(sec, f"{tag} 최악 연도 차 %p", o["d_worst_year_pct"], r["worst_year_diff_pp"], 2)
    add(sec, f"{tag} A 최악 연도(해)", o["worst_year_a"], r["worst_year_A"])
    add(sec, f"{tag} 현행 최악 연도(해)", o["worst_year_b"], r["worst_year_current"])
    add(sec, f"{tag} 누적 차 %p", o["d_total_pct"], r["total_diff_pp"], 2)
    add(sec, f"{tag} 가장 크게 기여한 달", o["top_month"], r["drop_month"])
    add(sec, f"{tag} 그 달 뺀 연 %p", o["d_ann_ex_top_month_pct"], r["diff_pp_ex_top_month"], 3)


for so, ro, nm in CAD:
    for co, cr, _ in COSTS:
        P(f"\n[3] {nm} · 비용 {cr} · A − 현행")
        for h in HALVES:
            cmp_diff(f"A−현행 {nm}", f"{cr} {h:5s}", S[so]["by_cost"][co]["A_vs_CUR"][h], R[ro]["costs"][cr][h]["A_minus_current"])
    P(f"\n[3] {nm} · 상계 없음(비용 0.50%) · A − 현행")
    for h in HALVES:
        cmp_diff(f"상계 없음 {nm}", f"{h:5s}", S[so]["no_netting_reference_cost_main"][h], R[ro]["no_offset_0.50%"][h])

# ───────────────────────────── 4. 갈린 신호일 · 켜짐 일수 · 참고 ─────────────────────────────
P("\n[4] 두 스위치가 갈린 신호일 · 연속 구간")
for so, ro, nm in CAD:
    i, d = S[so]["info"], R[ro]["differ"]
    add("갈린 신호일", f"{nm} 갈린 신호일 all", i["differ_days"], d["all"]["differ_signal_days"])
    add("갈린 신호일", f"{nm} 갈린 신호일 front", i["differ_days_front"], d["front"]["differ_signal_days"])
    add("갈린 신호일", f"{nm} 갈린 신호일 back", i["differ_days_back"], d["back"]["differ_signal_days"])
    for h in HALVES:
        add("갈린 신호일", f"{nm} 연속 구간 {h}", i["differ_episodes"][h], d[h]["runs"])
    add("과매도 고른 횟수", f"{nm} 현행 과매도 고른 신호일(평가 창)", i["os_days_CUR"], R[ro]["picks_in_eval"]["current"]["os"])
    add("과매도 고른 횟수", f"{nm} A 과매도 고른 신호일(평가 창)", i["os_days_A"], R[ro]["picks_in_eval"]["A"]["os"])

P("\n[4] 켜짐 일수(평가 창)")
sd, od = S["state_days"], R["on_days_eval_window"]
add("켜짐 일수", "평가 창 거래일 수", sd["eval_days"], od["all"]["days"])
add("켜짐 일수", "현행 켜짐 all", sd["on_CUR"], od["all"]["current_on"])
add("켜짐 일수", "A 켜짐 all", sd["on_A"], od["all"]["A_on"])

P("\n[4] 참고: 옛 바구니 중 거래 없던 비중 평균(%) · 저변동 정지 종목 비율(%)  (원본은 비율 5자리 → % 3자리로 환산, 같은 정밀도)")
for so, ro, nm in CAD:
    for s_o, s_r in STR:
        add("참고 무거래 비중", f"{nm} {s_o} 옛 바구니 무거래 비중%", round(S[so]["info"]["stuck_weight_mean"][s_o] * 100, 3),
            R[ro]["stale_old_weight_mean_pct"][s_r], 3)
add("참고 정지 비율", "주 주기 저변동 정지 종목 비율%", round(S["main_step5"]["info"]["lv_stale_share_mean"] * 100, 3),
    R["lowvol_halted_share_mean_pct_main_grid"], 3)

P("\n[4] 참고 4번: 갈린 신호일의 40일 수익(원본 2자리 · 재계산 3자리 → 2자리에서 반 단위 허용)")
for h in HALVES:
    o, r = S["differ_days_forward_reference"][h], R["ref4_differ_days_forward_main_grid"][h]
    add("참고 4번", f"{h:5s} 줄 수", o["n"], r["n"])
    add("참고 4번", f"{h:5s} 달 수", o["months"], r["n_months"])
    add("참고 4번", f"{h:5s} 과매도 40일%", o["os40"], r["oversold_40d_pct"], 2, note="half")
    add("참고 4번", f"{h:5s} 저변동 40일%", o["lv40"], r["lowvol_40d_pct"], 2, note="half")
    add("참고 4번", f"{h:5s} 과매도−저변동 %p", o["os_minus_lv"], r["os_minus_lv_pp"], 2, note="half")

# ───────────────────────────── 5. 판정 ─────────────────────────────
P("\n[5] 판정(주 주기 · 0.50%)")
j, q = S["judge"], R["judgement"]
KMAP = (("k1_both_halves_return", "k1"), ("k2_ci_lower_above_0_month_and_quarter", "k2"), ("k3_all_costs_same_sign", "k3"),
        ("k4_both_halves_sharpe", "k4"), ("k5_mdd_worstyear_not_worse", "k5"), ("k6_daily_cadence_same_sign", "k6"))
for ko, kr in KMAP:
    add("판정 조건", f"조건 {kr}", j["conditions"][ko], q["conditions"][kr], kind="cond")
add("판정", "판정", j["verdict"], q["verdict"], kind="cond")
add("판정", "꼬리표", j["tag"], q["tag"], kind="cond")
add("판정", "결론 문장", j["sentence"], q["conclusion_sentence"], kind="cond")
dc = j["decomp_all_pct_per_year"]
add("분해", "비용 0% 전체 A−현행(바구니 차이) %p", dc["gross_diff"], q["basket_diff_cost0_all_pp"], 3)
add_ci("분해", "바구니 차이 월 블록 95%", dc["gross_ci"], q["basket_diff_cost0_ci_month"], 3, "분해|바구니")
add("분해", "비용 효과(전체) %p", dc["cost_effect"], q["cost_effect_pp_all"], 3)
add("분해", "비용 0.50% 전체 A−현행 %p", dc["net_diff"], R["main_5day_8slots"]["costs"]["0.50%"]["all"]["A_minus_current"]["diff_pp"], 3)

N_DIRECT = len(ROWS)

# ───────────────────────────── 6. 원본 CSV 에서 꺼낸 값(요약에 없는 것) ─────────────────────────────
P("\n[6] 원본 out/*.csv 에서 다시 꺼낸 값 vs 재계산 (summary.json 에는 없고 재계산에만 있는 것 — '파생'으로 따로 센다)")
nav = {so: read_csv(f"nav_{so}.csv") for so, _, _ in CAD}
dates = [row[""] for row in nav["main_step5"]]
ev = [k for k, d in enumerate(dates) if d >= EVAL_START]
seg = {"all": ev, "front": [k for k in ev if dates[k] < SPLIT], "back": [k for k in ev if dates[k] >= SPLIT]}
for h in ("front", "back"):
    add("파생 켜짐 일수", f"{h} 거래일 수", len(seg[h]), od[h]["days"])
    add("파생 켜짐 일수", f"{h} 현행 켜짐", sum(int(nav["main_step5"][k]["on_CUR"]) for k in seg[h]), od[h]["current_on"])
    add("파생 켜짐 일수", f"{h} A 켜짐", sum(int(nav["main_step5"][k]["on_A"]) for k in seg[h]), od[h]["A_on"])

sigs = {so: read_csv(f"signals_{so}.csv") for so, _, _ in CAD}
for so, ro, nm in CAD:
    fl = [row["kind_CUR"] != row["kind_A"] for row in sigs[so]]
    runs = sum(1 for t in range(len(fl)) if fl[t] and (t == 0 or not fl[t - 1]))
    w = R[ro]["differ"]["whole_data_incl_warmup"]
    add("파생 갈린 신호일", f"{nm} 준비 구간 포함 갈린 신호일", sum(fl), w["differ_signal_days"])
    add("파생 갈린 신호일", f"{nm} 준비 구간 포함 연속 구간", runs, w["runs"])

P("\n  원본 nav CSV(8자리 반올림)로 다시 낸 A − 현행 연 %p  vs  재계산 반올림 전 값  (CSV 반올림 오차가 있어 3자리 비교 + 차 크기)")
UNR = R["unrounded"]
maxgap = 0.0
nav_d = {}
for so, ro, nm in CAD:
    rows = nav[so]
    for co, cr, cc in COSTS:
        a = [float(x[f"A_{cc}"]) for x in rows]
        c = [float(x[f"CUR_{cc}"]) for x in rows]
        for h in HALVES:
            ix = seg[h]
            d = [math.log(a[k] / a[k - 1]) - math.log(c[k] / c[k - 1]) for k in ix]
            o = sum(d) / len(d) * 25200.0
            r = UNR[ro]["costs"][cr][h]["A_minus_current"]["diff_pp"]
            nav_d[(so, cr, h)] = (o, r)
            maxgap = max(maxgap, abs(o - r))
            add("파생 A−현행(반올림 전)", f"{nm} {cr} {h:5s} 연 %p", o, r, 3)
P(f"  → 가장 큰 차 = {maxgap:.2e} %p")
for so, ro, nm in CAD:
    for h in HALVES:
        o = nav_d[(so, "0.50%", h)][0] - nav_d[(so, "0.00%", h)][0]
        add("파생 비용 효과", f"{nm} 비용 효과 {h:5s} %p", o, R[ro]["cost_effect_pp"][h], 3)

# 원인 확인: 참고 주기 무거래 비중 — 표본을 '매수일이 평가 창 안'으로 바꾸면 재계산 값이 되는가
P("\n  원인 확인(무거래 비중): 원본 signals CSV 로 평균을 두 가지 표본으로 다시 냄 — (가) 신호일 >= 평가 시작(원본 방식) · (나) 매수일 >= 평가 시작(재계산 방식)")
for so, ro, nm in CAD:
    for s_o, s_r in STR:
        va = [float(x[f"stuck_{s_o}"]) for x in sigs[so] if x["date"] >= EVAL_START]
        vb = [float(x[f"stuck_{s_o}"]) for x in sigs[so] if x["entry"] >= EVAL_START]
        P(f"    {nm} {s_o:3s}  (가) n={len(va)} 평균 {sum(va) / len(va) * 100:.6f}%  (나) n={len(vb)} 평균 {sum(vb) / len(vb) * 100:.6f}%"
          f"   | 원본 {S[so]['info']['stuck_weight_mean'][s_o] * 100:.3f}% · 재계산 {R[ro]['stale_old_weight_mean_pct'][s_r]:.3f}%")

# ───────────────────────────── 7. 부호 ─────────────────────────────
P("\n[7] A − 현행 부호 (원본 표시값 · 원본 nav CSV 로 다시 낸 값 · 재계산 반올림 전 값)")
sign_n = sign_ok = 0
for so, ro, nm in CAD:
    for co, cr, _ in COSTS:
        for h in HALVES:
            o_disp = S[so]["by_cost"][co]["A_vs_CUR"][h]["d_ann_pct"]
            o_nav, r_raw = nav_d[(so, cr, h)]
            ok = sgn(o_nav) == sgn(r_raw) and (o_disp == 0 or sgn(o_disp) == sgn(r_raw))
            sign_n += 1; sign_ok += ok
            P(f"  {'=' if ok else 'X'} {nm} {cr} {h:5s}  원본 표시 {o_disp:+.3f} · 원본 CSV {o_nav:+.6f} · 재계산 {r_raw:+.6f}")
    for h in HALVES:
        o_disp = S[so]["no_netting_reference_cost_main"][h]["d_ann_pct"]
        r_raw = UNR[ro]["no_offset_0.50%"][h]["diff_pp"]
        ok = sgn(o_disp) == sgn(r_raw)
        sign_n += 1; sign_ok += ok
        P(f"  {'=' if ok else 'X'} {nm} 상계 없음 {h:5s}  원본 표시 {o_disp:+.3f} · 재계산 {r_raw:+.6f}")
# 샤프 차 부호(k4 에 쓰임)
for so, ro, nm in CAD:
    for co, cr, _ in COSTS:
        for h in HALVES:
            o_disp = S[so]["by_cost"][co]["A_vs_CUR"][h]["d_sharpe"]
            r_raw = UNR[ro]["costs"][cr][h]["A_minus_current"]["sharpe_diff"]
            ok = (o_disp == 0 and abs(r_raw) < 0.0005) or sgn(o_disp) == sgn(r_raw)
            sign_n += 1; sign_ok += ok
            if not ok or (so == "main_step5" and cr == "0.50%"):
                P(f"  {'=' if ok else 'X'} {nm} {cr} {h:5s} 샤프 차  원본 표시 {o_disp:+.3f} · 재계산 {r_raw:+.6f}")
P(f"  → 부호 비교 {sign_n}건 중 같음 {sign_ok}건 (수익 차 30건 + 샤프 차 24건)")

# ───────────────────────────── 8. 집계 ─────────────────────────────
P("\n" + "=" * 110)
P("집계")
P("=" * 110)
direct, derived = ROWS[:N_DIRECT], ROWS[N_DIRECT:]
for nm, rows in (("두 파일에 모두 있는 값(직접 비교)", direct), ("원본 CSV 에서 꺼내 맞댄 값(파생)", derived)):
    P(f"{nm}: 비교 {len(rows)}건 · 같음 {sum(x['ok'] for x in rows)}건 · 다름 {sum(not x['ok'] for x in rows)}건")
P("\n절별(직접 비교):")
secs = []
for x in direct:
    if x["sec"] not in secs:
        secs.append(x["sec"])
for s in secs:
    rs = [x for x in direct if x["sec"] == s]
    P(f"  {s:<32s} 비교 {len(rs):4d} · 같음 {sum(x['ok'] for x in rs):4d} · 다름 {sum(not x['ok'] for x in rs):3d}")

core = [x for x in direct if x["sec"] in ("전략 지표", "연도별 수익") or (x["kind"] == "num" and (x["sec"].startswith("A−현행") or x["sec"].startswith("상계 없음")))]
P(f"\n핵심 수치(전략별 누적·연환산·샤프·최대낙폭·최악 연도·회전율·연도별 수익 + A−현행 점 추정 전부, 구간 제외): "
  f"비교 {len(core)} · 같음 {sum(x['ok'] for x in core)} · 다름 {sum(not x['ok'] for x in core)}")
cond = [x for x in direct if x["kind"] == "cond"]
P(f"판정(조건 여섯 · 판정 · 꼬리표 · 결론 문장): 비교 {len(cond)} · 같음 {sum(x['ok'] for x in cond)}")
P(f"부호: 비교 {sign_n} · 같음 {sign_ok}")

# 구간
P("\n부트스트랩 구간(월·분기·샤프): 구간 단위 집계")
n_same = n_a = n_flip = 0
flips, a_list = [], []
for g, v in CI_GROUPS.items():
    rows = [x for x in ROWS if x["grp"] == g]
    same = all(x["ok"] for x in rows)
    if same:
        n_same += 1
    elif has0(v["o"]) == has0(v["r"]):
        n_a += 1; a_list.append((g, v))
    else:
        n_flip += 1; flips.append((g, v))
P(f"  구간 {len(CI_GROUPS)}개 · 값까지 같음 {n_same} · (a) 값은 다르나 '0 포함' 같음 {n_a} · (a!) '0 포함'이 다름 {n_flip}")
for so, ro, nm in CAD:
    gs = [g for g in CI_GROUPS if nm in g]
    P(f"    {nm}: 구간 {len(gs)}개 중 값까지 같음 {sum(all(x['ok'] for x in ROWS if x['grp'] == g) for g in gs)}")

P("\n어긋남 목록")
P("-" * 110)
P("(a) 부트스트랩 구간만 다르고 '0 을 포함하는지'는 같은 것:")
for g, v in a_list:
    gap = max(abs(v["o"][0] - v["r"][0]), abs(v["o"][1] - v["r"][1]))
    P(f"   {g:<58s} 원본 {v['o']} | 재계산 {v['r']} | 가장 큰 차 {gap:.3f} | 0 포함 {has0(v['o'])}")
P("(a!) 구간이 다르고 '0 을 포함하는지'도 다른 것:")
for g, v in flips:
    gap = max(abs(v["o"][0] - v["r"][0]), abs(v["o"][1] - v["r"][1]))
    P(f"   {g:<58s} 원본 {v['o']} (0 포함 {has0(v['o'])}) | 재계산 {v['r']} (0 포함 {has0(v['r'])}) | 가장 큰 차 {gap:.3f}")
if not flips:
    P("   없음")
P("(b) 구간이 아닌 값의 실제 차이:")
bl = [x for x in ROWS if not x["ok"] and x["kind"] != "ci"]
for x in bl:
    P(f"   [{x['sec']}] {x['item']:<50s} 원본 {fmt(x['o'])} | 재계산 {fmt(x['r'])} | 차 {fmt(x['gap']) if x['gap'] is not None else '-'}")
if not bl:
    P("   없음")

P("\n맞대지 못한 것(한쪽에만 있거나 정의가 다른 값):")
P("   - 참고 4번의 구간: 원본은 '과매도−저변동 차'의 구간 하나(ci), 재계산은 과매도·저변동 각각의 구간 둘 — 같은 양이 아니라 비교 불가.")
for h in HALVES:
    o, r = S["differ_days_forward_reference"][h], R["ref4_differ_days_forward_main_grid"][h]
    P(f"       {h:5s} 원본 차 구간 {o['ci']} | 재계산 과매도 {r['oversold_ci']} · 저변동 {r['lowvol_ci']}")
P("   - 원본에만: kind_changes_CUR/A(고른 쪽이 바뀐 횟수) · pos_share(참고 4번 양수 비율) · months(달 수, 구간별) · 참고 주기 lv_stale_share_mean.")
P("   - 재계산에만: 자격 종목 수 최소/최대 · conclusion_case · events_runs_all · 종목 수 기준 picks 의 lv 쪽.")

P("\n원인(recalc.py · switch_money.py · PREREGISTER.md 를 같이 읽고 확인)")
P("-" * 110)
P("1) 참고 주기의 부트스트랩 구간 45개(a 43 + a! 2): 난수 호출 순서 차이뿐. 점 추정은 전부 같다.")
P("   원본 forward_reference 는 참고 4번에서 구간마다 '과매도−저변동 차'에 block_ci 를 1번(전체·앞·뒤 = 3번) 부른다.")
P("   재계산 ref4 는 과매도·저변동 각각에 1번씩(= 6번) 부른다. 그래서 참고 4번 뒤의 난수 흐름이 달라져 참고 주기 구간이 전부 다르다.")
P("   글(§3-4)은 '과매도·저변동 바구니 40일 수익과 월 블록 구간'이라고만 적어 무엇의 구간인지·몇 번 부르는지 없다 → 글이 모호.")
P("   주 주기(참고 4번 앞)의 구간 45개 + 분해 1개는 값까지 같다.")
P("   (a!) 둘은 하한이 0 바로 옆(원본 +0.008 / +0.027 · 재계산 −0.025 / −0.031)이라 난수 흐름에 따라 0 을 넘나든 것 — 둘 다 판정에 안 쓰는 값(참고 주기 비용 0% 앞 절반 · 참고 주기 상계 없음 앞 절반).")
P("2) (b) 참고 주기 과매도 고정의 옛 바구니 무거래 비중 1.092 vs 1.093: 표본 한 줄 차이 + 반올림 경계.")
P("   원본은 '신호일 >= 평가 시작'(2,646줄), 재계산은 '매수일 >= 평가 시작'(2,647줄 — 신호 2015-12-30 · 매수 2016-01-04 한 줄이 더 들어감).")
P("   글(§3-4)은 '교체일에 … 비중의 평균(전략별)'이라고만 적어 어느 날짜로 평가 창을 자르는지 없다 → 글이 모호(회전율은 §3-1 이 '매수일이 구간 안'이라고 적어 재계산 쪽 읽기가 그 문장과는 맞는다).")
P("3) (b) 저변동 정지 종목 비율 0.383 vs 0.405: 분모 차이.")
P("   원본은 매수일에 살 수 있는 종목(pick['LV'] = 바구니 & 매수 가능)만 센다. 재계산은 거르기 전 저변동 바구니 전체를 센다.")
P("   글 §2 는 '저변동 바구니 = 분위 이하 자격 종목', '실제로 사는 종목 = 바구니 중 매수일에 거래 있는 것'으로 둘을 나눠 부르고, §3-4 는 '저변동 바구니 중 …'이라고 적었다")
P("   → 글자 그대로는 재계산 쪽, 원본이 글에서 벗어남(판정에 안 쓰는 참고 값).")
vlog = HERE / "verify_causes_log.txt"
if vlog.exists():
    P("\n원인 검증 실행 결과(verify_causes.py — recalc.py 를 불러 두 군데만 원본 방식으로 바꿔 다시 돌림):")
    for ln in vlog.read_text(encoding="utf-8").splitlines():
        P("   " + ln)

(HERE / "compare_log.txt").write_text("\n".join(LINES) + "\n", encoding="utf-8")
