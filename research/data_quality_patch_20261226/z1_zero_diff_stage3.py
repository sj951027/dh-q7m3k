# -*- coding: utf-8 -*-
"""이슈 #15 ① 패치의 전후 대조 — 진짜 재무 캐시(dart_cache/fin · 읽기만)를 고치기 전·후 코드에 넣어 견준다. 네트워크 없음 · 캐시 쓰기 막음.
[가] 유효기간 무시 · 캐시에 든 전 회사(캐시에 없는 요청은 가짜 013)
  ① 실패 없는 날 → 전·후가 완전히 같아야 한다
  ② 요청의 10% 를 연결 실패로 바꾼 날 → 달라진 회사는 모두 '실패가 메시지에 남은 회사'여야 한다
[나] 진짜 유효기간(정상 14일 · 자료없음 12시간) · 12/24 배치의 종목을 다음 배치(12/28 20:30)와 다음 날(12/25 20:30)에 다시 돌린 모의
  만료돼 다시 묻는 요청의 10·30·100% 를 끊는다. 안 끊긴 날의 결과를 '맞음'으로 놓고 가른다. 2차 시도는 넣지 않았다.
  ③ 안 끊긴 날은 전·후가 같아야 한다  ④ 조용히(표시 없이) 다른 자료를 쓴 회사가 고친 뒤 0 이어야 한다
  ⑤ 고치기 전에 맞던 회사가 고친 뒤 빈 값이 되면 안 된다(별도재무 회사 보호)
실행: python -X utf8 z1_zero_diff_stage3.py --base <고치기 전 폴더> --new <고친 뒤 폴더> [--cache <dart_cache 폴더>] [--db <history.db>]   하나라도 어긋나면 종료코드 1
"""
import argparse, hashlib, json, os, sqlite3, subprocess, sys
from datetime import datetime
from pathlib import Path

RUN = "20261224"
KEYS = (("annual_year", "annual_fs_div"), ("q_period", "q_fs_div"))

if len(sys.argv) > 1 and sys.argv[1] == "_child":
    root, cache, frac, now = sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
    real = now != "-"; NOW = datetime.strptime(now if real else "202612252030", "%Y%m%d%H%M")
    corps = sys.stdin.read().split()
    os.environ.update(DART_CACHE_DIR=cache, DART_API_KEY="", DART_NO_CACHE="0")
    for k in ("DART_FIN_TTL_DAYS", "DART_NODATA_TTL_HOURS"): os.environ.pop(k, None)
    if not real: os.environ.update(DART_FIN_TTL_DAYS="99999", DART_NODATA_TTL_HOURS="9999999")
    os.chdir(root); sys.path.insert(0, root)
    import stage3_fundamental_momentum_v2_6 as S3
    S3.time = type("T", (), {"sleep": staticmethod(lambda s: None), "time": staticmethod(NOW.timestamp)})
    S3.datetime = type("D", (datetime,), {"now": classmethod(lambda c, tz=None: NOW)})     # 연도·분기 후보를 고정한다
    S3._drate.wait = lambda: 0.0; S3._dcache.put = lambda *a, **k: None
    C = {}
    for p in Path(cache, "fin").glob("*.json"):
        x = json.load(open(p, encoding="utf-8")); C[x["k"]] = (x["v"], NOW.timestamp() - x["ts"])
    cut = lambda k: bool(frac) and int(hashlib.md5(k.encode()).hexdigest(), 16) % 1000 < frac * 1000
    # [가]는 캐시 적중까지 끊는다(실패 자리를 넓게 흔들려고) · [나]는 만료돼 망으로 나간 요청만 끊는다
    S3._dcache.get_with_age = lambda sub, kp: None if (not real and cut("||".join(kp))) else C.get("||".join(kp))
    def net(url, params=None, timeout=None):
        k = "||".join((url,) + tuple(f"{a}={b}" for a, b in sorted(params.items()) if a != "crtfc_key"))
        if cut(k): raise S3.requests.exceptions.ConnectionError("끊김")
        v = C[k][0] if k in C else [None, "013", "조회된 데이타가 없습니다."]
        return type("R", (), {"json": lambda self: {"status": v[1], "message": v[2], "list": v[0]}})()
    S3.requests.get = net
    if not corps: corps = sorted({x[10:] for k in C for x in k.split("||") if x.startswith("corp_code=")})
    print(json.dumps({c: [S3.get_annual_metrics(c, "k"), S3.get_quarterly_yoy(c, "k")] for c in corps}))
    sys.exit(0)

ap = argparse.ArgumentParser(); ap.add_argument("--base", required=True); ap.add_argument("--new", required=True); ap.add_argument("--cache"); ap.add_argument("--db")
A = ap.parse_args(); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
cache = str(Path(A.cache or Path(A.new) / "dart_cache").resolve())
con = sqlite3.connect(f"file:{Path(A.db or Path(A.new) / 'history.db').resolve().as_posix()}?mode=ro", uri=True)
corp = {t: str(c).split(".")[0].zfill(8) for t, c in con.execute("SELECT ticker, corp_code FROM stage3_final WHERE run_id=? AND corp_code IS NOT NULL", (RUN,))}
top = set()
for m in ("kospi", "kosdaq"):      # 점수 순위만 읽는다(수익 아님)
    top |= {corp[t] for t, in con.execute("SELECT ticker FROM v3_scores WHERE model_id='v30' AND run_id=? AND LOWER(market)=? AND final_score_v3>-999 ORDER BY final_score_v3 DESC, ticker LIMIT 10", (RUN, m)) if t in corp}
jobs = {}
for w, r in (("전", A.base), ("후", A.new)):
    for now, fr in [("-", 0), ("-", 0.1)] + [(n, f) for n in ("202612252030", "202612282030") for f in (0, 0.1, 0.3, 1)]:
        p = subprocess.Popen([sys.executable, "-X", "utf8", __file__, "_child", str(Path(r).resolve()), cache, str(fr), now], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdin.write("" .encode() if now == "-" else " ".join(sorted(set(corp.values()))).encode()); p.stdin.close(); p.stdin = None
        jobs[w, now, fr] = p
R = {k: json.loads(p.communicate()[0]) for k, p in jobs.items()}
MSG = ("dart_annual_message", "dart_q_message")
err = lambda v, i=None: any("REQUEST_ERROR" in str(v[j][MSG[j]]) for j in ((0, 1) if i is None else (i,)))
key = lambda v, i: tuple(v[i][k] for k in KEYS[i])
bad = []

a, b = R["전", "-", 0], R["후", "-", 0]; diff = [c for c in a if a[c] != b[c]]
if diff or not a: bad.append("①")
print(f"[가] ① 실패 없는 날: 회사 {len(a)} · 다른 회사 {len(diff)} · 연간 값 있음 {sum(v[0]['annual_year'] is not None for v in a.values())} · 분기 값 있음 {sum(v[1]['q_period'] is not None for v in a.values())}")
full = a; a, b = R["전", "-", 0.1], R["후", "-", 0.1]
diff = [c for c in a if a[c] != b[c]]; stray = [c for c in diff if not err(b[c])]
if stray: bad.append("②")
sil = lambda X: sum(any(key(X[c], i) != key(full[c], i) for i in (0, 1)) and not err(X[c]) for c in X)
print(f"    ② 요청 10% 실패: 달라진 회사 {len(diff)} · 그중 메시지에 실패가 안 남은 회사 {len(stray)} · 조용히 다른 자료를 쓴 회사 전 {sil(a)} → 후 {sil(b)} · 실패가 메시지에 남은 회사 전 {sum(map(err, a.values()))} → 후 {sum(map(err, b.values()))}")

for now in ("202612252030", "202612282030"):
    T, T2 = R["전", now, 0], R["후", now, 0]; d0 = sum(T[c] != T2[c] for c in T)
    if d0 or not T: bad.append("③")
    ofs = {c for c in T if T[c][0]["annual_fs_div"] == "OFS"}
    print(f"[나] {now[:8]} 20:30 · 회사 {len(T)}(별도재무 {len(ofs)}) · v30 상위 {len(top)} · ③ 안 끊긴 날 다른 회사 {d0}")
    for fr in (0.1, 0.3, 1):
        for i, lab in ((0, "연간"), (1, "분기")):
            out = {}
            for w in ("전", "후"):
                X = R[w, now, fr]; n = dict(맞음=0, 원래없음=0, 빈값=0, 표시하고다름=0, 조용히다름=0, 표시남은맞음=0); blank = set()
                for c in T:
                    if key(T[c], i)[0] is None and key(X[c], i)[0] is None: n["원래없음"] += 1
                    elif key(X[c], i) == key(T[c], i): n["맞음"] += 1; n["표시남은맞음"] += err(X[c], i)
                    elif key(X[c], i)[0] is None: n["빈값"] += 1; blank.add(c)
                    else: n["표시하고다름" if err(X[c], i) else "조용히다름"] += 1
                out[w] = (n, blank)
            hurt = out["후"][1] - out["전"][1]; was_ok = {c for c in hurt if key(R["전", now, fr][c], i) == key(T[c], i)}
            if out["후"][0]["조용히다름"]: bad.append("④")
            if was_ok: bad.append("⑤")
            print(f"    끊김 {fr:>4.0%} {lab}: 전 {out['전'][0]}\n{'':>19}후 {out['후'][0]} · 고치기 전엔 맞다가 비는 회사 {len(was_ok)}(별도재무 {len(was_ok & ofs)}) · 상위 {len(top)} 중 빈 값 {len(out['전'][1] & top)} → {len(out['후'][1] & top)}")
print("어긋남:", sorted(set(bad)) or "없음"); sys.exit(1 if bad else 0)
