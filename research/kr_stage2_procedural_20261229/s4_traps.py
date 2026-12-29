# -*- coding: utf-8 -*-
"""s4_traps.py — 함정 점검: 유가증권 정지 제목 · 숨은 감자 · 유무상증자 · 공급계약 해지 · 창 끝에서 증거가 사라지는 날 (2026-12-29 · 연구 전용)

외부 호출 0 · 주가·수익 안 읽음. 사용: python -X utf8 s4_traps.py → out_s4.json
"""
import glob, json
from collections import Counter, defaultdict
from proc_lib import *
import s1_dissect as D1
from s3_impact import release, norm, BONUS, ELEC


def main():
    lv, tl = load()
    t2c, imax = ticker_map()
    R = {}
    # ① 유가증권: 10년 색인에 '정지' 제목이 있나
    c = defaultdict(Counter)
    for v in tl.values():
        for x in v:
            n = A.squash(x[2])
            if "거래정지" in n:
                c[x[4]][lv[x[2]]] += 1
            if x[4] == "Y" and "거래정지" in n and lv[x[2]] in ("위험", "지움"):
                c["유가 " + lv[x[2]]][A.split_title(x[2])[1]] += 1
    R["거래정지 든 제목 — 시장 × 등급"] = {k: dict(v) for k, v in c.items()}
    # 보관된 실제 결과(전 종류를 받은 운영 목록)에서도 유가에 '정지' 위험이 없나
    k = Counter()
    for f in glob.glob(str(REPO / "archive" / "2*" / "*" / "v2_*_filtered_all_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if r["risk_level"] == "위험":
                mkt = "kospi" if "_kospi_" in f else "kosdaq"
                k[mkt + " 위험"] += 1
                k[mkt + " 위험 · 앞 세 제목에 거래정지"] += "거래정지" in r["danger_details"].replace(" ", "")
    R["보관된 실제 결과"] = dict(k)
    # 유가에서 지금 통과 중인데 병합·무상증자·감자·실질심사 제목이 있는 종목(코스닥만 막히는 비대칭 · 이미 있는 구멍)
    h = ro(REPO / "history.db")
    cand = [(str(r), m, str(t).zfill(6)) for r, m, t in h.execute("SELECT run_id, lower(market), ticker FROM stage1_oversold WHERE composite_score>=30") if str(r) <= imax]
    h.close()
    keep = re.compile("감자|자본감소|유무상증자|무상증자결정|정지|병합결정|실질심사|파산신청|단일판매")
    t2 = {cc: [x for x in v if lv[x[2]] != "없음" or keep.search(A.squash(x[2]))] for cc, v in tl.items()}
    pat = {"무상증자결정": "^무상증자결정", "유무상증자결정": "^유무상증자결정", "주식병합결정": "^주식병합결정", "감자결정": "^감자결정", "실질심사": "실질심사", "파산신청": "^파산신청$"}
    cnt, who = Counter(), defaultdict(set)
    tail, ytail = Counter(), set()
    hid, hid_t, old = Counter(), set(), 0
    memo = {}
    sup = defaultdict(Counter)
    for run, m, t in cand:
        cc = t2c.get(t)
        w = window(t2.get(cc, []), run)
        dang = [x for x in w if lv[x[2]] == "위험"]
        if not dang:
            for k2, p in pat.items():
                if any(not x[3] and re.search(p, A.split_title(x[2])[1]) and not re.search("해소|제외|상장유지|미해당", x[2]) for x in w):
                    cnt[(m, k2)] += 1
                    who[(m, k2)].add(t)
            continue
        # ② 앞 보고서의 20,077 과 17,935(제목에 감자·우회상장 없는 것) 안에 숨은 감자
        if all(atlas_key(x[2]) in ("halt_proc", "halt_ext_proc") for x in dang):
            old += 1
            clean = not any(re.search("감자|자본감소|우회상장|예비심사", x[2]) for x in dang)
            g = False
            for x in dang:
                if halt_reason(x[2]) == "병합·분할(전자등록)":
                    kk = (cc, x[0])
                    if kk not in memo:
                        memo[kk] = D1.true_cause(t2[cc], x[0])
                    g |= memo[kk] == "감자"
            hid["제목에 감자 없음"] += clean
            hid["그중 진짜는 감자"] += clean and g
            if clean and g:
                hid_t.add(t)
            hid["제목에 감자가 있거나 우회상장"] += not clean
        # ③ 유무상증자 결정이 창 밖으로 먼저 나가 무상증자만 남는 날
        if release(w, lv, "R1"):
            b0 = min(x[0] for x in dang)
            if any(gap(x[0], b0) in range(0, 31) and "유무상증자" in A.squash(x[2]) and x[0] < shift(run, -365) for x in t2[cc] if x[0] <= b0):
                tail["R1 로 풀리는데 유무상증자였던 종목·날"] += 1
                ytail.add(t)
            tail["R1 전체"] += 1
        for x in dang:
            if halt_reason(x[2]) == "공급계약":
                near = {A.split_title(y[2])[1][:22] for y in tl[cc] if abs(gap(x[0], y[0])) <= 3 and "공급계약" in A.squash(y[2]) and "정지" not in y[2]}
                sup[(t, x[0])].update(near)
    R["지금 통과 중 — 시장별 제목(종목·날, 종목)"] = {f"{a} · {b}": [n, len(who[(a, b)])] for (a, b), n in sorted(cnt.items())}
    R["앞 보고서 20,077 재현"] = old
    R["숨은 감자"] = dict(hid) | {"종목": len(hid_t)}
    R["창 끝 누수"] = dict(tail) | {"종목": sorted(ytail)}
    R["공급계약 정지의 짝 공시"] = dict(Counter("해지 있음" if any("해지" in k3 for k3 in v) else "체결만" if v else "짝 없음" for v in sup.values()))
    # 10년 공급계약 정지의 짝
    c = Counter()
    off = Counter()
    for cc, v in tl.items():
        for x in v:
            if x[4] == "K" and lv[x[2]] == "위험" and halt_reason(x[2]) == "공급계약":
                near = {A.squash(y[2]) for y in v if abs(gap(x[0], y[0])) <= 3 and "공급계약" in A.squash(y[2]) and "정지" not in y[2]}
                c["해지 있음" if any("해지" in n for n in near) else "체결만" if near else "짝 없음"] += 1
            if x[4] == "K" and norm(x[2]) == BONUS:
                ds = [gap(y[0], x[0]) for y in v if "유무상증자결정" in A.squash(y[2]) and abs(gap(y[0], x[0])) <= 10 and y[6] != "amend"]
                if ds:
                    off[max(ds)] += 1
    R["공급계약 정지 10년"] = dict(c)
    R["유무상증자결정 → 정지까지 날수"] = dict(sorted(off.items()))
    R["유무상증자결정 등급"] = {nm: lv[nm] for nm in sorted({x[2] for v in tl.values() for x in v if "유무상증자결정" in A.squash(x[2])})[:6]}
    # 액면병합으로 재개·결정된 전자등록 정지 사건(그때 다른 위험 제목 없음 · 스팩 뺌) 뒤 나쁜 제목
    evs = {}
    for cc, v in tl.items():
        for x in v:
            if x[4] == "K" and x[6] != "amend" and x[0] >= "20200101" and not SPAC.search(x[5]) and A.split_title(x[2])[1].startswith("주권매매거래정지(주식의병합"):
                evs[(cc, x[0])] = D1.true_cause(v, x[0]).split("(")[0]
    E = {}
    for (cc, d), k in evs.items():
        if k not in ("액면병합", "액면분할", "감자") or any(lv[x[2]] == "위험" and halt_reason(x[2]) != "병합·분할(전자등록)" for x in window(tl[cc], d)):
            continue
        for hz in (90, 180, 365):
            if shift(d, hz) > imax:
                continue
            hit = [x for x in tl[cc] if d < x[0] <= shift(d, hz) and bad_kinds(x[2], lv[x[2]], x[3])]
            e = E.setdefault(f"{'2026' if d[:4] == '2026' else '2020~2025'} · {k} · {hz}일", [0, 0, 0])
            e[0] += 1
            e[1] += bool(hit)
            e[2] += any("우려" not in x[2] for x in hit)
    R["전자등록 정지 사건 뒤 [사건, 나쁜 제목, 우려 안내를 뺀 나쁜 제목]"] = dict(sorted(E.items()))
    c = defaultdict(Counter)
    for v in tl.values():
        for x in v:
            n = A.squash(x[2])
            for k, p in (("주식병합결정", "주식병합결정"), ("시가총액 미달 안내", "시가총액"), ("주가 1,000원 미달 안내", "1,000원미달|주가미달")):
                if re.search(p, n):
                    c[k][x[0][:4]] += 1
    R["연도별 제목 행"] = {k: dict(sorted(v.items())) for k, v in c.items()}
    (HERE / "out_s4.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    for a, b in R.items():
        print("##", a, "\n  ", json.dumps(b, ensure_ascii=False))


if __name__ == "__main__":
    main()
