# -*- coding: utf-8 -*-
"""t2_stage2_replay.py — stage2 위험 낱말 점검: 구멍 재현 · 새 깃발 대조 · 후보 되감기 (2026-12-29 · 연구 전용)

지키는 것: 외부 호출 0(requests.get 을 막아 둔다) · 시세·수익·모델 점수를 읽지 않음 · 운영 파일은 읽기만 · 출력은 이 폴더에만.
낱말 규칙은 옮겨 적지 않고 운영 함수 check_risk_keywords 를 그대로 부른다. 패치본은 patch_stage2_risk_flags_new.py 가 만든 글을 메모리에서 실행한다.

되감기: history.db 의 stage1_oversold(그날 후보 = composite_score 30 이상)마다 앞 365일 공시 제목을 색인에서 모아 규칙을 돌린다.
  색인은 B·I·D 종류만 있다(운영은 전 종류를 받는다). 그래서 실제 기록(archive 의 filtered_all · DB 의 stage2_filtered)과 먼저 맞춰 본다.
사용: python -X utf8 t2_stage2_replay.py
"""
import bisect, csv, datetime as dt, glob, json, os, random, re, sqlite3, sys, types
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
KR = REPO / "research" / "kr_events_20261227"
sys.path[:0] = [str(REPO), str(KR), str(HERE)]
import requests  # noqa: E402


def _blocked(*a, **k):
    raise RuntimeError("외부 호출 금지")


requests.get = requests.post = requests.Session.request = _blocked
import atlas_lib as A  # noqa: E402
import patch_stage2_risk_flags_new as P  # noqa: E402


def load(text, name):
    m = types.ModuleType(name)
    m.__file__ = name
    exec(compile(text, name, "exec"), m.__dict__)
    return m


_, BASE_T, A_T, AB_T = P.build()
S0, S1, S2 = load(BASE_T, "stage2_base"), load(A_T, "stage2_a"), load(AB_T, "stage2_ab")


def ro(p):
    c = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    c.execute("PRAGMA query_only=ON")
    return c


def level(mod, nm):
    r = mod.check_risk_keywords([{"report_nm": nm, "rcept_dt": "", "rcept_no": "x"}])
    return "위험" if r["danger_count"] else "주의" if r["warning_count"] else "지움" if r["fp_avoided_count"] else "없음"


def shift(ymd, n):
    return (dt.datetime.strptime(ymd, "%Y%m%d") + dt.timedelta(days=n)).strftime("%Y%m%d")


def pct(a, b):
    return round(100 * a / b, 2) if b else None


SPAC = re.compile(r"기업인수목적|스팩|SPAC", re.I)


def main():
    res = {}
    con = A.con()
    titles = con.execute("SELECT nm, COUNT(*) FROM t GROUP BY nm").fetchall()
    L0 = {nm: level(S0, nm) for nm, _ in titles}
    L1 = {nm: level(S1, nm) for nm, _ in titles}
    L2 = {nm: level(S2, nm) for nm, _ in titles}
    MINE = {nm: S2.mine_flag(nm) for nm, _ in titles}
    res["title_level_all"] = {"제목 종류": len(titles), "행(지금 규칙)": dict(sum((Counter({L0[nm]: n}) for nm, n in titles), Counter())),
                              "B 를 얹어 등급이 바뀐 제목(0 이어야)": sum(L1[nm] != L2[nm] for nm, _ in titles)}

    # ---- 1. '정지해제' 구멍 ----
    g8 = A.load_rules(str(KR / "atlas" / "rules_g08b_distress.json"))
    c8 = A.classify(g8)
    df = A.clean_orig(c8["delist_final"])
    res["hole_repro"] = {"정리매매·상폐 확정 깨끗한 원공시": len(df), "지금 규칙이 지우는 것": sum(L0[r["nm"]] == "지움" for r in df), "A 뒤 지우는 것": sum(L1[r["nm"]] == "지움" for r in df), "A 뒤 위험": sum(L1[r["nm"]] == "위험" for r in df)}
    res["_hole_days"] = None
    ch = [(nm, n) for nm, n in titles if L0[nm] != L1[nm]]
    res["A_changed_titles"] = {"제목 종류": len(ch), "행": sum(n for _, n in ch), "목록": [[" ".join(nm.split()), n, L0[nm], L1[nm]] for nm, n in sorted(ch, key=lambda x: -x[1])]}
    kept = [(nm, n) for nm, n in titles if "정지해제" in nm.replace(" ", "") and L1[nm] == "지움"]
    res["A_still_forgiven"] = {"제목 종류": len(kept), "행": sum(n for _, n in kept), "상위": [[" ".join(nm.split()), n] for nm, n in sorted(kept, key=lambda x: -x[1])[:70]]}

    # ---- 2. 지금 규칙이 놓치는 / 엇나가는 묶음 ----
    tab = {}
    for st in g8["subtypes"]:
        rs = A.clean_orig(c8.get(st["key"], []))
        if rs:
            tab[st["key"]] = {"역할": st["role"], "깨끗": len(rs), "지금": dict(Counter(L0[r["nm"]] for r in rs)), "깃발": dict(Counter(MINE[r["nm"]] or "-" for r in rs))}
    res["by_subtype"] = tab
    want = {"unf_notice": "unf_notice", "unf_desig": "unf_desig", "audit_delay": "audit_delay"}
    key_of = {r["rno"]: k for k, rs in c8.items() for r in rs}
    hits = [dict(zip(("rno", "nm", "dt", "cc", "name", "mkt", "sub", "hk"), x)) for x in con.execute("SELECT rno, nm, dt, cc, name, mkt, sub, hk FROM t") if MINE[x[1]]]
    conf = Counter((MINE[h["nm"]], key_of.get(h["rno"], "(규칙 밖)")) for h in hits)
    res["mine_vs_atlas"] = [[a, b, n] for (a, b), n in sorted(conf.items(), key=lambda x: -x[1])]
    res["mine_missed"] = {k: Counter(" ".join(r["nm"].split()) for r in c8[k] if MINE[r["nm"]] != want[k]).most_common(25) for k in want}
    res["mine_rows"] = {k: {"행": sum(MINE[h["nm"]] == k for h in hits), "원공시": sum(MINE[h["nm"]] == k and h["hk"] in ("orig", "attach_add") for h in hits),
                            "깨끗(코넥스 뺌)": sum(MINE[h["nm"]] == k and h["hk"] in ("orig", "attach_add") and h["mkt"] != "N" and not h["sub"] for h in hits)} for k in want}
    rnd = random.Random(20261229)
    samp = []
    for k in want:
        for m in ("Y", "K"):
            pool = sorted((h for h in hits if MINE[h["nm"]] == k and h["mkt"] == m), key=lambda h: h["rno"])
            samp += [[k, m, h["dt"], h["name"], " ".join(h["nm"].split())] for h in rnd.sample(pool, min(20, len(pool)))]
    res["mine_sample"] = samp

    # ---- 3. 회사 시간표 ----
    tl = defaultdict(list)
    for cc, day, nm in con.execute("SELECT cc, dt, nm FROM t"):
        if L0[nm] != "없음" or L1[nm] != "없음" or MINE[nm]:
            tl[cc].append((day, nm))
    for v in tl.values():
        v.sort()
    idx = ro(KR / "kr_events_pilot.db")
    t2c = {}
    for cc, s, last in idx.execute("SELECT corp_code, stock_code, MAX(rcept_dt) FROM filing_index WHERE stock_code<>'' GROUP BY corp_code, stock_code ORDER BY 3"):
        t2c[s.strip()] = cc
    imax = idx.execute("SELECT MAX(rcept_dt) FROM filing_index").fetchone()[0]
    idx.close()
    for r in csv.DictReader(open(REPO / "dart_cache" / "corp_code.csv", encoding="utf-8-sig")):
        t2c[r["stock_code"].zfill(6)] = r["corp_code"]

    def state(cc, day):
        """그날까지 365일 — (지금 등급, A 등급, 새 깃발 집합, 절차성 정지만으로 위험인가)"""
        v = tl.get(cc, ())
        lo, hi = bisect.bisect_left(v, (shift(day, -365), "")), bisect.bisect_right(v, (day, "\uffff"))
        nms = [nm for _, nm in v[lo:hi]]
        a0 = {L0[n] for n in nms}
        a1 = {L1[n] for n in nms}
        lv = lambda s: "위험" if "위험" in s else "주의" if "주의" in s else "안전"
        dang = [n for n in nms if L0[n] == "위험"]
        return lv(a0), lv(a1), {MINE[n] for n in nms if MINE[n]}, bool(dang) and all(PROC(n) for n in dang) and ("순수" if not any(re.search("감자|자본감소|우회상장|예비심사", n) for n in dang) else "섞임")

    proc_pats = [p for st in g8["subtypes"] if st["key"] in ("halt_proc", "halt_ext_proc", "resume_proc") for p in st["_inc"]]

    def PROC(nm):
        b = A.split_title(nm)[1]
        k = A.match_body(g8, "I", b)
        return k in ("halt_proc", "halt_ext_proc")

    h = ro(REPO / "history.db")
    cand = defaultdict(list)
    for run, m, t, name in h.execute("SELECT run_id, lower(market), ticker, name FROM stage1_oversold WHERE composite_score>=30"):
        cand[(str(run), m)].append((str(t).zfill(6), name or ""))
    safe = defaultdict(set)
    for run, m, t in h.execute("SELECT run_id, lower(market), ticker FROM stage2_filtered"):
        safe[(str(run), m)].add(str(t).zfill(6))
    h.close()

    # 구멍이 실제로 회사를 놓치게 했나 — 정리매매 (회사,날)마다 앞 365일을 통째로 보면
    hdays = {(r["cc"], r["dt"]) for r in df if L0[r["nm"]] != L1[r["nm"]]}
    hs = Counter(state(cc, day)[:2] for cc, day in hdays)
    del res["_hole_days"]
    res["hole_company_days"] = {"정리매매 등으로 풀린 (회사,날)": len(hdays), "지금 규칙으로도 이미 위험": sum(n for (a, b), n in hs.items() if a == "위험"), "A 를 넣어야 위험": sum(n for (a, b), n in hs.items() if a != "위험" and b == "위험")}

    # 3-1. 재현 충실도 — 보관된 filtered_all(실제 등급)
    fid, bad = Counter(), []
    for f in sorted(glob.glob(str(REPO / "archive" / "2*" / "*" / "v2_*_filtered_all_*.csv"))):
        run = Path(f).parts[-3]
        if run > imax:
            continue
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if r["dart_status"] == "UNKNOWN":
                continue
            mine = state(r["corp_code"].zfill(8), run)[0]
            fid[(r["risk_level"], mine)] += 1
            if (r["risk_level"] == "위험") != (mine == "위험") and len(bad) < 40:
                bad.append([run, r["ticker"], r["name"], r["risk_level"], mine, r["danger_details"][:120]])
    res["fidelity_archive"] = {"칸(실제, 재생)": [[a, b, n] for (a, b), n in sorted(fid.items())], "위험 여부 일치 %": pct(sum(n for (a, b), n in fid.items() if (a == "위험") == (b == "위험")), sum(fid.values())), "어긋난 예": bad}

    # 3-2. 전 기간 되감기
    tot, runs = Counter({"A 로 등급 바뀜": 0}), defaultdict(Counter)
    comp = defaultdict(set)
    agree, miss = Counter(), Counter()
    for (run, m), lst in sorted(cand.items()):
        if run > imax:
            continue
        for t, name in lst:
            cc = t2c.get(t)
            if not cc:
                tot["회사 못 찾음"] += 1
                continue
            l0, l1, mk, proc = state(cc, run)
            c = Counter({"후보": 1, "지금 " + l0: 1})
            if proc:
                c["절차성 정지만으로 위험"] = 1
                c["절차성 · " + m] = 1
                c["절차성 · 감자·우회상장이 끼지 않은 것"] = int(proc == "순수")
                comp["절차성 정지만으로 위험"].add(t)
            if l0 != l1:
                c["A 로 등급 바뀜"] = 1
                comp["A 로 등급 바뀜"].add(t)
            if mk:
                c["깃발 있음"] = 1
            if mk and l0 != "위험":
                c["깃발 있고 지금 통과"] = 1
                comp["깃발 있고 지금 통과"].add(t)
                for k in mk:
                    c["  그중 " + k] = 1
                    comp["  그중 " + k].add(t)
                if l0 == "안전":
                    c["깃발 있고 지금 안전(주의도 아님)"] = 1
            if l0 != "위험":
                c["지금 통과"] = 1
            runs[run].update(c)
            tot.update(c)
            agree[(t in safe[(run, m)], l0 != "위험")] += 1
            if (t in safe[(run, m)]) != (l0 != "위험"):
                miss[run] += 1
            comp["후보"].add(t)
    res["replay_total"] = {"run 수": len(runs), "기간": [min(runs), max(runs)], "종목·날": dict(tot), "종목": {k: len(v) for k, v in comp.items()},
                           "통과 여부 일치 %(DB stage2_filtered 대조)": pct(agree[(True, True)] + agree[(False, False)], sum(agree.values())), "대조 칸": [[str(k), n] for k, n in agree.items()]}
    res["replay_mismatch_by_run"] = dict(sorted(miss.items()))
    res["already_danger_other"] = {}
    for k in ("audit_rumor", "default", "bankr_apply", "workout"):
        dd = {(r["cc"], r["dt"]) for r in A.clean_orig(c8[k])}
        res["already_danger_other"][k] = [sum(state(cc, day)[0] == "위험" for cc, day in dd), len(dd)]
    res["replay_recent"] = {r: dict(runs[r]) for r in sorted(runs)[-5:]}

    # ---- 4. 과하게 잘리는가 — 깃발 뒤 365일 안에 나쁜 제목이 새로 났나(수익 아님) ----
    hard = {"halt_delist", "halt_ext", "delist_final", "rehab_apply", "bankr_apply", "default", "audit_nonclean", "self_flag"}
    res["bad_title_def"] = {"좁은 정의(rules_g08b 묶음)": sorted(hard), "넓은 정의": "좁은 정의 + 제목에 횡령·배임·회계처리기준위반·실질심사(조회공시·사실무근·제외·미해당·해소·자회사 줄 뺌)"}
    WIDE = re.compile(r"횡령|배임|회계처리기준위반|실질심사")
    WIDE_NO = re.compile(r"조회공시|사실무근|제외|미해당|해소|미발생|무혐의|자회사의주요|종속회사의주요")
    hd, hw = defaultdict(list), defaultdict(list)
    for k in hard:
        for r in A.clean_orig(c8.get(k, [])):
            hd[r["cc"]].append(r["dt"])
            hw[r["cc"]].append(r["dt"])
    for cc, day, nm in con.execute("SELECT cc, dt, nm FROM t WHERE hk IN ('orig','attach_add')"):
        n = "".join(nm.split())
        if WIDE.search(n) and not WIDE_NO.search(n):
            hw[cc].append(day)
    for v in list(hd.values()) + list(hw.values()):
        v.sort()
    after = lambda h, cc, day: bisect.bisect_right(h.get(cc, []), shift(day, 365)) > bisect.bisect_right(h.get(cc, []), day)
    end = shift(imax, -365)
    firsts, seen = [], set()
    for x in sorted(hits, key=lambda h: (h["dt"], h["rno"])):
        if x["mkt"] == "N" or x["sub"] or x["hk"] not in ("orig", "attach_add") or SPAC.search(x["name"]):
            continue
        firsts.append(x)
    out = {}
    for k in list(want) + ["셋 가운데 하나"]:
        c, first = Counter(), set()
        for x in firsts:
            if (k != "셋 가운데 하나" and MINE[x["nm"]] != k) or x["dt"] > end:
                continue
            if x["cc"] in first:
                continue
            first.add(x["cc"])
            if state(x["cc"], x["dt"])[0] == "위험":
                c["이미 위험"] += 1
                continue
            v = hd.get(x["cc"], [])
            c["새 깃발(회사 첫 번)"] += 1
            c["365일 안 나쁜 제목"] += bisect.bisect_right(v, shift(x["dt"], 365)) > bisect.bisect_right(v, x["dt"])
        out[k] = dict(c) | {"나쁜 제목 %": pct(c["365일 안 나쁜 제목"], c["새 깃발(회사 첫 번)"]), "아무 일 없음 %(위험으로 빼면 과잉)": round(100 - pct(c["365일 안 나쁜 제목"], c["새 깃발(회사 첫 번)"]), 2)}
    # 깃발을 사유·시장으로 갈라 본다(회사 첫 번 · 그때 위험 아님)
    det = {}
    REASON = (("공시번복", "번복"), ("공시불이행", "불이행"), ("공시변경", "변경"))
    first = set()
    for x in firsts:
        k = MINE[x["nm"]]
        if x["dt"] > end or (k, x["cc"]) in first:
            continue
        first.add((k, x["cc"]))
        if state(x["cc"], x["dt"])[0] == "위험":
            continue
        n = "".join(x["nm"].split())
        why = "+".join(b for a, b in REASON if a in n) or "사유 없음"
        v = hd.get(x["cc"], [])
        b = bisect.bisect_right(v, shift(x["dt"], 365)) > bisect.bisect_right(v, x["dt"])
        for key in ((k, "시장 " + x["mkt"]), (k, why)):
            c = det.setdefault(" · ".join(key), [0, 0])
            c[0] += 1
            c[1] += b
    res["overcut_detail"] = {k: {"n": a, "나쁜 제목": b, "%": pct(b, a)} for k, (a, b) in sorted(det.items()) if a >= 10}
    # 시장별 · 좁은/넓은 정의로 깃발과 바탕을 나란히
    cmpx, done = defaultdict(Counter), set()
    for x in firsts:
        if x["dt"] > end or x["cc"] in done:
            continue
        done.add(x["cc"])
        if state(x["cc"], x["dt"])[0] == "위험":
            continue
        for m in ("합", x["mkt"]):
            cmpx["깃발 " + m].update(n=1, narrow=int(after(hd, x["cc"], x["dt"])), wide=int(after(hw, x["cc"], x["dt"])))
    for x in A.clean_orig(c8["audit_report"]):
        if x["dt"] > end or SPAC.search(x["name"]):
            continue
        s = state(x["cc"], x["dt"])
        if s[0] == "위험" or s[2]:
            continue
        for m in ("합", x["mkt"]):
            cmpx["바탕 " + m].update(n=1, narrow=int(after(hd, x["cc"], x["dt"])), wide=int(after(hw, x["cc"], x["dt"])))
    res["overcut_by_market"] = {k: {"n": c["n"], "좁은 %": pct(c["narrow"], c["n"]), "넓은 %": pct(c["wide"], c["n"])} for k, c in sorted(cmpx.items())}
    # 바탕: 감사보고서제출을 낸 유·코 회사(그때 위험 아님)의 같은 비율
    c = Counter()
    for x in A.clean_orig(c8["audit_report"]):
        if x["dt"] > end or SPAC.search(x["name"]) or state(x["cc"], x["dt"])[0] == "위험" or state(x["cc"], x["dt"])[2]:
            continue
        v = hd.get(x["cc"], [])
        c["n"] += 1
        c["bad"] += bisect.bisect_right(v, shift(x["dt"], 365)) > bisect.bisect_right(v, x["dt"])
    out["바탕(깃발도 위험도 없던 회사 · 감사보고서제출일 기준)"] = {"회사·해": c["n"], "365일 안 나쁜 제목": c["bad"], "나쁜 제목 %": pct(c["bad"], c["n"])}
    res["overcut"] = out
    (HERE / "out_t2.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res.items():
        if k in ("mine_sample", "A_still_forgiven"):
            continue
        print("##", k)
        print(json.dumps(v, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main()
