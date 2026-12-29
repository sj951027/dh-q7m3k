# -*- coding: utf-8 -*-
"""g2_effect.py — 패치 D(낱말·유무상)를 넣었다면 실제 통과 종목·날에서 무엇이 바뀌었나 + 10년 월말 (2026-12-29 · 연구 전용 · 외부 호출 0 · 주가·수익 안 읽음)

등급은 make_patch_d 의 바꾼 글자를 메모리에서 붙인 운영 함수로 매긴다(운영 파일은 읽기만).
  d1 = 초안(안 풀린 동안만 위험) · alt365 = 대안(풀린 뒤에도 365일) · two = alt365 에서 '실질심사'·'파산신청' 두 낱말만(가장 단순한 고침)
사용: python -X utf8 g2_effect.py → out_g2.json
"""
import types
from gaps_lib import *
import make_patch_d as P

BASE = P.SRC.read_bytes().decode("utf-8").replace("\r\n", "\n")


def mod(edits, name, words=None):
    m = types.ModuleType(name)
    exec(compile(P.apply(BASE, edits), name, "exec"), m.__dict__)
    if words:
        m.GAP_DANGER_KEYWORDS = words
    return m


MODS = {"d1": mod(P.D1, "d1"), "alt365": mod(P.D1Y, "alt"), "two": mod(P.D1Y, "two", ["실질심사", "파산신청"])}
M2 = mod(P.D2, "d2")


def main():
    import numpy as np
    lv0, tl0 = load()
    t2c, imax = ticker_map()
    L = {k: {nm: level(nm, m) for nm in lv0} for k, m in (("d1", MODS["d1"]), ("d2", M2), ("alt365", MODS["alt365"]))}
    R = {}
    # 제목 단위: 바뀌는 것 전부
    ch = defaultdict(Counter)
    for v in tl0.values():
        for x in v:
            new = L["d1"][x[2]] if L["d1"][x[2]] != lv0[x[2]] else L["d2"][x[2]]
            if new != lv0[x[2]]:
                ch[lv0[x[2]] + " → " + new][A.split_title(x[2])[1] + (" <자회사 줄>" if x[3] else "")] += 1
    R["제목이 바뀌는 것(행 · 몸통 종류)"] = {k: [sum(c.values()), len(c)] for k, c in ch.items()}
    R["바뀌는 제목 전부"] = {k: c.most_common() for k, c in ch.items()}
    near, words = Counter(), [w for ws, _ in MODS["d1"].GAP_DANGER_RULES for w in ws]
    for v in tl0.values():
        for x in v:
            n = x[2].replace(" ", "")
            if lv0[x[2]] == L["d1"][x[2]] == "없음" and any(w in n for w in words):
                near[A.split_title(x[2])[1] + (" <자회사 줄>" if x[3] else "")] += 1
    R["낱말은 있지만 뺀 제목 전부"] = near.most_common()
    # 실제 통과
    act = [a for a in actual() if a[0] <= imax]
    s3, lve, v30 = stage3_keys(), model_keys("lowvol_scores", "lv_e"), model_keys("v3_scores", "v30")
    days = sorted({a[0] for a in act})
    keep = {cc: [x for x in v if any(L[k][x[2]] != lv0[x[2]] for k in L) or (lv0[x[2]] == "없음" and any(w in x[2].replace(" ", "") for w in words))] for cc, v in tl0.items()}
    keep = {cc: v for cc, v in keep.items() if v}

    def hits(w):
        """그 창에서 패치별로 새로 위험이 되나 — 바꾼 운영 함수에 창을 통째로 넣는다(본래 위험인 제목은 keep 에 없다)"""
        ds = [{"report_nm": x[2], "rcept_dt": x[0], "rcept_no": x[1]} for x in w]
        return {k: m.check_risk_keywords(ds)["danger_count"] > 0 for k, m in MODS.items()}
    tot, who = {k: Counter() for k in MODS}, {k: defaultdict(Counter) for k in MODS}
    warnc, warnw = Counter(), defaultdict(Counter)
    for run, m, t, nm, rl in act:
        cc = t2c.get(t)
        w = window(keep.get(cc, []), run) if cc in keep else []
        if not w:
            continue
        name = t + " " + tl0[cc][-1][5]
        hit = hits(w)
        for k, h in hit.items():
            if h:
                c = {"종목·날": 1, "본래 " + rl: 1, m: 1, "3단계": (run, t) in s3, "lv_e 채점": (run, t) in lve, "v30 채점": (run, t) in v30, "12/24": run == days[-1], "12월": run >= "20261201"}
                tot[k].update(c)
                who[k][name].update({x: c[x] for x in ("종목·날", "본래 " + rl, m, "3단계", "lv_e 채점")} | {"첫날 " + run if not who[k][name] else "_": 0})
        if any(L["d2"][x[2]] == "주의" and lv0[x[2]] == "없음" for x in w):
            warnc.update({"유무상 있는 통과": 1, rl: 1, m: 1})
            if rl == "안전" and not hit["d1"]:
                warnc.update({"안전 → 주의": 1, "안전 → 주의 · 3단계": (run, t) in s3, "안전 → 주의 · v30 채점": (run, t) in v30, "안전 → 주의 · lv_e 채점": (run, t) in lve, "안전 → 주의 · 12/24": run == days[-1]})
            warnw[name].update({rl: 1, "종목·날": 1})
    R["실제 통과"] = [len(act), len(days), days[0], days[-1], sum(a[0] == days[-1] for a in act)]
    R["통과 → 위험"] = {k: dict(v) | {"종목": len(who[k]), "하루 평균": round(v["종목·날"] / len(days), 2), "하루 평균 3단계": round(v["3단계"] / len(days), 2), "하루 평균 lv_e": round(v["lv_e 채점"] / len(days), 2)} for k, v in tot.items()}
    R["통과 → 위험 · 종목"] = {k: {n: {a: b for a, b in c.items() if b} for n, c in sorted(v.items(), key=lambda z: -z[1]["종목·날"])} for k, v in who.items()}
    R["유무상증자"] = dict(warnc) | {"종목": {k: dict(v) for k, v in warnw.items()}}
    # 10년 월말: 지금은 통과인데 D1 이면 위험이 되는 회사의 1년 안 나쁜 공시
    alive = {cc: [(x[0], x[4]) for x in v] for cc, v in tl0.items() if v and not SPAC.search(v[-1][5])}
    dang = {cc: sorted(x[0] for x in tl0[cc] if lv0[x[2]] == "위험") for cc in alive}
    bad = {cc: [(x[0], bad_kinds(x[2], lv0[x[2]], x[3]), "우려" in x[2]) for x in tl0[cc] if bad_kinds(x[2], lv0[x[2]], x[3])] for cc in alive}
    fin = {cc: min([d for d, k, _ in bad[cc] if "상폐" in k], default="99999999") for cc in alive}
    has = lambda v, lo, hi: bisect.bisect_right(v, hi) > bisect.bisect_left(v, lo)
    months = [d for y in range(2016, 2026) for m in range(1, 13) for d in [shift(f"{y + (m == 12)}{m % 12 + 1:02d}01", -1)] if "20161231" <= d <= shift(imax, -365)]
    rows, basem = [], defaultdict(lambda: [0, 0])
    for cc, al in alive.items():
        for d in months:
            if d >= fin[cc]:
                break
            i = bisect.bisect_right(al, (d, "~"))
            if not i or al[i - 1][1] not in "KY" or gap(al[i - 1][0], d) > 200 or has(dang[cc], shift(d, -365), d):
                continue
            hi = shift(d, 365)
            hb = [k for b, k, _ in bad[cc] if d < b <= hi]
            w = window(keep[cc], d) if cc in keep else []
            z = hits(w) if w else {"d1": False, "alt365": False}
            g = "초안이 막는 것" if z["alt365"] or z["d1"] else "그대로 통과"
            st = ("안 풀린 동안(d1)" if z["d1"] else "풀린 뒤(alt365 만)") if g[0] == "초" else ""
            mk = "유가" if al[i - 1][1] == "Y" else "코스닥"
            rows.append((cc, d, mk, g, st, bool(hb), any("상폐" in k for k in hb)))
            if g[0] == "그":
                basem[(mk, d)][0] += 1
                basem[(mk, d)][1] += bool(hb)

    def rate(sel):
        g = defaultdict(lambda: [0, 0, 0, 0.0])
        for r in sel:
            x, b = g[r[0]], basem[(r[2], r[1])]
            x[0] += 1; x[1] += r[5]; x[2] += r[6]; x[3] += r[5] - b[1] / b[0]
        M = np.array(list(g.values()), float)
        W = np.random.default_rng(20261229).multinomial(len(M), [1 / len(M)] * len(M), size=2000).astype(float) @ M
        q, z = 100 * W[:, 1] / W[:, 0], 100 * W[:, 3] / W[:, 0]
        f = lambda a, p: round(float(np.quantile(a, p)), 1)
        return {"회사·달": int(M[:, 0].sum()), "회사": len(M), "나쁜 공시 %": [round(100 * M[:, 1].sum() / M[:, 0].sum(), 1), f(q, .025), f(q, .975)], "난 회사": int((M[:, 1] > 0).sum()), "정리매매 회사": int((M[:, 2] > 0).sum()), "같은 달·같은 시장 통과와의 차이 %p": [round(100 * M[:, 3].sum() / M[:, 0].sum(), 1), f(z, .025), f(z, .975)]}
    T = {}
    for mk in ("유가", "코스닥", "합"):
        rr = [r for r in rows if mk in (r[2], "합")]
        T[mk + " · 그대로 통과"] = rate([r for r in rr if r[3][0] == "그"])
        for st in ("안 풀린", "풀린 뒤", ""):
            s = [r for r in rr if r[3][0] == "초" and st in r[4]]
            if s:
                T[f"{mk} · 초안이 막는 것 {('· ' + st) if st else '전체'}"] = rate(s)
    R["10년 월말 — 1년 안 나쁜 공시"] = T
    # C(무상증자 예외)와 같이 넣을 때: C 가 푸는 것 가운데 D 가 다시 막는 것
    from s3_impact import release
    c = Counter()
    for run, m, t, nm in cands():
        if run > imax or m != "kosdaq":
            continue
        w = window(tl0.get(t2c.get(t), []), run)
        if any(lv0[x[2]] == "위험" for x in w) and release(w, lv0, "R1"):
            c["C 가 푸는 종목·날"] += 1
            z = hits(window(keep.get(t2c[t], []), run))
            c["그중 d1 이 위험으로"] += z["d1"]
            c["그중 alt365 가 위험으로"] += z["alt365"]
    R["C 와의 상호작용"] = dict(c)
    (HERE / "out_g2.json").write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding="utf-8")
    for a, b in R.items():
        print("##", a)
        for k, v in (b.items() if isinstance(b, dict) else [("", b)]):
            print("  ", k, json.dumps(v, ensure_ascii=False)[:3800])


if __name__ == "__main__":
    main()
