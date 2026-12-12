# -*- coding: utf-8 -*-
"""지식 장·결정 장 용량 구조 바꾸기 — 2026-12-12 (P33 · D71).

무엇: 매 세션 읽는 두 장에는 '살아 있는 것'만 두고, 끝난 것·한 분야에만 걸리는 것은 그 일을 할 때 읽는 파일로 **글자 그대로** 옮긴다.
  지식 장 `KNOWLEDGE.md`
    - 판정에 걸린 16행: 한 글자도 안 바꾼다.
    - 살아 있는 색인 줄: 근거 칸만 비운다(숫자는 카드에만). 비우기 전 줄은 카드에 글자 그대로 붙인다.
    - 닫힌 축의 색인 줄: 표에서 내려 `knowledge/closed.md` 에 글자 그대로. 장에는 '닫은 축' 절에 번호와 축 이름만.
  결정 장 `DECISIONS.md`
    - 한 분야에만 걸리는 결정 행: `decisions/<주제>.md` 로 글자 그대로. 장에는 주제마다 한 줄(번호 전부 + 꼭 지킬 말).
    - 그 밖의 행(판정·모델 · 어느 세션에서나 지킬 것): 한 글자도 안 바꾼다.

쓰는 법: 인자 없이 = 모의 실행(저장소는 그대로 · 결과는 `--out` 폴더에) / `--apply` = 저장소에 씀.
  python -X utf8 research/capacity_restructure_20261212.py --out <빈 폴더>
검사에서 하나라도 어긋나면 아무것도 쓰지 않고 끝난다(종료 코드 1).
분류표(아래 LIVE·CLOSED·D_TOPICS)는 사용자에게 보이고 승인받은 것만 적용한다.

[2026-12-12 적용 끝] 사용자 승인 뒤 `--apply` 로 한 번 적용했다 — **다시 돌리지 않는다**(옮길 줄이 이미 없어 검사에서 멈춘다). 기록·재현용으로 남긴다.
적용 뒤 손으로 더한 것: K41 줄의 K28 가리킴 · '닫은 축' 안내의 지도 §6 구절(기억 없는 시험 보강 — `research/RECALL_TESTSET_20261115.md` 12/12 밤).
"""
import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
import test_knowledge_sheets as ts  # noqa: E402

TODAY = "2026-12-12"
DNEW = 71

# ── 분류표 ──────────────────────────────────────────────────────────────
VERDICT16 = "K02 K15 K16 K17 K18 K19 K20 K23 K24 K25 K28 K34 K36 K37 K38 K40".split()
LIVE = "K01 K03 K04 K07 K08 K48 K14 K43 K21 K27 K30 K41 K31 K32 K42 K46 K35 K39 K45 K49".split()
CLOSED = [
    ("① 시장", "K05 K06 K09 K10 K11 K12 K13 K47 K51".split()),
    ("② 목록", ["K22"]),
    ("③ 종목", "K26 K29 K44 K52".split()),
    ("⑥ 돈", ["K33"]),
    ("⑦ 운용", ["K50"]),
]
D_TOPICS = [
    ("structure", "지식·기록 구조와 도구", [14, 38, 40, 46, 52, 53, 59, 63, 66],
     "상한은 올리지 않고 나눠서 푼다 · 판정에 걸린 줄은 판정 뒤(P19) · ⚠ 는 사용자에게 알린다",
     "지식 장·결정 장·카드·감시 장치·협업 도구를 고칠 때 먼저 읽는다."),
    ("display", "표시(텔레그램·공개 화면)", [22, 42, 49, 60, 62, 65, 68],
     "🚦 는 코스피·코스닥 두 덩어리 · 행동 라벨은 코스피에만 · 텔레그램에 0~10 점수 없음 · 직접 지시 말 금지",
     "텔레그램 문구·성적표·공개 페이지의 표시를 고칠 때 먼저 읽는다."),
]
D71_ROW = ("| D71 2026-12-12 | 두 장의 용량은 줄이기가 아니라 구조로 푼다 — 매 세션 읽는 장에는 살아 있는 것만: 지식 장은 색인 줄의 근거 칸을 비우고 "
           "닫힌 축은 이름만(`knowledge/closed.md`) · 결정 장은 한 분야에만 걸리는 결정을 `decisions/` 주제 파일로 · "
           "판정에 걸린 지식 16행과 결정 줄은 그대로 판정 뒤(P19) 🔁 ← D41 의 '한 번에'·D66 의 '행 옮기기는 판정 뒤' | | | |")

K_HEAD_ADD = (" **(2026-12-12 D71)** 색인 줄의 근거 칸은 비운다(숫자는 카드에만) · 새 줄은 180B 안쪽 · "
              "**닫힌 축은 표에서 내려 아래 '닫은 축'에 번호와 이름만 두고, 그 줄은 `knowledge/closed.md` 에 글자 그대로** — "
              "닫힌 축을 답하거나 인용하기 전에 그 파일이나 카드를 연다.")
K_CLOSED_HEAD = "## 닫은 축 — 다시 실험하지 않는다 (번호와 이름만 · 줄 전체는 `knowledge/closed.md` · 상세는 카드 `knowledge/K##.md`)"
K_CLOSED_INTRO = "답하거나 인용하기 전에 `knowledge/closed.md` 의 그 줄(결론·숫자·한계)이나 카드를 연다. 다시 열 조건도 거기 있다."
D_HEAD_ADD = (" **(2026-12-12 D71)** 한 분야에만 걸리는 결정은 `decisions/` 주제 파일에 한 행으로 적고 아래 A-2 에 번호를 잇는다 — "
              "이 장에는 어느 세션에서나 지킬 결정과 판정·모델 결정만 둔다.")
D_A2_HEAD = "## A-2. 주제 파일로 옮긴 결정 — 그 분야 일을 시작할 때 그 파일을 읽는다 (행은 글자 그대로 · 2026-12-12 D71)"

b = lambda s: len(s.encode("utf-8"))  # noqa: E731
fails = []


def check(name, ok, detail=""):
    print(("  OK  " if ok else "  FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def load(rel):
    raw = (REPO / rel).read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    return raw, eol


def cells_of(ln):
    c = ln[2:-2].split(" | ")
    return c if "| " + " | ".join(c) + " |" == ln else None


def build_knowledge():
    raw, eol = load("KNOWLEDGE.md")
    lines = raw.split(eol)
    closed_ids = [k for _, ks in CLOSED for k in ks]
    out, live_old, closed_old, seen = [], {}, {}, []
    for ln in lines:
        m = re.match(r"^\| (K\d{2,3}) ", ln)
        if not m:
            if ln.startswith("**쓰는 법**"):
                ln = ln + K_HEAD_ADD
            if ln.startswith("## 어긋남"):
                out += [K_CLOSED_HEAD, K_CLOSED_INTRO]
                for place, ks in CLOSED:
                    out.append(f"- {place}: " + " / ".join(f"{k} {closed_old[k][1][1]}" for k in ks))
                out.append("")
            out.append(ln)
            continue
        kid = m.group(1); seen.append(kid)
        if kid in VERDICT16:
            out.append(ln); continue
        c = cells_of(ln)
        if c is None or len(c) != 6 or f"knowledge/{kid}.md" not in c[5]:
            fails.append(f"{kid} 줄을 여섯 칸으로 못 나눔"); out.append(ln); continue
        if kid in closed_ids:
            closed_old[kid] = (ln, c); continue
        if kid not in LIVE:
            fails.append(f"{kid} 가 분류표에 없다"); out.append(ln); continue
        live_old[kid] = ln
        out.append("| " + " | ".join([c[0], c[1], c[2], "", c[4], c[5]]) + " |")
    new = eol.join(out)

    print("\n[지식 장 검사]")
    check("표의 번호 52개가 판정 16 + 살아 있는 줄 + 닫은 축으로 빠짐없이 나뉜다",
          sorted(seen) == sorted(VERDICT16 + LIVE + closed_ids) and len(seen) == len(set(seen)), f"{len(seen)}개")
    old_v = [ln for ln in lines if re.match(r"^\| (K\d{2,3}) ", ln) and ln.split(" ")[1] in VERDICT16]
    new_v = [ln for ln in out if re.match(r"^\| (K\d{2,3}) ", ln) and ln.split(" ")[1] in VERDICT16]
    check("판정에 걸린 16행이 글자·순서 그대로", old_v == new_v and len(new_v) == 16)
    tail = lambda t: t[t.index("## 어긋남"):]  # noqa: E731
    check("'어긋남'·'열린 것' 절이 글자 그대로", tail(raw) == tail(new))
    check("머리말 첫 줄(마지막 정리 날짜)이 그대로", lines[0] == out[0])
    for kid, ln in live_old.items():
        c = cells_of(ln); n = [x for x in out if x.startswith(f"| {kid} ")][0]; cn = n[2:-2].split(" | ")
        if not (cn[:3] == c[:3] and cn[3] == "" and cn[4:] == c[4:]):
            fails.append(f"{kid} 살아 있는 줄이 근거 칸 말고도 바뀜")
    check("살아 있는 줄은 근거 칸만 비었다", not any("근거 칸 말고도" in f for f in fails))
    miss = [m for m in sorted(ts.ledger_ids()) if not re.search(rf"(?<![A-Za-z0-9_]){re.escape(m)}(?![A-Za-z0-9_])", new)]
    check("원장 모델 이름이 지식 장에 모두 남는다", not miss, str(miss))
    check("닫은 축의 번호가 '닫은 축' 절에 모두 있다", all(re.search(rf"(?<!\d){k} ", new[new.index(K_CLOSED_HEAD):new.index("## 어긋남")]) for k in closed_ids))
    check(f"크기 상한 안쪽({b(new):,}B ≤ {ts.CAPS['KNOWLEDGE.md']:,}B)", b(new) <= ts.CAPS["KNOWLEDGE.md"])

    closed_md = [f"# knowledge/closed.md — 닫은 축의 색인 줄 ({TODAY} 시작 · D71 · 매 세션 읽지 않는다 — 그 축을 다룰 때 연다)", "",
                 "**지위**: `KNOWLEDGE.md` 표에 있던 줄을 **글자 그대로** 옮긴 것이다. 닫힌 축의 결론·숫자·한계를 한 번에 본다. "
                 "더 자세한 것과 다시 열 조건은 카드 `knowledge/K##.md`, 판정·등록에 쓸 숫자는 정본에서 직접. "
                 "크기 상한 없음. 새로 닫힌 결론은 여기 한 줄 + `KNOWLEDGE.md` '닫은 축'에 번호와 이름 — 장의 표에는 줄을 만들지 않는다. "
                 "살아 있던 줄이 닫히면 표에서 여기로 내린다(근거 칸은 카드의 '색인 줄 원문'에서 되살린다). 다시 열리면 표로 올린다.", ""]
    for place, ks in CLOSED:
        closed_md += [f"## {place}", "", "| ID·자리 | 축 | 결론 | 근거 | 닫힌 이유 / 재검 조건 | 정본 |", "|---|---|---|---|---|---|"]
        closed_md += [closed_old[k][0] for k in ks] + [""]
    closed_txt = "\n".join(closed_md)
    check("닫은 축 16줄이 closed.md 에 글자 그대로", all(closed_old[k][0] in closed_txt for k in closed_ids))

    cards = {}
    for kid in LIVE + closed_ids:
        p = f"knowledge/{kid}.md"; craw, ceol = load(p)
        if "## 이력" not in craw:
            fails.append(f"{p} 에 '## 이력' 절이 없다"); continue
        body = craw.rstrip()
        if kid in LIVE:
            block = ceol.join([f"## 색인 줄 원문 ({TODAY} 근거 칸을 비우기 직전 `KNOWLEDGE.md` 의 한 줄 — 글자 그대로)", "```text", live_old[kid], "```", "", ""])
            i = body.rindex("## 이력")
            body = body[:i] + block + body[i:]
            note = f"- {TODAY} `KNOWLEDGE.md` 색인 줄의 근거 칸을 비움 — 숫자는 이 카드에만 둔다(D71 · `research/capacity_restructure_20261212.py` · 비우기 전 줄은 위 '색인 줄 원문')."
        else:
            note = f"- {TODAY} 닫은 축으로 내림 — `KNOWLEDGE.md` 에는 번호와 이름만, 색인 줄은 `knowledge/closed.md` 에 글자 그대로(D71 · `research/capacity_restructure_20261212.py`)."
        cards[p] = (body + ceol + note + ceol).encode("utf-8")
    check("살아 있는 줄 20개의 비우기 전 줄이 카드에 글자 그대로 들어간다", all(live_old[k] in cards[f"knowledge/{k}.md"].decode("utf-8") for k in LIVE if f"knowledge/{k}.md" in cards))
    return raw, new, closed_txt, cards, live_old, closed_old


def build_decisions():
    raw, eol = load("DECISIONS.md")
    lines = raw.split(eol)
    moved_ids = [i for t in D_TOPICS for i in t[2]]
    out, moved = [], {}
    for ln in lines:
        m = re.match(r"^\| D(\d{2,3}) ", ln)
        if m and int(m.group(1)) in moved_ids:
            moved[int(m.group(1))] = ln; continue
        if ln.startswith("**쓰는 법**"):
            ln = ln + D_HEAD_ADD
        if ln.startswith("## B."):
            out.append(D_A2_HEAD)
            for slug, name, ids, keep, _ in D_TOPICS:
                nums = " ".join(f"D{i:02d}" + ("(D41)" if i == 40 else "") for i in ids) + (f" D{DNEW}" if slug == "structure" else "")  # D41 은 제 행이 없고 D40 행 안에 있다
                out.append(f"- **{name}** `decisions/{slug}.md`: {nums} — {keep}")
            out.append("")
        out.append(ln)
    new = eol.join(out)
    topics = {}
    for slug, name, ids, keep, when in D_TOPICS:
        rows = [moved[i] for i in ids if i in moved] + ([D71_ROW] if slug == "structure" else [])
        topics[f"decisions/{slug}.md"] = "\n".join([
            f"# decisions/{slug}.md — {name}에 관한 사용자 결정 ({TODAY} 시작 · D71 · 매 세션 읽지 않는다)", "",
            f"`DECISIONS.md` 에 있던 행을 **글자 그대로** 옮겼다. {when} 원문(사용자 말·이유·범위)은 `DECISIONS_LOG.md` 의 그 번호. "
            "한 행 = 한 결정이고, 나중 결정이 앞 결정을 바꿔도 둘 다 남긴다(\"← D## 바꿈\"). 이 주제의 새 결정은 여기 한 행 + `DECISIONS.md` A-2 의 번호 목록에 번호. "
            f"꼭 지킬 말: {keep}. 크기 상한 없음.", "",
            "| ID·날짜 | 결정 | 이유·맥락 | 효력 | 출처 |", "|---|---|---|---|---|"] + rows + [""])

    print("\n[결정 장 검사]")
    check(f"옮길 {len(moved_ids)}행을 모두 찾았다", sorted(moved) == sorted(moved_ids))
    keep_old = [ln for ln in lines if re.match(r"^\| D\d{2,3}", ln) and ln not in moved.values()]
    keep_new = [ln for ln in out if re.match(r"^\| D\d{2,3}", ln)]
    check(f"남는 {len(keep_old)}행이 글자·순서 그대로", keep_old == keep_new)
    check("옮긴 행이 주제 파일에 글자 그대로", all(any(ln in t for t in topics.values()) for ln in moved.values()))
    check("옮긴 행에 모델 이름·🔒 가 없다", not any(re.search(r"v3\d|lv_|ls_t1|sv_|le_a|qs_a|px_a|ld_a|🔒", ln) for ln in moved.values()))
    tail = lambda t: t[t.index("## B."):]  # noqa: E731
    check("§B(대기 안내)가 글자 그대로", tail(raw) == tail(new))
    log = (REPO / ts.LOG_FILE).read_text(encoding="utf-8") + f"\n## D{DNEW} · {TODAY} · (모의)\n"
    nxt, bad = ts.decision_ids(new + "\n" + "\n".join(topics.values()), log)
    check(f"결정 번호 검사(장 + 주제 파일 + 이력) 문제 없음 · 다음 번호 D{nxt}", not bad and nxt == DNEW + 1, "; ".join(bad))
    check("옮긴 번호가 모두 결정 장의 A-2 에 있다", all(re.search(rf"(?<![A-Za-z0-9])D{i:02d}(?!\d)", new[new.index(D_A2_HEAD):new.index("## B.")]) for i in moved_ids + [DNEW]))
    check(f"크기 상한 안쪽({b(new):,}B ≤ {ts.CAPS['DECISIONS.md']:,}B)", b(new) <= ts.CAPS["DECISIONS.md"])
    return raw, new, topics, moved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="모의 실행 결과를 둘 폴더(저장소 밖)")
    ap.add_argument("--apply", action="store_true", help="저장소에 쓴다")
    a = ap.parse_args()
    if "\n## 닫은 축" in load("KNOWLEDGE.md")[0] or (REPO / "decisions").exists():
        print("이미 적용된 저장소다(2026-12-12 D71) — 아무것도 하지 않는다. 이 스크립트는 기록·재현용으로 남겨 둔 것이다."); return 1
    k_old, k_new, closed_txt, cards, live_old, closed_old = build_knowledge()
    d_old, d_new, topics, moved = build_decisions()

    print("\n[크기]")
    for name, o, n in (("KNOWLEDGE.md", k_old, k_new), ("DECISIONS.md", d_old, d_new)):
        cap = ts.CAPS[name]
        print(f"  {name}: {b(o):,}B → {b(n):,}B (−{b(o) - b(n):,}) · 남는 자리 {cap - b(o):,}B → {cap - b(n):,}B")
    live_new = [ln for ln in k_new.splitlines() if re.match(r"^\| (K\d{2,3}) ", ln) and ln.split(" ")[1] in LIVE]
    print(f"  살아 있는 줄 {len(live_new)}개 평균 {sum(b(x) + 1 for x in live_new) / len(live_new):.0f}B · 가장 긴 줄 "
          + ", ".join(f"{x.split(' ')[1]}({b(x) + 1})" for x in sorted(live_new, key=b)[-4:]))
    sec = k_new[k_new.index(K_CLOSED_HEAD):k_new.index("## 어긋남")]
    print(f"  '닫은 축' 절 {b(sec):,}B(16축 · 축 하나에 평균 {(b(sec) - b(K_CLOSED_HEAD) - b(K_CLOSED_INTRO)) / 16:.0f}B) · 내린 줄의 원래 크기 {sum(b(v[0]) + 1 for v in closed_old.values()):,}B")
    print(f"  closed.md {b(closed_txt):,}B · 주제 파일 " + " · ".join(f"{p} {b(t):,}B" for p, t in topics.items()))

    files = {"KNOWLEDGE.md": k_new.encode("utf-8"), "DECISIONS.md": d_new.encode("utf-8"), "knowledge/closed.md": closed_txt.encode("utf-8")}
    files.update({p: t.encode("utf-8") for p, t in topics.items()})
    files.update(cards)
    if fails:
        print(f"\n❌ 검사 실패 {len(fails)}건 — 아무것도 쓰지 않음: " + " / ".join(fails)); return 1
    root = REPO if a.apply else (Path(a.out) if a.out else None)
    if root is None:
        print("\n✅ 검사 통과(쓰지 않음 — `--out 폴더` 또는 `--apply`)"); return 0
    for rel, data in files.items():
        p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
    print(f"\n✅ 검사 통과 · {len(files)}개 파일을 {'저장소' if a.apply else root} 에 씀")
    return 0


if __name__ == "__main__":
    sys.exit(main())
