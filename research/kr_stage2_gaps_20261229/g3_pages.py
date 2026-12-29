# -*- coding: utf-8 -*-
"""g3_pages.py — 공시 목록 둘째 쪽 실패: 노출 크기와 흔적 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)

① 목록이 최근 것부터 오는가(보관 CSV 의 danger_details 순서) ② 후보 종목·날 가운데 1년 공시가 100건을 넘는 것(색인은 B·I·D 뿐이라 '적어도')
③ 그 가운데 위험·주의 제목이 최근 100건 밖에만 있는 것 = 둘째 쪽이 실패하면 등급이 내려가는 것
④ 흔적: 실제 등급이 되감기 등급보다 가벼운 종목·날이 있나(있으면 둘째 쪽 실패를 의심) ⑤ 로그의 '확인불가' 수
사용: python -X utf8 g3_pages.py → out_g3.json
"""
import csv, glob
from gaps_lib import *


def main():
    lv, tl = load()
    t2c, imax = ticker_map()
    R = {}
    # ① 순서
    c = Counter()
    for f in glob.glob(str(REPO / "archive" / "2*" / "*" / "v2_*_filtered_all_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            for col in ("danger_details", "warning_details"):
                d = re.findall(r"\[(\d{8})\]", r[col] or "")
                if len(set(d)) > 1:
                    c["최근 것부터" if d == sorted(d, reverse=True) else "아님"] += 1
    R["① 보관 CSV 의 제목 순서(날짜가 둘 이상인 칸)"] = dict(c)
    dates = {cc: [x[0] for x in v] for cc, v in tl.items()}
    act = {(a[0], a[2]): a[4] for a in actual()}
    G = {"위험": 2, "주의": 1, "안전": 0}
    n, who, sig, day, sig2 = Counter(), defaultdict(set), Counter(), defaultdict(Counter), Counter()
    low = []
    grades = {cc: [(x[0], G.get(lv[x[2]], 0)) for x in v] for cc, v in tl.items()}
    for run, m, t, nm in cands():
        if run > imax:
            continue
        cc = t2c.get(t)
        ds = dates.get(cc, [])
        lo, hi = bisect.bisect_left(ds, shift(run, -365)), bisect.bisect_right(ds, run)
        g = [z[1] for z in grades.get(cc, [])[lo:hi]]
        full = max(g, default=0)
        n["후보 종목·날"] += 1
        a = act.get((run, t))
        if a is not None:
            sig[f"실제 {a} · 되감기 {['안전', '주의', '위험'][full]}"] += 1
            if G[a] < full:
                low.append([run, t, nm, a, full, len(g)])
        else:
            sig[f"실제 빠짐 · 되감기 {['안전', '주의', '위험'][full]}"] += 1
        if len(g) > 100:
            n["100건 넘음"] += 1
            who["100건 넘음"].add(t)
            day[run]["100건 넘음"] += 1
            head = max(g[-100:], default=0)          # 최근 100건만 보았을 때
            if full == 2 and head < 2:
                n["둘째 쪽 실패 시 위험 → 통과"] += 1
                who["둘째 쪽 실패 시 위험 → 통과"].add(t + " " + tl[cc][-1][5])
                sig2["위험이어야 · 실제 " + (a or "빠짐")] += 1
            if full == 1 and head == 0:
                n["둘째 쪽 실패 시 주의 → 안전"] += 1
                who["둘째 쪽 실패 시 주의 → 안전"].add(t + " " + tl[cc][-1][5])
                sig2["주의여야 · 실제 " + (a or "빠짐")] += 1
            n["100건 넘음 · 실제 통과"] += a is not None
        elif len(g) > 60:
            n["61~100건(다른 종류까지 더하면 넘을 수 있음)"] += 1
    R["② ③ 노출"] = dict(n) | {k + " 종목": len(v) for k, v in who.items()}
    R["③ 종목"] = {k: sorted(v) for k, v in who.items() if "실패" in k}
    last = max(day)
    R["하루"] = {"마지막 날": [last, day[last]["100건 넘음"]], "하루 평균": round(n["100건 넘음"] / len(day), 1)}
    R["④ 실제 등급 × 되감기 등급"] = dict(sorted(sig.items()))
    R["④ 실제가 더 가벼운 것"] = low
    R["④ 둘째 쪽 실패가 등급으로 드러날 수 있는 종목·날의 실제 등급"] = dict(sig2)
    # ⑤ 로그: 확인불가 수만 읽는다
    u = []
    for f in sorted(glob.glob(str(REPO / "logs" / "*_run_*.log"))):
        tx = open(f, encoding="utf-8", errors="replace").read()      # 앞쪽에 못 읽는 글자가 낀 로그가 있다(8/24~9/03)
        for a, b in re.findall(r"확인 (\d+)개 · UNKNOWN\(확인불가\) (\d+)개", tx):
            u.append((Path(f).name, int(a), int(b)))
    R["⑤ 로그의 확인불가"] = {"검사 줄": len(u), "0 이 아닌 줄": [x for x in u if x[2]], "확인불가 합": sum(x[2] for x in u), "검사 합": sum(x[1] + x[2] for x in u)}
    bd = {re.search(r"\d{8}", x[0]).group() for x in u if x[2]}
    c = Counter()
    for (run, t), a in act.items():
        if run in bd and run <= imax:
            cc = t2c.get(t)
            ds = dates.get(cc, [])
            k = bisect.bisect_right(ds, run) - bisect.bisect_left(ds, shift(run, -365))
            c["확인불가가 있던 날의 통과 종목·날"] += 1
            c["그중 100건 넘음"] += k > 100
    R["⑤ 확인불가가 있던 날"] = dict(c) | {"날": sorted(bd)}
    (HERE / "out_g3.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    for a, b in R.items():
        print("##", a, "\n  ", json.dumps(b, ensure_ascii=False)[:3000])


if __name__ == "__main__":
    main()
