# -*- coding: utf-8 -*-
"""준비: 시세판 → 칸 · 대리 목록(시장별 상위 20)을 저장소 밖 캐시에. 쓰는 법: s0_prep.py KOSPI|KOSDAQ (두 시장을 나란히 돌려도 된다). 수익 요약은 찍지 않는다."""
import json
import sys
import time

import lib_bull as B
import numpy as np

sys.path.insert(0, str(B.REPO / "research" / "rebalance_buffer_20261231"))


def main(mk):
    import lib_rb as RB                                                  # 대리 점수 식은 K63 연구의 것을 그대로 부른다
    t0 = time.time(); B.CACHE.mkdir(parents=True, exist_ok=True); f, info, ix = B.load(); j = np.flatnonzero(info["market"] == mk)
    f = {k: v.iloc[:, j] for k, v in f.items()}; info = {k: (v[j] if isinstance(v, np.ndarray) else v) for k, v in info.items()}; tick = np.array(f["close"].columns)
    F = B.features(f, info); C = f["close"].values; n = len(C); nxt = np.zeros(C.shape, bool); nxt[:-1] = F["trade"][1:]
    u = F["trade"] & nxt & (C >= B.PEN) & np.isfinite(F["vol"]) & np.isfinite(F["amt"])
    sec = json.loads((B.DATA / "sector_snapshots" / "sector_cache_20261106.json").read_text(encoding="utf-8")); sh = B.shares(tick)
    c = np.flatnonzero(info["clean"]); T, X = RB.scores_L({k: v.iloc[:, c] for k, v in f.items()}, np.array([mk] * len(c)))
    top = {}
    for k, nm in (("v30 대리", "v30"), ("lv_e 대리", "lve")):
        t = np.full((n, 20), -1, np.int32); a = T[k][:, :20]; t[a >= 0] = c[a[a >= 0]]; top["T_" + nm] = t
        g = np.zeros(C.shape, bool); g[:, c] = X["a30" if nm == "v30" else "low"]; top["P_" + nm] = g
    amtb = B.qbin(F["amt"], u); cap = B.clean_cap(C * sh, u, amtb); corr = B.cap_ok_years(C, cap, ix[mk], list(f["close"].index))
    out = dict(u=u, size=B.size_bin(cap, u, mk), volb=B.qbin(F["vol"], u), amtb=amtb, cap=cap, adj=F["adj"], amt=F["amt"], corr_y=np.array(list(corr)), corr_v=np.array(list(corr.values())))
    out["secb"], names = B.sector_bin(np.array([sec.get(t) for t in tick], object), info["clean"], u)
    for h in (B.H, 20):
        g, hit = B.forward(f, info, h); out[f"g{h}"] = np.where(hit, np.nan, g); out[f"hit{h}"] = hit & u
    np.savez(B.CACHE / f"{mk}.npz", dates=np.array(f["close"].index), tick=tick, name=info["name"], clean=info["clean"], dl=info["dl"], index=ix[mk], secnames=np.array(names, object), **out, **top)
    print(mk, "종목", len(tick), "폐지", int(info["dl"].sum()), "금융", int((~info["clean"]).sum()), "날", n, "뺀 종목", info["bad"], "비운 시총 칸", int((u & np.isfinite(C * sh) & ~np.isfinite(cap)).sum()), "해마다 시총가중·지수 상관", {k: round(v, 3) for k, v in corr.items()}, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1])
