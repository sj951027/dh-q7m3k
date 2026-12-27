# -*- coding: utf-8 -*-
"""verify_capex.py — 'capex' 축 실측자 답의 반박 검증 (tag verify_capex · 예산 70)

A. 색인 다시 세기(호출 0 · 실측자 classify 를 쓰지 않고 SQL 로 따로) + 제목 변형으로 빠지는 것 찾기
B. 실측자가 안 쓴 접수번호로 원문 표본(2016~2017 중심 · 상폐 회사 · 정정 · 자율 · 자회사 · 같은 날 두 건 · 철회)
C. 원공시↔첫 정정 짝: 원공시 접수번호의 원문이 '정정 전' 값을 그대로 갖고 있나
D. 2016 이전: 회사 지정 list.json 으로 옛 원공시가 오는지 + 원문 1~2건
수익률·시세는 건드리지 않는다. 결과: out_verify_capex.json
"""
import collections
import json
import os
import random
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import probe_capex as pc  # noqa: E402  (실측자 파서를 그대로 시험하려고 불러온다 — import 가 tag 를 바꾸므로 아래에서 되돌린다)
os.environ["KR_DART_TAG"] = "verify_capex"
os.environ["KR_DART_BUDGET"] = "70"
import kr_dart  # noqa: E402

DB = HERE / "kr_events_pilot.db"
RAW = HERE / "raw" / "verify_capex"
OUT = HERE / "out_verify_capex.json"
rnd = random.Random(777)


def D(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def get_doc(no):
    RAW.mkdir(parents=True, exist_ok=True)
    hit = sorted(RAW.glob("%s__*" % no))
    if hit:
        return "\n".join(p.read_text(encoding="utf-8") for p in hit)
    files = kr_dart.document(no)
    for n, t in files.items():
        (RAW / ("%s__%s" % (no, re.sub(r"[^0-9A-Za-z._-]", "_", n)))).write_text(t, encoding="utf-8")
    if not files:
        (RAW / ("%s__EMPTY" % no)).write_text("", encoding="utf-8")
    return "\n".join(files.values())


def alt_parse(txt):
    """실측자와 다른 길(행 단위)로 금액·자기자본·% 를 뽑는다 — 맞대조용."""
    rows = kr_dart.html_to_rows(txt)
    out = {}
    for r in rows:
        j = [re.sub(r"\s+", "", c) for c in r]
        for key, name in (("투자금액(원)", "amount"), ("자기자본(원)", "equity"), ("자기자본대비(%)", "pct")):
            for i, c in enumerate(j):
                if c.startswith(key) and i + 1 < len(j):
                    v = j[i + 1].replace(",", "")
                    if re.match(r"^-?\d+(\.\d+)?$", v):
                        out[name] = float(v)      # 정정 공시는 마지막(본문) 값이 남는다
    return out


def main():
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    res = {}
    # ------------------------------------------------------------ A. 색인
    q = lambda s, *a: con.execute(s, a).fetchall()
    N = "replace(report_nm,' ','')"
    a = {}
    a["scan_done"] = q("select pblntf_ty,count(*),min(bgn),max(end) from scan_done group by 1")
    a["plain_orig_by_year"] = dict(q("select substr(rcept_dt,1,4),count(*) from filing_index where pblntf_ty='I' and %s='신규시설투자등' group by 1" % N))
    a["plain_orig_total"] = sum(a["plain_orig_by_year"].values())
    a["auto_orig"] = q("select count(*) from filing_index where %s='신규시설투자등(자율공시)'" % N)[0][0]
    a["sub_orig"] = q("select count(*) from filing_index where %s like '신규시설투자등(%%자회사%%' or %s like '신규시설투자등(%%종속회사%%'" % (N, N))[0][0]
    a["all_orig_no_bracket"] = q("select count(*),count(distinct corp_code) from filing_index where %s like '%%시설투자%%' and %s not like '[%%'" % (N, N))[0]
    a["all_bracket"] = q("select substr(%s,1,instr(%s,']')),count(*) from filing_index where %s like '%%시설투자%%' and %s like '[%%' group by 1" % (N, N, N, N))
    a["by_ty"] = q("select pblntf_ty,count(*) from filing_index where %s like '%%시설투자%%' group by 1" % N)
    a["rm_jeong_orig"] = q("select count(*),sum(rm like '%%정%%') from filing_index where %s like '%%시설투자%%' and %s not like '[%%'" % (N, N))[0]
    a["rm_jeong_orig_ex2026"] = q("select count(*),sum(rm like '%%정%%') from filing_index where %s like '%%시설투자%%' and %s not like '[%%' and rcept_dt<'20260101'" % (N, N))[0]
    a["cls_orig"] = q("select corp_cls,count(*) from filing_index where %s like '%%시설투자%%' and %s not like '[%%' group by 1" % (N, N))
    a["cls_E_by_year"] = q("select substr(rcept_dt,1,4),count(*) from filing_index where %s like '%%시설투자%%' and %s not like '[%%' and corp_cls='E' group by 1" % (N, N))
    a["rm_values_orig"] = q("select rm,count(*) from filing_index where %s like '%%시설투자%%' and %s not like '[%%' group by 1 order by 2 desc" % (N, N))
    # 제목 변형으로 빠지는 것: '시설투자' 낱말은 없지만 같은 사건일 수 있는 제목
    a["variants_I"] = q("select %s,count(*) from filing_index where pblntf_ty='I' and %s not like '%%시설투자%%' and "
                        "(%s like '%%시설%%' or %s like '%%설비투자%%' or %s like '%%공장%%' or %s like '%%증설%%' or %s like '%%신규투자%%' or %s like '%%투자결정%%' or %s like '%%투자계획%%')"
                        " group by 1 order by 2 desc limit 40" % ((N,) * 9))
    a["variants_B"] = q("select %s,count(*) from filing_index where pblntf_ty='B' and (%s like '%%시설%%' or %s like '%%설비%%' or %s like '%%공장%%' or %s like '%%증설%%') group by 1 order by 2 desc limit 20" % ((N,) * 5))
    a["gita_withdraw"] = q("select %s,count(*) from filing_index where %s like '기타주요경영사항%%' and (%s like '%%철회%%' or %s like '%%중단%%' or %s like '%%취소%%') and (%s like '%%투자%%' or %s like '%%신축%%' or %s like '%%증설%%') group by 1 order by 2 desc limit 30" % ((N,) * 8))
    # 색인 총건수와 scan_done.total_count 맞는지(I)
    a["scan_total_vs_rows"] = q("select pblntf_ty,sum(total_count),sum(rows),sum(dup) from scan_done group by 1")
    a["index_rows"] = q("select pblntf_ty,count(*) from filing_index group by 1")
    # 첫 정정까지 걸린 날 — 따로 계산(의무 제목만, 회사별 순서)
    rows = q("select rcept_no,corp_code,corp_name,stock_code,corp_cls,%s,rcept_dt,rm from filing_index where %s like '%%시설투자%%' order by corp_code,rcept_no" % (N, N))
    recs = [dict(no=r[0], cc=r[1], cn=r[2], sc=r[3], cls=r[4], nm=r[5], dt=r[6], rm=r[7] or "") for r in rows]
    lags = []; orphan = 0; cur = None; curcc = None; seen_first = False
    first_corr_of = {}
    for r in recs:
        if r["cc"] != curcc:
            curcc, cur, seen_first = r["cc"], None, False
        if not r["nm"].startswith("["):
            cur, seen_first = r, False
        elif "정정" in r["nm"][:6]:
            if cur is None:
                orphan += 1
            elif not seen_first:
                lags.append((D(r["dt"]) - D(cur["dt"])).days); seen_first = True
                first_corr_of[cur["no"]] = r
    lags.sort()
    a["first_corr_lag"] = dict(n=len(lags), median=lags[len(lags) // 2], within7=sum(1 for x in lags if x <= 7), same_day=sum(1 for x in lags if x == 0))
    a["orphan_corr"] = orphan
    a["corr_total"] = sum(1 for r in recs if r["nm"].startswith("[") and "정정" in r["nm"][:6])
    # 같은 회사·같은 날 원공시
    sd = collections.defaultdict(list)
    for r in recs:
        if not r["nm"].startswith("["):
            sd[(r["cc"], r["dt"])].append(r)
    dups = [v for v in sd.values() if len(v) > 1]
    a["same_day_groups"] = len(dups); a["same_day_extra"] = sum(len(v) - 1 for v in dups)
    a["same_day_title_mix"] = collections.Counter(" + ".join(sorted(x["nm"] for x in v)) for v in dups).most_common(8)
    # rm '정' 이 붙었는데 색인에서 뒤따르는 정정을 못 찾는 원공시 / 반대
    origs = [r for r in recs if not r["nm"].startswith("[")]
    a["rm_jeong_but_no_corr_found"] = sum(1 for r in origs if "정" in r["rm"] and r["no"] not in first_corr_of)
    a["corr_found_but_no_rm_jeong"] = sum(1 for r in origs if "정" not in r["rm"] and r["no"] in first_corr_of)
    res["A_index"] = a

    # ------------------------------------------------------------ B. 표본
    used_by_prober = {p.name.split("__")[0] for p in (HERE / "raw" / "capex").glob("*")}
    plain_o = [r for r in recs if r["nm"] == "신규시설투자등" and r["no"] not in used_by_prober]

    def pick(lst, n):
        lst = sorted(lst, key=lambda r: r["no"])
        return rnd.sample(lst, min(n, len(lst)))

    sample = []
    sample += [("orig2016", r) for r in pick([r for r in plain_o if r["dt"][:4] == "2016"], 7)]
    sample += [("orig2017", r) for r in pick([r for r in plain_o if r["dt"][:4] == "2017"], 7)]
    got = {r["no"] for _, r in sample}
    sample += [("origE", r) for r in pick([r for r in plain_o if r["cls"] == "E" and r["no"] not in got], 4)]
    got = {r["no"] for _, r in sample}
    sample += [("origLate", r) for r in pick([r for r in plain_o if r["dt"] >= "20180101" and r["cls"] != "E" and r["no"] not in got], 4)]
    corr = [r for r in recs if r["nm"] == "[기재정정]신규시설투자등" and r["no"] not in used_by_prober]
    sample += [("corr", r) for r in pick(corr, 7)]
    sample += [("corr_attach", r) for r in pick([r for r in recs if r["nm"].startswith("[첨부정정]") and r["no"] not in used_by_prober], 1)]
    sample += [("auto", r) for r in pick([r for r in recs if r["nm"] == "신규시설투자등(자율공시)" and r["dt"] >= "20240101" and r["no"] not in used_by_prober], 6)]
    sample += [("sub", r) for r in pick([r for r in recs if r["nm"].startswith("신규시설투자등(자회사") and r["dt"] >= "20240101" and r["no"] not in used_by_prober], 6)]
    # 같은 날 두 건(의무+의무) 3쌍
    pp = [v for v in dups if all(x["nm"] == "신규시설투자등" for x in v) and len(v) == 2]
    for v in rnd.sample(sorted(pp, key=lambda v: v[0]["no"]), min(3, len(pp))):
        sample += [("sameday", v[0]), ("sameday", v[1])]
    sample += [("etc", r) for r in pick([r for r in recs if "철회" in r["nm"] and r["nm"].startswith("기타")], 2)]
    sample += [("etc", r) for r in recs if r["nm"] == "신규시설투자등(제2단계)"][:1]
    # C. 짝: 표본 원공시 중 첫 정정이 있는 것 6건의 그 정정
    pair_src = [r for lab, r in sample if lab.startswith("orig") and r["no"] in first_corr_of][:6]
    sample += [("pair_corr", dict(first_corr_of[r["no"]], pair_of=r["no"])) for r in pair_src]

    out_rows = []; stopped = None
    for lab, r in sample:
        try:
            txt = get_doc(r["no"])
        except kr_dart.BudgetError as e:
            stopped = str(e); break
        p = pc.parse(txt) if txt else dict(empty=True)
        alt = alt_parse(txt) if txt else {}
        row = dict(label=lab, no=r["no"], dt=r["dt"], cls=r["cls"], cn=r["cn"], nm=r["nm"], rm=r["rm"], pair_of=r.get("pair_of"),
                   bytes=len(txt.encode("utf-8")), alt=alt)
        row.update({k: p.get(k) for k in ("kind", "amount", "equity", "pct", "large", "purpose", "start", "end", "board_date",
                                           "is_corr", "corr_orig_date", "corr_items", "subsidiary", "has_form", "empty")})
        row["core_ok"] = all(p.get(f) not in (None, "") for f in pc.CORE)
        row["alt_match"] = all(alt.get(k) == p.get(k) for k in ("amount", "equity", "pct")) if alt else None
        if p.get("amount") and p.get("equity"):
            row["pct_calc"] = round(p["amount"] / p["equity"] * 100, 2)
        if p.get("board_date"):
            row["board_to_rcept"] = (D(r["dt"]) - D(p["board_date"].replace("-", ""))).days
        # 눈으로 볼 칸: '1.투자구분' 부터 30칸
        cs = pc.cells(txt) if txt else []
        ncs = [pc.norm(c) for c in cs]
        st = [i for i, c in enumerate(ncs) if re.match(r"^1\.?투자구분", c)]
        row["peek"] = [c[:60] for c in cs[st[-1]:st[-1] + 34]] if st else [c[:60] for c in cs[:40]]
        if lab in ("pair_corr", "corr", "corr_attach"):
            try:
                j = ncs.index("정정후")
                row["corr_table"] = [c[:80] for c in cs[j + 1:(st[-1] if st else j + 20)]][:24]
            except ValueError:
                row["corr_table"] = None
        if lab == "sub":
            row["sub_notes"] = [c[:160] for c in cs if "자기자본" in c and len(c) > 12][:4]
        row["time_like"] = re.findall(r"\d{1,2}:\d{2}", txt)[:3] if txt else []
        out_rows.append(row)
    res["B_rows"] = out_rows
    res["stopped"] = stopped

    # ------------------------------------------------------------ D. 2016 이전
    pre = {}
    try:
        # 앞선 원공시 없는 정정을 낸 회사 3곳 — 회사 지정 list 로 2010~2015 거래소공시를 본다
        orph = []
        cur = None; curcc = None
        for r in recs:
            if r["cc"] != curcc:
                curcc, cur = r["cc"], None
            if not r["nm"].startswith("["):
                cur = r
            elif cur is None and r["dt"] < "20170101" and r["nm"] == "[기재정정]신규시설투자등":
                orph.append(r)
        seen = set(); targets = []
        for r in sorted(orph, key=lambda r: r["no"]):
            if r["cc"] not in seen:
                seen.add(r["cc"]); targets.append(r)
        targets = rnd.sample(targets, min(3, len(targets)))
        cache = HERE / "raw" / "verify_capex" / "pre2016_list.json"
        if cache.exists():
            pre = json.loads(cache.read_text(encoding="utf-8"))
        else:
            for t in targets:
                js = kr_dart.api("list", corp_code=t["cc"], bgn_de="20100101", end_de="20151231", pblntf_ty="I",
                                 last_reprt_at="N", page_no=1, page_count=100)
                hits = [dict(no=x["rcept_no"], nm=x["report_nm"], dt=x["rcept_dt"], rm=x.get("rm")) for x in js.get("list", [])
                        if "시설투자" in re.sub(r"\s+", "", x["report_nm"])]
                pre[t["cn"]] = dict(status=js.get("status"), total=js.get("total_count"), total_page=js.get("total_page"),
                                    orphan_corr=t["no"], hits=hits)
            cache.write_text(json.dumps(pre, ensure_ascii=False), encoding="utf-8")
        # 가장 오래된 원공시 원문 2건
        olds = sorted([h for v in pre.values() for h in v["hits"] if not h["nm"].strip().startswith("[")], key=lambda h: h["no"])[:2]
        pre_docs = []
        for h in olds:
            txt = get_doc(h["no"])
            p = pc.parse(txt) if txt else {}
            pre_docs.append(dict(no=h["no"], dt=h["dt"], bytes=len(txt), core_ok=all(p.get(f) not in (None, "") for f in pc.CORE) if p else False,
                                 amount=p.get("amount"), equity=p.get("equity"), pct=p.get("pct"), start=p.get("start"), end=p.get("end"),
                                 board=p.get("board_date")))
        res["D_pre2016"] = dict(lists=pre, docs=pre_docs)
    except kr_dart.BudgetError as e:
        res["D_pre2016"] = dict(stopped=str(e), lists=pre)

    res["calls_used"] = kr_dart.used()
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    # ---- 짧게 찍기
    print(json.dumps(res["A_index"], ensure_ascii=False, indent=1, default=str))
    by = collections.defaultdict(list)
    for r in out_rows:
        by[r["label"]].append(r)
    for lab, g in by.items():
        print(lab, "n=%d core_ok=%d alt_match=%d empty=%d form=%d" % (len(g), sum(r["core_ok"] for r in g), sum(1 for r in g if r["alt_match"]),
                                                                        sum(1 for r in g if r.get("empty")), sum(1 for r in g if r.get("has_form"))))
    print("D:", json.dumps(res.get("D_pre2016"), ensure_ascii=False, default=str)[:3000])
    print("stopped:", stopped, "calls:", res["calls_used"])


if __name__ == "__main__":
    main()
