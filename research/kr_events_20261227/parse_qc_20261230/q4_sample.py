# -*- coding: utf-8 -*-
"""q4_sample.py — 눈 검수 표본 뽑기(씨앗 20261230 · 00_CRITERIA.md). 읽는 쪽에는 원문 글만 준다(파서 값 없음). 글 파일은 저장소 밖 폴더에."""
import html, json, random, re, sys
from collections import defaultdict
from pathlib import Path
import qc_lib as L
def txt(files):
    t = "\n".join(files.values()); t = re.sub(r"(?is)<(style|script).*?</\1>", " ", t); t = re.sub(r"(?i)</T[DHEU]>", " | ", t); t = re.sub(r"(?i)</(TR|P|TITLE)>|<BR/?>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)); t = re.sub(r"[ \t\xa0]+", " ", t); return re.sub(r"\n\s*\n+", "\n", t).strip()
def main():
    import collect_main_check as cc, collect_main as cm, pilot_retire as pr
    dst = Path(sys.argv[1]); dst.mkdir(parents=True, exist_ok=True); rnd = random.Random(20261230)
    fz = json.loads((L.KR / "out_prereg_freeze.json").read_text(encoding="utf-8")); raw = L.ro("raw_main.db")
    def doc(r):
        z = raw.execute("SELECT zip FROM doc WHERE rcept_no=? AND status='000'", (r,)).fetchone(); return cc.unzip(z[0]) if z else cc.old_doc(r)
    dt = dict(L.ro("kr_events_pilot.db").execute("SELECT rcept_no,rcept_dt FROM filing_index WHERE report_nm LIKE '%공급계약%'"))
    by = defaultdict(list)
    for r in sorted(cm.targets()["supply"]): by[dt[r][:4]].append(r)
    for y in by: rnd.shuffle(by[y])
    sup, ys = [], sorted(by)
    while len(sup) < 60: sup.append(by[ys[len(sup) % len(ys)]].pop())
    S = {"trust": rnd.sample(sorted(fz["trust"]["main_list"]), 40), "retire": rnd.sample(sorted(fz["retire"]["main_list"]), 40), "supply": sup}
    for a, l in S.items():
        n = 20
        for i in range(0, len(l), n):
            (dst / ("%s_%d.txt" % (a, i // n + 1))).write_text("\n\n".join("=====[%s]=====\n%s" % (r, txt(pr.load_doc(r) if a == "retire" else doc(r))) for r in l[i:i + n]), encoding="utf-8")
    (L.QC / "out_q4_sample.json").write_text(json.dumps(S, indent=1), encoding="utf-8")
    for p in sorted(dst.glob("*.txt")): print(p.name, p.stat().st_size)
if __name__ == "__main__": main()
