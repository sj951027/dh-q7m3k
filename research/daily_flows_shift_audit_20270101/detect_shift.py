# -*- coding: utf-8 -*-
"""수급표 종가 밀림 탐지기 — 읽기 전용 · 네트워크 없음 · 개수와 기간만 출력한다(가격·수익률 없음).

    python detect_shift.py                       # 요약
    python detect_shift.py --write               # out/ 에 요약과 구간표(가격 없음)를 쓴다
    python detect_shift.py --cells work/cells.csv  # 밀린 칸 목록(종목·날짜·값이 바뀌는지) — 판정 때 견줄 용도
    종료코드 0 = 고칠 칸 없음 · 3 = 값이 다르거나 못 정한 칸·보류·못가림이 있음"""
import argparse
import sys
from pathlib import Path

import shift_core as sc

HERE = Path(__file__).resolve().parent
PERIODS = [("~2026-07-05", "0", "20260706"), ("2026-07-06~09-10", "20260706", "20260911"),
           ("2026-09-11~11-03", "20260911", "20261104"), ("2026-11-04~", "20261104", "9")]


def scan(db):
    con = sc.open_ro(db)
    try:
        f, days = sc.classify(sc.load_flows(con), sc.load_prices(con), sc.load_fixed(con))
    finally:
        con.close()
    return f, days, sc.plan(f)


def report(f, p):
    out = [f"자료: {f.date.min()} ~ {f.date.max()} · 마지막 수집 {f.fetched_at.max()} · 전체 {len(f):,}칸 · {f.ticker.nunique():,}종목", "",
           "| 기간(행 날짜) | 확정 칸 | 밀린 응답이 쓴 칸 | 종목 | **값이 다른 칸** | 종목 | 참값을 몰라 못 정한 칸 | 값이 다른 칸의 날짜 |", "|---|---|---|---|---|---|---|---|"]
    conf = f[(f.age > 0) & f.close.notna()]
    for name, a, b in PERIODS + [("전체", "0", "9")]:
        x = p[(p.date >= a) & (p.date < b)]
        y, z = x[x.changed & (x.how != "비움")], x[x.how == "비움"]
        n = int(((conf.date >= a) & (conf.date < b)).sum())
        span = f"{y.date.min()} ~ {y.date.max()}" if len(y) else "-"
        out.append(f"| {name} | {n:,} | {len(x):,} | {x.ticker.nunique()} | **{len(y):,}** ({len(y) / max(n, 1):.2%}) | {y.ticker.nunique()} | {len(z):,} | {span} |")
    y = p[p.changed & (p.how != "비움")]
    live = y[~y.settled]
    out += ["", f"- 값이 다른 칸 {len(y):,} = 굳은 칸(30거래일 창을 벗어나 다시 안 쓰임) {int(y.settled.sum()):,} + 아직 다시 쓰이는 칸 {len(live):,}({live.ticker.nunique()}종목)",
            "- 되돌리는 길(옛 사본 없이): " + " · ".join(f"{k} {v:,}" for k, v in p[p.changed].how.value_counts().items()),
            "- **사람이 볼 칸**: " + (held_text(p) if (p.how == "보류").any() else "보류 0") + f" · 못가림 {int((f.kind == '못가림').sum()):,}",
            "- 밀린 응답이 쓴 칸의 첫 수집일 / 마지막 수집일: " + (f"{p.fetched_at.min()} / {p.fetched_at.max()}" if len(p) else "-"),
            "- 나머지: " + " · ".join(f"{k} {v:,}" for k, v in f.kind.value_counts().items() if k != "밀림"),
            "- 낱말: 안쪽 = 바로 앞 거래일 칸에 든 값으로 되돌림 · 시세표 = 시세표 종가로 되돌림 · 비움 = 참값을 몰라 비움 · 정상 = 정상 응답이 쓴 칸 · "
            "빈칸 = 원래 종가가 없는 칸 · 제날짜 = 밀린 흔적이 있으나 값은 맞는 칸(상장폐지 종목)"]
    chk = f[(f.date <= sc.OFFICIAL_UNTIL) & (f.age > 0) & (f.vol > 0) & f.close.notna()]
    own = ((chk.close - chk.px).abs() <= 1.01) & ((chk.close - chk.px_next).abs() > 1.01)
    nex = ((chk.close - chk.px_next).abs() <= 1.01) & ((chk.close - chk.px).abs() > 1.01)
    sh, ok = chk.kind == "밀림", chk.kind == "정상"
    out += ["", "흔적이 맞는지 시세표 종가로 따로 확인(2026-09-10 까지 · 거래된 날 · 분할 배수가 안 낀 칸만 가려진다):", "",
            "| 흔적 | 제 날짜 값하고만 맞음 | 다음 거래일 값하고만 맞음 |", "|---|---|---|",
            f"| 밀림 | {int((own & sh).sum()):,} | {int((nex & sh).sum()):,} |", f"| 정상 | {int((own & ok).sum()):,} | {int((nex & ok).sum()):,} |"]
    return "\n".join(out)


def held_text(p):
    h = p[p.how == "보류"]
    return f"보류 {len(h):,}칸(" + ", ".join(f"{t} {d}" for t, d in zip(h.ticker[:10], h.date[:10])) + (" …" if len(h) > 10 else "") + ")"


def blocks(p):
    g = p[p.changed].assign(unknown=p.how == "비움").groupby("ticker")
    return g.agg(first=("date", "min"), last=("date", "max"), cells=("date", "size"), unknown=("unknown", "sum"), settled=("settled", "sum")).reset_index()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(sc.default_db()))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--cells")
    a = ap.parse_args(argv)
    f, _, p = scan(a.db)
    text = report(f, p)
    print(text)
    if a.write:
        (HERE / "out").mkdir(exist_ok=True)
        (HERE / "out" / "SHIFT_SUMMARY.md").write_text("# 수급표 종가 밀림 — 탐지 결과(개수·기간만)\n\n" + text + "\n", encoding="utf-8", newline="\n")
        blocks(p).to_csv(HERE / "out" / "shift_blocks.csv", index=False, encoding="utf-8", lineterminator="\n")
    if a.cells:
        Path(a.cells).parent.mkdir(parents=True, exist_ok=True)
        p.assign(unknown=p.how == "비움")[["ticker", "date", "changed", "unknown", "settled"]].to_csv(a.cells, index=False, encoding="utf-8", lineterminator="\n")
    return 3 if p.changed.any() or (p.how == "보류").any() or (f.kind == "못가림").any() else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
