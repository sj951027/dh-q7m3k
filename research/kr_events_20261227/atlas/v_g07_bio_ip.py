# -*- coding: utf-8 -*-
"""v_g07_bio_ip.py — g07_bio_ip 독립 검증(2026-12-28 · 검증자).

atlas_lib 의 classify/stats/split_title 을 쓰지 않는다(import 도 안 한다).
원본 색인 kr_events_pilot.db · filing_index 를 읽기 전용으로 열어 제목을 직접 쪼개고 규칙 파일의 정규식만 빌려 센다.
DART 호출 0 · 시세 DB 안 엶.

사용(research/kr_events_20261227 폴더에서):
  python -X utf8 atlas/v_g07_bio_ip.py count            # 건수 재계산 + out json 대조
  python -X utf8 atlas/v_g07_bio_ip.py sample <seed> <n> # core subtype 깨끗한 원공시 표본
  python -X utf8 atlas/v_g07_bio_ip.py grep "<정규식>" [--all]  # 규칙 밖 원제목 찾기(내 쪼개기 기준)
  python -X utf8 atlas/v_g07_bio_ip.py dump <subtype>    # 한 subtype 의 깨끗한 원공시 전부
  python -X utf8 atlas/v_g07_bio_ip.py extra             # 조사자 노트의 단정 따로 세기(운영 낱말 겹침·방향 낱말·결과 낱말·거래정지·K41·희석·서식 날짜)
  python -X utf8 atlas/v_g07_bio_ip.py halt              # 오래 정지 중이던 회사의 사건(어림) · 같은 회사 몰림
  python -X utf8 atlas/v_g07_bio_ip.py sub               # 자회사 줄의 짝(본체 줄) · 괄호 글 없는 틀 연도별
  python -X utf8 atlas/v_g07_bio_ip.py patch [--write]   # 검증에서 고친 규칙 7가지(P1~P7) — 바뀌는 행을 보여 주고 --write 면 규칙 파일에 씀(다시 돌려도 0행)

주의: 규칙 파일은 조사자의 조립기 mk_rules_g07_bio_ip.py 가 만든 것이다. 그 조립기를 다시 돌리면 P1~P7 이 지워진다 —
      다시 돌린 뒤에는 `patch --write` 를 한 번 더 돌린다(조립기는 검증자가 쓰는 곳이 아니라 고치지 않았다).
"""
import json, os, random, re, sqlite3, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.path.join(ROOT, "kr_events_pilot.db")
RULES = os.path.join(HERE, "rules_g07_bio_ip.json")
OUT = os.path.join(HERE, "out_g07_bio_ip.json")

DOTS = "\u00b7\u318d\u30fb\u2027\u2022"


def my_split(nm):
    """제목 → (머리표 목록, 몸통, 자회사 줄 여부, 자율공시 여부). atlas_lib 과 따로 짠 것."""
    s = "".join(ch for ch in (nm or "") if not ch.isspace() and ch not in DOTS)
    heads = []
    while s[:1] == "[":
        k = s.find("]")
        if k == -1:
            break
        heads.append(s[1:k])
        s = s[k + 1:]
    is_sub = ("(자회사의주요경영사항" in s) or ("(종속회사의주요경영사항" in s)
    is_auto = "(자율공시" in s
    tails = ("(자율공시)", "(자회사의주요경영사항)", "(종속회사의주요경영사항)")

    def cut(x):
        moved = True
        while moved:
            moved = False
            for t in tails:
                if x.endswith(t):
                    x = x[:-len(t)]
                    moved = True
        return x

    s = cut(s)
    if s.startswith("주요사항보고서(") and s.endswith(")"):
        s = cut(s[len("주요사항보고서("):-1])
    return heads, s, is_sub, is_auto


def kind(heads):
    if not heads:
        return "orig"
    if "기재정정" in heads or "첨부정정" in heads:
        return "amend"
    if set(heads) == {"첨부추가"}:
        return "attach"
    return "other"


def load():
    con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True)
    rows = con.execute("SELECT rcept_no, pblntf_ty, corp_code, corp_name, report_nm, rcept_dt, rm FROM filing_index").fetchall()
    con.close()
    return rows


def market_then(rows):
    """그때 시장: I 는 자기 rm 의 유/코/넥(하나일 때), 아니면 같은 회사의 가장 가까운 앞 I 공시(없으면 가장 이른 것)."""
    tl = defaultdict(list)
    for rno, ty, cc, name, nm, dt, rm in rows:
        if ty == "I":
            m = [c for c in "유코넥" if c in (rm or "")]
            if len(m) == 1:
                tl[cc].append((dt, rno, m[0]))
    for cc in tl:
        tl[cc].sort()

    def f(ty, cc, dt, rno, rm):
        m = [c for c in "유코넥" if c in (rm or "")]
        if ty == "I" and len(m) == 1:
            return m[0]
        lst = tl.get(cc)
        if not lst:
            return "?"
        prev = [x for x in lst if (x[0], x[1]) <= (dt, rno)]
        return prev[-1][2] if prev else lst[0][2]
    return f


def rules():
    g = json.load(open(RULES, encoding="utf-8"))
    out = []
    for st in g["subtypes"]:
        out.append((st["key"], st.get("role", "core"), set(st.get("ty", ["B", "I", "D"])),
                    [re.compile(p) for p in st.get("include", [])], [re.compile(p) for p in st.get("exclude", [])]))
    return out


def classify_all(rows, rl):
    cache = {}
    res = []
    mk = market_then(rows)
    for rno, ty, cc, name, nm, dt, rm in rows:
        heads, body, is_sub, is_auto = my_split(nm)
        key = (ty, body)
        if key not in cache:
            hit = None
            for k, role, tys, inc, exc in rl:
                if ty not in tys:
                    continue
                if any(p.search(body) for p in inc) and not any(p.search(body) for p in exc):
                    hit = (k, role)
                    break
            cache[key] = hit
        hit = cache[key]
        res.append((rno, ty, cc, name, nm, dt, rm, heads, body, is_sub, is_auto, hit))
    return res, mk


def cmd_count():
    rows = load()
    print("색인 행 %d · 종류 %s" % (len(rows), dict(Counter(r[1] for r in rows))))
    rl = rules()
    res, mk = classify_all(rows, rl)
    by = defaultdict(list)
    for r in res:
        if r[11]:
            by[r[11][0]].append(r)
    ref = json.load(open(OUT, encoding="utf-8"))
    years = [str(y) for y in range(2016, 2027)]
    tot = Counter()
    core_rows = []
    diffs = []
    print("%-14s %-8s %6s %6s %6s %6s %6s %6s | out: 행 원 정 깨끗 회사 날" % ("subtype", "role", "행", "원공시", "정정", "깨끗", "회사", "회사날"))
    for k, role, tys, inc, exc in rl:
        rs = by.get(k, [])
        n_all = len(rs)
        orig = [r for r in rs if kind(r[7]) in ("orig", "attach")]
        amend = [r for r in rs if kind(r[7]) == "amend"]
        clean = [r for r in orig if not r[9] and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"]
        yr = Counter(r[5][:4] for r in clean)
        corps = len({r[2] for r in clean})
        days = len({(r[2], r[5]) for r in clean})
        o = ref["subtypes"].get(k, {})
        mine = (n_all, len(orig), len(amend), len(clean), corps, days)
        theirs = (o.get("n_all"), o.get("n_orig"), o.get("n_amend"), o.get("n_clean"), o.get("corps_clean"), o.get("event_days_clean"))
        ydiff = [y for y in years if yr.get(y, 0) != (o.get("yearly_clean") or {}).get(y, 0)]
        flag = "" if (mine == theirs and not ydiff) else "  <-- 다름 %s" % (ydiff or "")
        if flag:
            diffs.append(k)
        print("%-14s %-8s %6d %6d %6d %6d %6d %6d | %s%s" % ((k, role) + mine + (theirs, flag)))
        if role == "core":
            core_rows += rs
            print("    연도별 깨끗: " + " ".join("%s:%d" % (y[2:], yr.get(y, 0)) for y in years))
    orig = [r for r in core_rows if kind(r[7]) in ("orig", "attach")]
    amend = [r for r in core_rows if kind(r[7]) == "amend"]
    clean = [r for r in orig if not r[9] and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"]
    o = ref.get("core_total", {})
    mine = (len(core_rows), len(orig), len(amend), len(clean), len({r[2] for r in clean}), len({(r[2], r[5]) for r in clean}))
    theirs = (o.get("n_all"), o.get("n_orig"), o.get("n_amend"), o.get("n_clean"), o.get("corps_clean"), o.get("event_days_clean"))
    print("core 합: 내 것 %s · out %s · %s" % (mine, theirs, "같음" if mine == theirs else "다름"))
    yr = Counter(r[5][:4] for r in clean)
    oy = o.get("yearly_clean") or {}
    print("core 연도별 깨끗(내 것/out): " + " ".join("%s:%d/%s" % (y[2:], yr.get(y, 0), oy.get(y)) for y in years))
    print("정정 비율(내 것) %.3f · out %s" % (len(amend) / len(orig), o.get("amend_ratio")))
    # 특허 뺀 본체
    nb = [r for r in clean if r[11][0] != "patent"]
    print("특허 뺀 깨끗 %d · 회사 %d · 회사날 %d" % (len(nb), len({r[2] for r in nb}), len({(r[2], r[5]) for r in nb})))
    nb_all = [r for r in core_rows if r[11][0] != "patent"]
    print("특허 뺀 core 행 %d · 원공시 %d · 정정 %d · 다른 머리표 %d" % (
        len(nb_all), sum(1 for r in nb_all if kind(r[7]) in ("orig", "attach")), sum(1 for r in nb_all if kind(r[7]) == "amend"),
        sum(1 for r in nb_all if kind(r[7]) == "other")))
    print("종류별 core 행: %s" % dict(Counter(r[1] for r in core_rows)))
    print("다른 subtype: %s" % (diffs or "없음"))


def cmd_sample(seed, n):
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    rnd = random.Random(seed)
    for k, role, tys, inc, exc in rl:
        if role != "core":
            continue
        rs = [r for r in res if r[11] and r[11][0] == k and kind(r[7]) in ("orig", "attach") and not r[9]
              and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"]
        rs.sort(key=lambda r: r[0])
        pick = rnd.sample(rs, min(n, len(rs)))
        print("## %s — 깨끗한 원공시 %d 중 %d (seed %d)" % (k, len(rs), len(pick), seed))
        for r in sorted(pick, key=lambda x: x[5]):
            print("  %s %s %-10s %s" % (r[0], r[5], (r[3] or "")[:10], (r[4] or "").strip()))


def cmd_grep(pat, show_all=False, top=120):
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    p = re.compile(pat)
    agg = defaultdict(lambda: [0, set(), "9999", "0000", None])
    for r in res:
        if p.search(r[8]):
            a = agg[(r[1], r[8], r[11][0] if r[11] else "-")]
            a[0] += 1
            a[1].add(r[2])
            a[2] = min(a[2], r[5][:4])
            a[3] = max(a[3], r[5][:4])
    items = sorted(agg.items(), key=lambda kv: -kv[1][0])
    inn = [(k, v) for k, v in items if k[2] != "-"]
    out = [(k, v) for k, v in items if k[2] == "-"]
    print("낱말이 든 몸통 %d종 · 행 %d | 규칙 안 %d종 %d행 · 규칙 밖 %d종 %d행" % (
        len(items), sum(v[0] for _, v in items), len(inn), sum(v[0] for _, v in inn), len(out), sum(v[0] for _, v in out)))
    print("규칙 안 subtype 분포(행): %s" % dict(Counter({k[2]: 0 for k, _ in inn}) + Counter(
        dict((s, sum(v[0] for k, v in inn if k[2] == s)) for s in {k[2] for k, _ in inn}))))
    print("종류별(전체): %s" % dict((t, sum(v[0] for k, v in items if k[0] == t)) for t in "BID"))
    show = items if show_all else out
    for (ty, body, st), v in show[:top]:
        print("%s %5d %4d %s~%s [%s] %s" % (ty, v[0], len(v[1]), v[2], v[3], st, body))
    if len(show) > top:
        print("… 나머지 %d종 %d행" % (len(show) - top, sum(v[0] for _, v in show[top:])))


def cmd_dump(key):
    """한 subtype 의 깨끗한 원공시 전부(날짜순)."""
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    rs = [r for r in res if r[11] and r[11][0] == key and kind(r[7]) in ("orig", "attach") and not r[9]
          and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"]
    rs.sort(key=lambda r: (r[5], r[0]))
    print("## %s — 깨끗한 원공시 %d" % (key, len(rs)))
    for r in rs:
        print("  %s %s %-8s %s" % (r[0], r[5], (r[3] or "")[:8], re.sub(r"\s+", " ", (r[4] or "").strip())))


OPS_PATTERNS = ["유무상증자", "유상증자", "무상증자", "전환사채", "신주인수권부사채", "교환사채", "감자", "주식소각",
                "자기주식.{0,6}취득", "자기주식.{0,6}처분", r"주식\s*분할", r"주식\s*병합"]   # dart_events.py EVENT_PATTERNS 를 눈으로 옮김(import 안 함)


def _d(s):
    import datetime
    return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def cmd_extra():
    """조사자 노트의 단정들을 따로 센다(겹침·방향 낱말·결과 낱말·거래정지·서식 첫 등장 등)."""
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    role = {k: r for k, r, _, _, _ in rl}
    core = [r for r in res if r[11] and r[11][1] == "core"]
    is_clean = lambda r: kind(r[7]) in ("orig", "attach") and not r[9] and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"
    clean = [r for r in core if is_clean(r)]
    nb = [r for r in clean if r[11][0] != "patent"]
    days_all = {(r[2], r[5]) for r in clean}
    days_nb = {(r[2], r[5]) for r in nb}
    print("깨끗 core %d · 회사날 %d | 특허 뺀 %d · 회사날 %d" % (len(clean), len(days_all), len(nb), len(days_nb)))

    # (a) 운영 classify 12개 낱말
    pats = [re.compile(p) for p in OPS_PATTERNS]
    hit = [r for r in core if any(p.search(r[4] or "") or p.search(r[8]) for p in pats)]
    print("(a) 운영 12개 낱말이 걸린 core 행: %d" % len(hit))
    for r in hit[:10]:
        print("     %s %s %s" % (r[5], r[3], (r[4] or "").strip()[:120]))

    # (b) 기술이전 체결 방향 낱말
    lo = [r for r in clean if r[11][0] == "lic_out"]
    out_mark = re.compile(r"기술수출|라이선스아웃|라이센스아웃|[Ll]icens(?:e|ing)-?[Oo]ut|L/O|실시권의?(?:부여|설정|허여)|권리의?이전|권리매각")
    n_mark = sum(1 for r in lo if out_mark.search(r[8]))
    bare = sum(1 for r in lo if re.search(r"\((?:기술이전계약체결|기술이전계약|기술이전)\)$", r[8]))
    print("(b) lic_out 깨끗 %d · 주는 쪽 낱말(기술수출·라이선스아웃·L/O·실시권 부여·권리 이전) 있음 %d · '기술이전'뿐 %d(그중 괄호 글이 기술이전(계약)(체결)뿐 %d)" % (
        len(lo), n_mark, len(lo) - n_mark, bare))
    la = [r for r in res if r[11] and r[11][0] == "lic_amb" and is_clean(r)]
    print("    lic_amb 깨끗 %d · 그중 알테오젠 %d · '라이선스(센스)부여|이전' %d" % (
        len(la), sum(1 for r in la if "알테오젠" in (r[3] or "")), sum(1 for r in la if re.search(r"라이[선센]스의?(?:부여|이전)", r[8]))))

    # (c) 임상 결과 제목의 좋고 나쁨 낱말
    cr = [r for r in core if r[11][0] == "clin_result"]
    w = re.compile(r"성공|실패|충족|미충족|달성|미달|입증|유의|확인|긍정|부정|우월|비열등|개선|효과|불충분|미확보|확보")
    hw = Counter()
    for r in cr:
        for m in set(w.findall(r[8])):
            hw[m] += 1
    print("(c) clin_result 행 %d · 몸통 %d종 · 낱말별 행: %s" % (len(cr), len({r[8] for r in cr}), dict(hw)))
    for r in cr:
        if re.search(r"성공|실패|충족|미충족|달성|미달|입증|유의|우월|비열등|불충분|확보", r[8]):
            print("     %s %s %s" % (r[5], (r[3] or "")[:8], re.sub(r"\s+", " ", (r[4] or "").strip())[:170]))

    # (d) 거래정지 0~3일(달력일) — 특허 뺀 본체
    halt = defaultdict(list)
    for r in res:
        if r[1] == "I" and "매매거래정지" in r[8] and "해제" not in r[8] and kind(r[7]) in ("orig", "attach"):
            halt[r[2]].append((r[5], r[8]))
    def near(days, lo_, hi_, ev):
        n, ex = 0, []
        for cc, dt in days:
            d0 = _d(dt)
            hs = [(h, b) for h, b in ev.get(cc, []) if lo_ <= (_d(h) - d0).days <= hi_]
            if hs:
                n += 1
                ex.append((cc, dt, hs[0]))
        return n, ex
    n1, ex1 = near(days_nb, 0, 3, halt)
    n2, _ = near(days_all, 0, 3, halt)
    print("(d) 사건일~+3일 안 매매거래정지 공시: 특허 뺀 본체 %d/%d · 전체 %d/%d" % (n1, len(days_nb), n2, len(days_all)))
    for cc, dt, h in ex1[:8]:
        print("     %s %s → %s %s" % (cc, dt, h[0], h[1][:60]))
    neg = {(r[2], r[5]) for r in nb if r[11][0] in ("clin_stop", "clin_reject", "pa_neg", "lic_end")}
    n3, ex3 = near(neg, 0, 3, halt)
    print("    나쁜 쪽(중단·반려·허가 반려·해지) %d/%d" % (n3, len(neg)))

    # (e) K41 8종 · 희석 60일
    k41 = defaultdict(list)
    dil = defaultdict(list)
    for r in res:
        if r[1] != "B" or kind(r[7]) not in ("orig", "attach"):
            continue
        b = r[8]
        if re.search(r"^자기주식취득신탁계약(?:체결|해지)결정|^자기주식취득결정|^자기주식처분결정|^유상증자결정|^전환사채권발행결정|^무상증자결정|^감자결정", b):
            k41[r[2]].append((r[5], b))
        if re.search(r"^유상증자결정|^유무상증자결정|^전환사채권발행결정|^신주인수권부사채권발행결정|^교환사채권발행결정", b):
            dil[r[2]].append((r[5], b))
    for nm, days in (("전체", days_all), ("특허 뺀 본체", days_nb)):
        print("(e) %s: K41 8종 같은 날 %d/%d · 희석 결정 앞 60일 %d · 같은 날 %d · 뒤 60일 %d" % (
            nm, near(days, 0, 0, k41)[0], len(days), near(days, -60, -1, dil)[0], near(days, 0, 0, dil)[0], near(days, 1, 60, dil)[0]))

    # (g) 서식 첫·끝 날짜
    forms = [("임상 표준 서식 6종", r"^투자판단관련주요경영사항(?:\(자회사의주요경영사항\))?\((?:임상시험계획승인신청|임상시험계획승인신청등결정|임상시험계획변경승인신청|임상시험계획변경승인|임상시험계획자진취하등|임상시험결과|품목허가신청|품목허가승인)\)"),
             ("코스닥 기타경영사항(특허권취득)", r"^기타경영사항\(특허권취득\)"), ("유가 특허권취득", r"^특허권취득")]
    for nm, p in forms:
        pp = re.compile(p)
        ds = sorted(r[5] for r in res if r[1] == "I" and pp.search(r[8]) and kind(r[7]) in ("orig", "attach"))
        yr = Counter(d[:4] for d in ds)
        print("(g) %s: 원공시 %d · 첫 %s · 끝 %s · 연도별 %s" % (nm, len(ds), ds[0] if ds else "-", ds[-1] if ds else "-", dict(sorted(yr.items()))))

    # (h) 괄호 글 없는 틀
    for fr in ("투자판단관련주요경영사항", "기타경영사항", "기타주요경영사항"):
        n = sum(1 for r in res if r[1] == "I" and r[8] == fr and kind(r[7]) in ("orig", "attach"))
        print("(h) 괄호 글 없는 %s 원공시 %d" % (fr, n))

    # (i) 허가 승인 가운데 기기·진단 낱말(거친 어림)
    pa = [r for r in clean if r[11][0] == "pa_approve"]
    dev = re.compile(r"의료기기|진단|키트|필러|[Cc]age|[Ss]ystem|[Ss]crew|수술|인공|임플란트|소프트웨어|체온계|호흡기|제세동|충격기|감시장치|멸균|레이저|초음파|이식재|이식용뼈|지혈|스텐트|STENT|로봇|510|패치$|EOPatch|이오패치|시약|[Ii]nstrument|[Aa]nchor|[Ff]ixture|AFIAS|Lunit|VUNO|DEEP:")
    devco = re.compile(r"시지메드텍|엘앤케이바이오|메디아나|코렌텍|셀루메드|한스바이오메드|하이로닉|엠아이텍|제이엘케이|디알젬|멕아이씨에스|오스테오닉|진시스템|젠큐릭스|한국비티비|큐렉소|인터로조|이루다|원텍|클래시스|비올|플라즈맵|루닛|뷰노|딥노이드|피씨엘|휴마시스|바이오니아|씨젠|에스디바이오센서|엔젠바이오|고영|넥스트바이오메디|이오플로우|인트로메딕|제이시스|동방메디컬|바디텍메드|미래컴퍼니|대한광통신|토비스|오스템")
    nd = sum(1 for r in pa if dev.search(r[8]) or devco.search(r[3] or ""))
    yr_dev = Counter(r[5][:4] for r in pa if dev.search(r[8]) or devco.search(r[3] or ""))
    yr_all = Counter(r[5][:4] for r in pa)
    print("(i) pa_approve 깨끗 %d · 기기·진단·필러 낱말이나 기기 회사 %d(%.0f%%) · 연도별 기기/전체: %s" % (
        len(pa), nd, 100.0 * nd / len(pa), " ".join("%s:%d/%d" % (y[2:], yr_dev.get(y, 0), yr_all.get(y, 0)) for y in sorted(yr_all))))

    # (j) 같은 날·같은 꼬리 글이 다른 회사에 있는 것(같은 사건 두 번) · 같은 회사·같은 몸통이 다른 날에
    tail = lambda b: re.sub(r"^[^()]*(?:\(자율공시\))?(?:\(공정공시\))?", "", b)
    grp = defaultdict(set)
    for r in nb:
        t = tail(r[8])
        if len(t) > 12:
            grp[(r[5], t)].add(r[2])
    dup = {k: v for k, v in grp.items() if len(v) > 1}
    print("(j) 특허 뺀 본체에서 같은 날·같은 괄호 글이 두 회사 이상: %d묶음(행 %d)" % (len(dup), sum(len(v) for v in dup.values())))
    rep = defaultdict(set)
    for r in nb:
        if len(tail(r[8])) > 12:
            rep[(r[2], r[8])].add(r[5])
    rp = {k: v for k, v in rep.items() if len(v) > 1}
    print("    같은 회사·같은 몸통이 서로 다른 날: %d묶음(행 %d)" % (len(rp), sum(len(v) for v in rp.values())))
    for (cc, b), v in list(rp.items())[:12]:
        print("     %s %s %s" % (cc, sorted(v), b[:90]))

    # (k) 임상 승인 가운데 계획 승인이 아닌 것으로 보이는 낱말
    ca = [r for r in clean if r[11][0] == "clin_approve"]
    odd = [r for r in ca if re.search(r"치료목적|사용승인|응급|IRB|연구자|동정적|허가.*임상|조건부", r[8])]
    print("(k) clin_approve 깨끗 %d · 치료목적·응급·IRB·연구자 낱말 %d" % (len(ca), len(odd)))
    for r in odd[:15]:
        print("     %s %s %s" % (r[5], (r[3] or "")[:8], re.sub(r"\s+", " ", (r[4] or "").strip())[:150]))

    # (l) 시장·쏠림
    mkc = Counter(mk(r[1], r[2], r[5], r[0], r[6]) for r in nb)
    top = Counter(r[3] for r in nb).most_common(8)
    print("(l) 특허 뺀 본체 시장 %s · 상위 회사 %s" % (dict(mkc), top))
    yrs = Counter(r[5][:4] for r in nb)
    print("    연도별 %s" % dict(sorted(yrs.items())))


def cmd_halt():
    """'살 수 있다'를 깨 보기: 이미 거래정지 중이던 회사의 사건 · 장중 30분 정지(중요내용공시) 동반 · 같은 회사 몰림."""
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    is_clean = lambda r: kind(r[7]) in ("orig", "attach") and not r[9] and mk(r[1], r[2], r[5], r[0], r[6]) != "넥"
    nb = [r for r in res if r[11] and r[11][1] == "core" and r[11][0] != "patent" and is_clean(r)]
    st, en, intra = defaultdict(list), defaultdict(list), defaultdict(set)
    for r in res:
        if r[1] != "I" or kind(r[7]) not in ("orig", "attach"):
            continue
        b = r[8]
        if b.startswith("매매거래정지및정지해제"):
            intra[r[2]].add(r[5])
        elif b.startswith("주권매매거래정지해제"):
            en[r[2]].append(r[5])
        elif b.startswith("주권매매거래정지") and re.search(r"상장폐지사유|실질심사|개선기간|회생|파산|투자자보호|불성실", b):
            # 오래 가는 사유만(무상증자·병합 같은 하루짜리 정지는 '해제' 공시가 따로 없어 구간을 못 만든다 — 첫 시도에서 535건이 잘못 잡혔다)
            st[r[2]].append(r[5])
    inside, long_in = [], []
    for r in nb:
        cc, dt = r[2], r[5]
        s = [x for x in st.get(cc, []) if x < dt]
        if not s:
            continue
        last = max(s)
        if not [x for x in en.get(cc, []) if last <= x <= dt]:
            inside.append((r, last))
            if (_d(dt) - _d(last)).days > 30:
                long_in.append((r, last))
    print("특허 뺀 본체 깨끗 %d 중: 앞선 '주권매매거래정지' 뒤 '해제' 공시가 아직 없는 때의 사건 %d(그중 정지 시작 30일 넘음 %d)" % (len(nb), len(inside), len(long_in)))
    c = Counter((r[3], r[11][0]) for r, _ in long_in)
    print("  30일 넘는 것 회사·종류: %s" % c.most_common(20))
    sd = [r for r in nb if r[5] in intra.get(r[2], ())]
    by = Counter(r[11][0] for r in sd)
    tot = Counter(r[11][0] for r in nb)
    print("같은 날 '매매거래정지및정지해제'(장중 30분 정지) 공시가 붙은 사건 %d/%d · 종류별 %s" % (
        len(sd), len(nb), " ".join("%s:%d/%d" % (k, by.get(k, 0), tot[k]) for k in sorted(tot))))
    yr = Counter(r[5][:4] for r in sd)
    print("  연도별 %s" % dict(sorted(yr.items())))
    # 같은 회사·같은 종류가 30일 안에 이어진 것을 한 덩어리로
    seq = defaultdict(list)
    for r in nb:
        seq[(r[2], r[11][0])].append(r[5])
    n_burst = Counter()
    for (cc, k), ds in seq.items():
        ds = sorted(ds)
        prev = None
        for d in ds:
            if prev is None or (_d(d) - _d(prev)).days > 30:
                n_burst[k] += 1
            prev = d
    print("같은 회사·같은 종류 30일 안 이어진 것을 한 덩어리로: %d → %d · 종류별 %s" % (
        len(nb), sum(n_burst.values()), " ".join("%s:%d→%d" % (k, tot[k], n_burst[k]) for k in sorted(tot))))
    # 회사 쏠림: 종류별 상위 1사·5사
    for k in sorted(tot):
        cc = Counter(r[3] for r in nb if r[11][0] == k).most_common(5)
        print("  %s 상위5: %s" % (k, cc))


FR = "^(?:투자판단관련주요경영사항|기타경영사항|기타주요경영사항|수시공시의무관련사항|임상시험단계진입종료)"
CLIN_OLD = "임상|(?<![A-Za-z])(?:IND|IDE|CTA)(?![A-Za-z])"
CLIN_NEW = "임상|[1-4](?:/[1-4])?[abAB]?상시험|(?<![A-Za-z])(?:IND|IDE|CTA)(?![A-Za-z])"
NONBIO_NEG = "(?!.*(?:브랜드|상표(?:사용|라이)|게임|저작권|해전1942|지급기관|셋탑|프로듀싱|방송))"


def patched(g):
    """검증에서 찾은 명백한 오류만 고친 규칙(dict)을 돌려준다. 이미 고쳐진 규칙에 다시 돌려도 같은 결과(멱등)."""
    sts = g["subtypes"]
    by = {st["key"]: st for st in sts}
    # P1 '임상' 낱말 없이 'N상시험계획 신청/승인'만 적은 제목(셀트리온 2행)
    for st in sts:
        for fld in ("include", "exclude"):
            st[fld] = [p if CLIN_NEW in p else p.replace(CLIN_OLD, CLIN_NEW) for p in st.get(fld, [])]
    # P2 허가 승인에 섞인 GMP 인증·수입보건식품 등록 → reg_cert 로 흘려보냄
    ex = r"\(GMP인증\)|보건식품"
    if ex not in by["pa_approve"]["exclude"]:
        by["pa_approve"]["exclude"].append(ex)
    # P3 허가 갱신은 새 허가가 아니다 → pa_change(변경·갱신)
    p3 = FR + r".*(?:품목허가|판매허가|수입허가|제조허가)갱신"
    if p3 not in by["pa_change"]["include"]:
        by["pa_change"]["include"].append(p3)
        by["pa_change"]["label"] = "품목허가 사항 변경·갱신(변경허가 신청·승인 · 허가 갱신)"
    # P4 허가 낱말은 있으나 신청·승인·반려 어느 것도 아닌 것(신청 '결과'만 적힘 · 접수 완료 알림 · 허가에 따른 다른 사유 해소)
    if "pa_other" not in by:
        new = {"key": "pa_other", "label": "허가 낱말은 있으나 방향·사건이 제목에 없는 것(신청결과 · NDA 접수(Filing) 완료 · 허가 취득에 따른 사유 해소)",
               "role": "related", "ty": ["I"],
               "include": [FR + r"(?!.*(?:" + CLIN_NEW + r")).*(?:허가|승인)신청결과\)*$",
                           FR + r".*(?:NDA|BLA|MAA)\)?Acceptance",
                           FR + r".*허가취득에따른"],
               "exclude": []}
        sts.insert([st["key"] for st in sts].index("pa_apply"), new)
    # P5 '라이선스 부여'·'라이센스 이전' 계약은 주는 쪽 낱말이다(실시권 부여와 같은 줄)
    p5 = FR + NONBIO_NEG + r".*라이[선센]스의?(?:부여|이전)"
    if p5 not in by["lic_out"]["include"]:
        by["lic_out"]["include"].append(p5)
    # P6 '권리 … 반환'(낱말이 떨어진 꼴) · '라이센싱 기술 회수'
    for p6 in (FR + r".*권리[^()]{0,12}반환", FR + r".*라이[선센]싱?기술회수"):
        if p6 not in by["lic_end"]["include"]:
            by["lic_end"]["include"].append(p6)
    # P7 'REMOVE CLINICAL HOLD'(보류 해제)는 계획 승인이 아니라 재개 알림
    inc = by["clin_approve"]["include"]
    if "(?!.*REMOVE)" not in inc[1]:
        inc[1] = inc[1].replace(FR, FR + "(?!.*REMOVE)", 1)
    cp = by["clin_progress"]["include"]
    if "REMOVE" not in cp[0]:
        cp[0] = cp[0].replace("|Remove|", "|Remove|REMOVE|")
    return g


def _compile(g):
    return [(st["key"], st.get("role", "core"), set(st.get("ty", ["B", "I", "D"])),
             [re.compile(p) for p in st.get("include", [])], [re.compile(p) for p in st.get("exclude", [])]) for st in g["subtypes"]]


def cmd_patch(write):
    g0 = json.load(open(RULES, encoding="utf-8"))
    g1 = patched(json.loads(json.dumps(g0)))
    rows = load()
    a, mk = classify_all(rows, _compile(g0))
    b, _ = classify_all(rows, _compile(g1))
    moved = [(x, y) for x, y in zip(a, b) if x[11] != y[11]]
    print("분류가 바뀌는 행 %d" % len(moved))
    c = Counter(((x[11] or ("-",))[0], (y[11] or ("-",))[0]) for x, y in moved)
    for k, v in sorted(c.items(), key=lambda kv: -kv[1]):
        print("  %s → %s : %d" % (k[0], k[1], v))
    for x, y in moved:
        print("    %s %s %-8s [%s→%s] %s" % (x[0], x[5], (x[3] or "")[:8], (x[11] or ("-",))[0], (y[11] or ("-",))[0],
                                           re.sub(r"\s+", " ", (x[4] or "").strip())[:150]))
    if write:
        with open(RULES, "w", encoding="utf-8") as f:
            json.dump(g1, f, ensure_ascii=False, indent=1)
        print("규칙 파일을 고쳐 썼다: %s" % RULES)


def cmd_sub():
    """자회사 줄을 빼도 사건을 잃지 않는가 · 괄호 글 없는 틀(바이오 회사)의 연도별 수."""
    rows = load()
    rl = rules()
    res, mk = classify_all(rows, rl)
    core = [r for r in res if r[11] and r[11][1] == "core" and kind(r[7]) in ("orig", "attach")]
    tail = lambda b: re.sub(r"\((?:자회사|종속회사)의주요경영사항\)", "", b)
    own = defaultdict(set)
    for r in core:
        if not r[9]:
            own[(r[5], tail(r[8]))].add(r[2])
    subs = [r for r in core if r[9]]
    by = defaultdict(lambda: [0, 0, 0])
    for r in subs:
        k = "patent" if r[11][0] == "patent" else "그 밖"
        by[k][0] += 1
        has_text = len(re.sub(r"^[^()]*", "", tail(r[8]))) > 16
        if has_text:
            by[k][1] += 1
            if own.get((r[5], tail(r[8])), set()) - {r[2]}:
                by[k][2] += 1
            elif k != "patent":
                print("   짝 없음: %s %s [%s] %s" % (r[5], (r[3] or "")[:10], r[11][0], re.sub(r"\s+", " ", (r[4] or "").strip())[:150]))
        elif k != "patent":
            print("   대조 못 함: %s %s [%s] %s" % (r[5], (r[3] or "")[:10], r[11][0], re.sub(r"\s+", " ", (r[4] or "").strip())[:150]))
    for k, v in by.items():
        print("자회사 줄(%s) 원공시 %d · 괄호 글이 길어 대조할 수 있는 것 %d · 그중 같은 날·같은 글의 다른 회사 본체 줄 있음 %d" % (k, v[0], v[1], v[2]))
    bio = {r[2] for r in res if r[11] and r[11][1] in ("core", "related") and r[11][0] not in ("patent", "patent_other", "dispute")}
    bare = [r for r in res if r[1] == "I" and r[8] in ("투자판단관련주요경영사항", "기타경영사항", "기타주요경영사항")
            and kind(r[7]) in ("orig", "attach") and r[2] in bio]
    yr = Counter(r[5][:4] for r in bare)
    print("바이오 사건(특허·소송 빼고 core+related)을 낸 회사 %d · 그 회사들의 괄호 글 없는 틀 원공시 %d · 연도별 %s" % (len(bio), len(bare), dict(sorted(yr.items()))))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "count":
        cmd_count()
    elif a[0] == "patch":
        cmd_patch("--write" in a)
    elif a[0] == "sub":
        cmd_sub()
    elif a[0] == "halt":
        cmd_halt()
    elif a[0] == "extra":
        cmd_extra()
    elif a[0] == "sample":
        cmd_sample(int(a[1]), int(a[2]))
    elif a[0] == "dump":
        cmd_dump(a[1])
    elif a[0] == "grep":
        top = 120
        for x in a:
            if x.startswith("--top="):
                top = int(x.split("=")[1])
        cmd_grep(a[1], "--all" in a, top)
