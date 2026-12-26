# -*- coding: utf-8 -*-
"""지식 장·결정 장 정리 2단계의 앞부분(P19 · D113 초안) — 2026-12-26. 줄을 글자 그대로 옮기기만 한다.

  python -X utf8 research/ledger_tidy_20261226.py            # 모의 실행(안 씀) + 검사
  python -X utf8 research/ledger_tidy_20261226.py --apply    # 검사를 모두 통과하면 씀
  python -X utf8 research/ledger_tidy_20261226.py --verify   # 적용 뒤: HEAD 의 모든 표 행이 지금 작업본 어딘가에 글자 그대로 있는지
남은 판정 둘(ls_t1 h60 P05 · lv_e 2차 P07)에 걸린 줄은 건드리지 않는다. 문장은 새로 쓰지 않는다(색인 줄은 근거 칸을 비우고 정본 칸만 카드로)."""
import re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
K_CARD = "K02 K15 K16 K19 K20 K25 K28 K34 K37".split()          # 카드로 + 장에는 근거 칸을 비운 색인 줄
K_CLOSE = {"K17": "② 목록"}                                        # 카드로 + closed.md + 장에는 이름만
K_KEEP = "K18 K23 K24 K36 K38 K40".split()                        # 남은 판정 둘·판정 규약에 걸림 — 글자 그대로
D_VERDICT = "D06 D13 D19 D25 D37 D58 D73 D86".split()             # → decisions/verdicts.md
D_RESEARCH = "D23 D26".split()                                    # → decisions/research.md
NL = "\n"
TABLE = "| ID·날짜 | 결정 | 이유·맥락 | 효력 | 출처 |" + NL + "|---|---|---|---|---|" + NL
VHEAD = ("# decisions/verdicts.md — 끝난 모델 판정에 관한 사용자 결정 (2026-12-26 시작 · D71 순서대로 · D113 · 매 세션 읽지 않는다)" + NL + NL
  + "`DECISIONS.md` 에 있던 행을 **글자 그대로** 옮겼다. 끝난 판정(v30 2차 · px_a · sv_b · v32a)을 다시 다루거나 새 판정의 선례를 찾을 때 먼저 읽는다. "
  "원문은 `DECISIONS_LOG.md`(D40~)·보관소의 그 번호, 라벨의 정본은 각 판정문. 한 행 = 한 결정이고 나중 결정이 앞 결정을 바꿔도 둘 다 남긴다. "
  "**아직 안 끝난 판정(ls_t1 h60 · lv_e 2차)과 판정 규약 결정은 `DECISIONS.md` 에 그대로 있다** — 끝나면 여기로 내린다(P19). "
  "**꼭 지킬 말**: 끝난 라벨은 다시 판정하지 않는다 · sv_b 의 보류 조건 예외는 선례가 아니다(D37) · v30 은 챔피언 유지, 라벨 병기(D19) · v32a 는 노이즈 — 유지·가중 0(D86). 크기 상한 없음." + NL + NL)
A2 = ("- **끝난 판정** `decisions/verdicts.md`: D06 D13 D19 D25 D37 D58 D73 D86 — v30 챔피언 유지·라벨 병기(D19) · sv_b 적재 유지, 보류 조건 예외는 선례 아님(D37) · v32a 노이즈·가중 0(D86) · 월간 재시험 안 함(D06)" + NL)


def rd(f): return (REPO / f).read_bytes().decode("utf-8")
def cells(ln): return [c.strip() for c in re.split(r"(?<!\\)\|", ln)[1:-1]]
def row(text, rid):
    m = [ln for ln in text.split(NL) if ln.startswith(f"| {rid} ")]; assert len(m) == 1, (rid, len(m)); return m[0]
def sub1(t, a, b):
    assert t.count(a) == 1, (t.count(a), a[:70]); return t.replace(a, b)


def card(kid, ln, idx, closed):
    c = cells(ln); place = c[0][len(kid):].strip() or "자리 미기재"; e = "(옮길 때 채우지 않음 — 원문 행에 없다. 이 번호를 다시 볼 때 정본에서 채운다)"
    return NL.join([f"# {kid} — {c[1]} (자리 {place})", "", "옛 행을 2026-12-26 에 글자 그대로 옮긴 카드다. 아래 칸은 원문 행의 칸을 그대로 나눠 담았고, 새로 쓴 해석은 없다.", "",
        f"- 상태: {'닫음' if closed else e}   · 결론 종류: {e}", f"- 결론(한정해서): {c[2]}", f"- 비교 기준: {e}   · 진입·측정 시점: {e}", f"- 근거: {c[3]}",
        "- 독립 재현: (따로 적힌 칸이 없었다 — 근거·재검 칸에 'Codex 일치'·'재현'이 적혀 있으면 그것이 전부)",
        f"- 닫힌 이유 / 재검 조건(원문 칸 그대로 — 적용 범위·오독 방지도 여기 섞여 있다): {c[4]}",
        f"- 정본: {c[5]}   · 근거 확인일: (옮긴 날 숫자를 정본과 다시 맞춰 보지 않았다 — 행의 글자를 옮기기만 함)", f"- 관련: {e}", f"- 꼬리표: {e}", "",
        "## 원문 행 (2026-12-26 옮기기 직전 `KNOWLEDGE.md` 의 한 줄 — 글자 그대로)", "```text", ln, "```", "", "## 이력",
        f"- 2026-12-26 옛 행을 카드로 옮김(`research/ledger_tidy_20261226.py` · 내용 불변 · D113). 이보다 앞선 문구가 있으면 `KNOWLEDGE_ARCHIVE.md` 의 `{kid}` 절.", ""])


def build():
    out = {}; K, D, C, R = rd("KNOWLEDGE.md"), rd("DECISIONS.md"), rd("knowledge/closed.md"), rd("decisions/research.md")
    for kid in K_CARD + list(K_CLOSE):
        ln = row(K, kid); c = cells(ln); assert len(c) == 6, kid
        idx = f"| {c[0]} | {c[1]} | {c[2]} |  | {c[4]} | knowledge/{kid}.md |"
        assert not (REPO / f"knowledge/{kid}.md").exists(), kid
        out[f"knowledge/{kid}.md"] = card(kid, ln, idx, kid in K_CLOSE)
        if kid in K_CLOSE:
            K = sub1(K, ln + NL, ""); full = f"| {c[0]} | {c[1]} | {c[2]} | {c[3]} | {c[4]} | knowledge/{kid}.md |"
            C = sub1(C, row(C, "K22"), full + NL + row(C, "K22")); K = sub1(K, "- ② 목록: K22 ", f"- ② 목록: {kid} {c[1]} / K22 ")
        else:
            K = sub1(K, ln, idx)
    K = sub1(K, "판정에 걸린 16행은 옛 모양 그대로)", "남은 판정 둘·규약에 걸린 6행 K18·K23·K24·K36·K38·K40 은 옛 모양 그대로 — 나머지 10행은 12/26 에 카드로, D113)")
    V = VHEAD + TABLE
    for d in D_VERDICT + D_RESEARCH:
        ln = row(D, d); D = sub1(D, ln + NL, "")
        if d in D_VERDICT: V += ln + NL
        else: R = R.rstrip() + NL + ln + NL
    D = sub1(D, "- **연구·새 트랙** `decisions/research.md`: D15 D34 ", A2 + "- **연구·새 트랙** `decisions/research.md`: D15 D23 D26 D34 ")
    D = sub1(D, "값을 본 뒤 조건을 고치지 않는다(D81)", "값을 본 뒤 조건을 고치지 않는다(D81) · 국면 게이트는 가설일 뿐 등록 전(D23) · 아이디어 지도 세 갈래 번갈아(D26)")
    D = sub1(D, " D85 D105 — ", " D85 D105 D113 — ")
    R = sub1(R, "국면 게이트(D23)·아이디어 지도(D26)는 여러 분야가 섞인 행이라 `DECISIONS.md` 에 그대로 있다(P19).", "국면 게이트(D23)·아이디어 지도(D26)는 모의 계좌·자료 수집 조항도 섞인 행이라 통째로 옮겼다(12/26 D113) — 모의 계좌·돈 일을 할 때도 이 두 행을 본다.")
    out.update({"KNOWLEDGE.md": K, "DECISIONS.md": D, "knowledge/closed.md": C, "decisions/research.md": R, "decisions/verdicts.md": V})
    return out


def head(f): return subprocess.run(["git", "show", f"HEAD:{f}"], cwd=REPO, capture_output=True).stdout.decode("utf-8").replace("\r\n", "\n")


def verify():
    files = ["KNOWLEDGE.md", "DECISIONS.md", "DECISIONS_LOG.md", "DECISIONS_PENDING.md", "PROMISES.md", "PITFALLS.md", "WHERE.md", *[str(p.relative_to(REPO)).replace("\\", "/") for d in ("knowledge", "decisions", "pitfalls") for p in sorted((REPO / d).glob("*.md"))]]
    now = {f: rd(f).replace("\r\n", "\n").split("\n") for f in files}; pool = {ln: f for f, ls in now.items() for ln in ls}; bad = 0
    old = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD", "KNOWLEDGE.md", "DECISIONS.md", "DECISIONS_LOG.md", "DECISIONS_PENDING.md", "PROMISES.md", "PITFALLS.md", "WHERE.md", "knowledge", "decisions", "pitfalls"], cwd=REPO, capture_output=True, text=True).stdout.split()
    n = 0; gone = []
    for f in old:
        for ln in head(f).split("\n"):
            if ln.strip():
                n += 1
                if ln not in pool: gone.append((f, ln))
    print(f"HEAD 의 줄 {n} · 글자 그대로 남은 줄 {n-len(gone)} · 고쳐진 줄 {len(gone)}")
    def only_added(o):   # 옛 글자가 순서대로 다 남고 한 곳에 더해지기만 했나
        for x in pool:
            if x[:8] == o[:8] and len(x) >= len(o):
                k = next((i for i, (p, q) in enumerate(zip(o, x)) if p != q), len(o))
                if x.endswith(o[k:]): return True
        return False
    for f, ln in gone:
        isrow = bool(re.match(r"^\| [KDP]\d", ln)); add = only_added(ln); bad += isrow and not add
        print(("  + 덧붙이기만 " if add else "  ✗ 표 행 유실 " if isrow else "  · 안내 글 고침 ") + f + " :: " + ln[:110])
    print("표 행(K·D·P) 유실", bad); return bad


if __name__ == "__main__":
    if "--verify" in sys.argv: sys.exit(1 if verify() else 0)
    out = build(); b = lambda s: len(s.encode("utf-8"))
    for kid in K_KEEP: assert row(rd("KNOWLEDGE.md"), kid) == row(out["KNOWLEDGE.md"], kid)
    moved = set(D_VERDICT + D_RESEARCH)
    for ln in rd("DECISIONS.md").split(NL):
        m = re.match(r"^\| (D\d+)", ln)
        if m: assert ln in out["DECISIONS.md"] if m.group(1) not in moved else (ln in out["decisions/verdicts.md"]) != (ln in out["decisions/research.md"]), ln[:40]
    for f in ("KNOWLEDGE.md", "DECISIONS.md"): print(f, b(rd(f)), "→", b(out[f]))
    if "--apply" in sys.argv:
        for f, t in out.items(): (REPO / f).write_bytes(t.encode("utf-8"))
        print("씀", len(out))
