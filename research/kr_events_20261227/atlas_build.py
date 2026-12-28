# -*- coding: utf-8 -*-
"""atlas_build.py — 사건군 규칙 파일(atlas/rules_g*.json)을 한데 합쳐 Event Atlas 의 숫자를 만든다.

무엇: ① 전수 분류(몸통마다 한 사건군에 배정 — 분류 안 된 행 세기) ② 사건군·하위 종류별 표준 집계 ③ 같은 회사·같은 날 동시 발생 표
      ④ 운영 dart_events.py 분류(K41 의 8종이 나온 표)가 이미 잡는 제목 비율 ⑤ 같은 사건군 30일 안 재공시 비율.
지키는 것: DART 호출 0건 · 시세 DB 를 열지 않는다 · 수익률 계산 없음 · 색인 사본(atlas_cache.db)만 읽는다.
배정 순서(한 몸통을 여러 사건군이 집을 때): 열 사건군(g01~g10, 역할 core > related > noise · 같으면 번호 작은 쪽) > 이미 캔 축(g00) > 나머지(g99).
출력: out_atlas.json
사용: python -X utf8 atlas_build.py
"""
import glob, json, os, re, sys
from collections import Counter, defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import atlas_lib as A

OUT = os.path.join(HERE, "out_atlas.json")
ROLE_RANK = {"core": 0, "related": 1, "noise": 2}
# 운영 dart_events.py 의 EVENT_PATTERNS 를 글자 그대로 옮김(읽기만 — 운영 코드는 건드리지 않는다). pblntf_ty='B' · 원공시(제목이 '[' 로 시작하지 않음)에만 건다.
OPS_PATTERNS = [("유무상증자", "paid_bonus_mix"), ("유상증자", "paid_in"), ("무상증자", "bonus"), ("전환사채", "cb"), ("신주인수권부사채", "bw"),
                ("교환사채", "eb"), ("감자", "reduction"), ("주식소각", "retire"), (r"자기주식.{0,6}취득", "buyback"), (r"자기주식.{0,6}처분", "buyback_sell"),
                (r"주식\s*분할", "split"), (r"주식\s*병합", "merge")]
K41_WINDOW = ("20230626", "20261110")


def ops_type(nm):
    for pat, typ in OPS_PATTERNS:
        if re.search(pat, nm or ""):
            return typ
    return None


def k41_kind(r):
    """K41 의 8종 이름(EVENT_AFTER_20261110.md §0) — B 원공시만."""
    if r["ty"] != "B" or r["nm"].lstrip().startswith("["):
        return None
    t = ops_type(r["nm"])
    if t == "buyback":
        if "신탁계약체결" in A.squash(r["nm"]): return "bb_trust_new"
        if "신탁계약해지" in A.squash(r["nm"]): return "bb_trust_end"
        return "bb_direct"
    return {"buyback_sell": "bb_sell", "paid_in": "paid_in", "cb": "cb", "bonus": "bonus", "reduction": "reduction"}.get(t)


def ordn(dt):
    return date(int(dt[:4]), int(dt[4:6]), int(dt[6:8])).toordinal()


def group_rank(gid):
    if gid.startswith("g00"): return 100
    if gid.startswith("g99"): return 200
    return int(re.match(r"g(\d+)", gid).group(1))


def main():
    files = sorted(glob.glob(os.path.join(HERE, "atlas", "rules_g*.json")))
    groups = [A.load_rules(f) for f in files]
    groups.sort(key=lambda g: group_rank(g["group"]))
    role_of = {(g["group"], st["key"]): st["role"] for g in groups for st in g["subtypes"]}
    label_of = {(g["group"], st["key"]): st.get("label", "") for g in groups for st in g["subtypes"]}

    # ① 몸통마다 배정
    owner, claims = {}, defaultdict(list)
    for bid, ty, body, n, corps, y0, y1 in A.bodies():
        best = None
        for g in groups:
            k = A.match_body(g, ty, body)
            if not k:
                continue
            claims[bid].append((g["group"], k))
            focal = group_rank(g["group"]) < 100
            score = (0 if focal else 1, ROLE_RANK[role_of[(g["group"], k)]] if focal else 0, group_rank(g["group"]))
            if best is None or score < best[0]:
                best = (score, g["group"], k)
        if best:
            owner[bid] = (best[1], best[2])
    n_by_bid = {b[0]: b[3] for b in A.bodies()}
    total = sum(n_by_bid.values())
    assigned = Counter()
    for bid, (gid, k) in owner.items():
        assigned[gid] += n_by_bid[bid]
    un = [b for b in A.bodies() if b[0] not in owner]
    un_by_ty = Counter()
    for b in un:
        un_by_ty[b[1]] += b[3]
    # 열 사건군끼리 core 로 겹쳐 집은 몸통
    conflicts = []
    for bid, cl in claims.items():
        fc = [(g, k) for g, k in cl if group_rank(g) < 100 and role_of[(g, k)] == "core"]
        if len({g for g, _ in fc}) > 1:
            b = next(x for x in A.bodies() if x[0] == bid)
            conflicts.append({"ty": b[1], "body": b[2], "n": b[3], "claims": fc})
    conflicts.sort(key=lambda x: -x["n"])

    out = {"total_rows": total, "n_bodies": len(n_by_bid), "assigned_rows": dict(assigned),
           "unassigned": {"rows": sum(b[3] for b in un), "bodies": len(un), "by_ty": dict(un_by_ty),
                          "top": [{"ty": b[1], "body": b[2], "n": b[3]} for b in un[:60]]},
           "core_conflicts": conflicts[:40], "groups": {}}

    # ② 사건군별 집계(자기 규칙 그대로) + 단위(사건군 core · 이미 캔 축은 subtype 하나씩)
    units = {}   # 이름 → 깨끗한 원공시 행
    for g in groups:
        gid = g["group"]
        cl = A.classify(g)
        gout = {"label": g.get("label", ""), "subtypes": {}}
        core_rows = []
        for st in g["subtypes"]:
            rs = cl.get(st["key"], [])
            s = A.stats(rs)
            # 운영 분류가 이미 잡는 제목(K41 8종) — 깨끗한 원공시 기준
            cl_rows = A.clean_orig(rs)
            kk = Counter(k41_kind(r) or "-" for r in cl_rows)
            in_win = sum(1 for r in cl_rows if K41_WINDOW[0] <= r["dt"] <= K41_WINDOW[1])
            s["k41_kind_clean"] = dict(kk)
            s["in_k41_window_clean"] = in_win
            gout["subtypes"][st["key"]] = dict(label=st.get("label", ""), role=st["role"], include=st.get("include", []),
                                               exclude=st.get("exclude", []), ty=st["ty"], **s)
            if st["role"] == "core":
                core_rows += rs
                if gid.startswith("g00"):
                    units["known:" + st["key"]] = cl_rows
        if core_rows and not gid.startswith("g99"):
            s = A.stats(core_rows)
            cc = A.clean_orig(core_rows)
            s["k41_kind_clean"] = dict(Counter(k41_kind(r) or "-" for r in cc))
            s["in_k41_window_clean"] = sum(1 for r in cc if K41_WINDOW[0] <= r["dt"] <= K41_WINDOW[1])
            # ⑤ 같은 회사가 같은 사건군 원공시를 30일 안에 다시 낸 비율
            by_cc = defaultdict(list)
            for r in cc:
                by_cc[r["cc"]].append(ordn(r["dt"]))
            rep = 0
            for cc_, ds in by_cc.items():
                ds.sort()
                rep += sum(1 for i in range(1, len(ds)) if 0 < ds[i] - ds[i - 1] <= 30)
            s["repeat_within_30d"] = rep
            gout["core_total"] = s
            if not gid.startswith("g00"):
                units[gid] = cc
        out["groups"][gid] = gout

    # ③ 동시 발생 — 같은 회사·같은 날
    days = {u: {(r["cc"], r["dt"]) for r in rs} for u, rs in units.items()}
    names = list(units)
    co = {}
    for u in names:
        row = {"event_days": len(days[u])}
        anyo = set()
        for v in names:
            if v == u:
                continue
            inter = days[u] & days[v]
            if inter:
                row[v] = len(inter)
                anyo |= inter
        row["any_other_same_day"] = len(anyo)
        row["any_other_share"] = round(len(anyo) / len(days[u]), 3) if days[u] else None
        co[u] = row
    out["cooccur_same_day"] = co
    # ④ K41 8종(운영 분류)과 같은 날 — 운영 분류에 걸리는 B 원공시 전부를 단위로
    k41_days = defaultdict(set)
    for b in A.bodies():
        pass
    rows_b = A.con().execute("SELECT cc, dt, nm, ty FROM t WHERE ty='B' AND hk IN ('orig','attach_add')").fetchall()
    for cc_, dt, nm, ty in rows_b:
        k = k41_kind({"ty": ty, "nm": nm})
        if k:
            k41_days[k].add((cc_, dt))
    allk = set().union(*k41_days.values()) if k41_days else set()
    out["k41_units"] = {k: len(v) for k, v in k41_days.items()}
    out["cooccur_with_k41"] = {u: {"event_days": len(days[u]), "same_day_any_k41": len(days[u] & allk),
                                   "share": round(len(days[u] & allk) / len(days[u]), 3) if days[u] else None,
                                   **{k: len(days[u] & v) for k, v in k41_days.items() if days[u] & v}} for u in names}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print("전체 %d행 · 몸통 %d종 · 분류 안 된 행 %d(%.2f%% · 몸통 %d종)" % (total, len(n_by_bid), out["unassigned"]["rows"],
                                                                 100.0 * out["unassigned"]["rows"] / total, out["unassigned"]["bodies"]))
    print("사건군별 배정 행:", dict(sorted(assigned.items())))
    print("열 사건군끼리 core 로 겹친 몸통 %d종" % len(conflicts))
    for gid, g in out["groups"].items():
        ct = g.get("core_total")
        if ct:
            print("%-26s 깨끗한 원공시 %6d · 회사 %5d · (회사,날) %6d · 정정 비율 %s · 2026 %s · 30일 안 재공시 %s · K41창 안 %d" % (
                gid, ct["n_clean"], ct["corps_clean"], ct["event_days_clean"], ct["amend_ratio"], ct["share_2026"],
                ct.get("repeat_within_30d"), ct["in_k41_window_clean"]))
    print("동시 발생(같은 회사·같은 날 · 다른 단위와):")
    for u, row in co.items():
        tops = sorted(((v, n) for v, n in row.items() if v not in ("event_days", "any_other_same_day", "any_other_share")), key=lambda x: -x[1])[:5]
        print("  %-26s %6d일 · 다른 단위 동반 %5d(%s) · %s" % (u, row["event_days"], row["any_other_same_day"], row["any_other_share"], tops))
    return 0


if __name__ == "__main__":
    sys.exit(main())
