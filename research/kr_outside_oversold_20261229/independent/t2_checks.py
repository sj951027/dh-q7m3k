# -*- coding: utf-8 -*-
"""t2_overlap.py 를 그대로 돌린 뒤(같은 이름공간) 고른 정의의 민감도와 과매도 불일치 원인을 본다."""
import os
exec(compile(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "t2_overlap.py"), encoding="utf-8").read(), "t2", "exec"))
print("=" * 30, "checks")
q = q.assign(mine=mine); q = q[q.mine.notna() & q.os.notna()]
b = q.assign(bad=(q.mine - q.os).abs() > 0.1001, flip=(q.mine >= 40) != (q.os >= 40)).groupby("run_id")[["bad", "flip"]].mean()
print("worst runs by share of |diff|>0.1\n", b.sort_values("bad", ascending=False).head(10).round(4).to_string())
print("runs with bad<1%:", (b.bad < .01).sum(), "of", len(b), "· median run bad", round(b.bad.median(), 5), "· min run door agree", round(1 - b.flip.max(), 4))
nn = np.array([t not in name for t in tick]); print("U2g no-name share at anchors", np.mean([nn[U2g[i]].mean() for i in anch]).round(5),
      "· in lists", {p: round(np.mean([np.mean([nn[x] for x in l]) for l in lists[p].values()]), 5) for p in PLAN})
os_nan = np.mean([np.isnan(OS[i][U2g[i]]).mean() for i in anch]); print("U2g with no oversold score", round(os_nan, 6))
print("sector share with missing as own group:", {p: round(np.mean([pd.Series(sec[list(l)]).value_counts().iloc[0] / len(l) for l in lists[p].values()]), 4) for p in PLAN})

def rerun(tag, plan, mod_sec=False, clip=False):
    global sec
    keep, kd = sec, F["d20"]
    if mod_sec: sec = np.where(sec == "", "미분류", sec)
    if clip: F["d20"] = np.maximum(kd, 0)
    ls, res = {}, {o: [] for o in OLD}
    for i in anch:
        R = ranges(i)[plan]
        s = score(PLAN[plan], i, R, rel_strength(i, R) if plan == "B" else None); ls[i] = top(s)
        for o in OLD:
            a = np.where(R, score(OLD[o], i, U2g[i]), np.nan); res[o].append((spear(s, a, R), len(ls[i] & top(a)) / 20))
    sec, F["d20"] = keep, kd
    print(tag, {o: (round(np.median([x[0] for x in z]), 4), round(np.mean([x[1] for x in z]), 4)) for o, z in res.items()},
          "retain5", round(np.mean([len(ls[i] & ls[i + 5]) / 20 for i in anch if i + 5 in ls]), 4), "retain40", round(np.mean([len(ls[i] & ls[i + 40]) / 20 for i in anch if i + 40 in ls]), 4))
rerun("B missing-sector as own group", "B", mod_sec=True)
rerun("C distance above SMA20 clipped at 0", "C", clip=True)
