# -*- coding: utf-8 -*-
"""산출 CSV → TABLES.md(전체 분해표). 라벨은 DESIGN §7 의 '실제 목록과 대조'까지 적용한다."""
import lib_bull as B
import numpy as np
import pandas as pd

C = pd.concat([pd.read_csv(B.HERE / f"out_{m}_cells.csv") for m in B.MK]); R = pd.read_csv(B.HERE / "out_real_vs_proxy.csv"); S = pd.concat([pd.read_csv(B.HERE / f"out_{m}_sens.csv") for m in B.MK]); HOT = "확인 뒤 전체(중기+과열)"
MAIN = {"시가총액": "지수", "변동성": "동일가중", "거래대금": "지수", "업종": "동일가중"}
f = lambda x, d=1: "–" if not np.isfinite(x) else f"{x:+.{d}f}".replace("-", "−")
g = lambda x: "–" if not np.isfinite(x) else f"{x:.2f}"


def real(m, ax, c, fr):
    r = R[(R.시장 == m) & (R.축 == ax) & (R.칸 == c)]; return float(r["실제배율_지수" if fr == "지수" else "실제배율"].iloc[0]) if len(r) else np.nan


def final(r):
    """실제 목록 배율이 0.5 를 넘으면 낮춘다."""
    if not isinstance(r.라벨, str):
        return ""
    x = real(r.시장, r.축, r.칸, r.자); return "대리에서만 빈칸" if r.라벨.startswith("빈틈") and x > .5 else r.라벨


def main():
    C["끝라벨"] = C.apply(final, axis=1); o = ["# 전체 분해표 (스크립트 `make_tables.py` 가 만든다 · 고치지 말 것)", "", "배율 = 목록 비중 ÷ 시장 비중 · 초과 = 칸 평균 40일 수익 − 시장 평균(%p · 비용 전) · 목록 = v30 대리와 lv_e 대리 상위 10 의 반반. 초기 = 아직 +20% 확인 전. '그때' = 그때 알 수 있는 상태. 실제 = 2026-06-05~09-10 실제 목록의 배율.", ""]
    for m in B.MK:
        for fr in ("지수", "동일가중"):
            for ax in B.AXES:
                x = C[(C.시장 == m) & (C.자 == fr) & (C.축 == ax)]; o += [f"## {'코스피' if m == 'KOSPI' else '코스닥'} · {ax} · {fr} 자{' (주로 읽는 표)' if MAIN[ax] == fr else ''}", "", "| 칸 | 종목 | 초기 배율·초과 | 중기 배율·초과 [95%] | 과열 배율·초과 [95%] | 그때 초과 | 그 밖 초과 | 꺾임 초과 | 실제 배율 | 라벨(중기 / 과열) |", "|---|---:|---|---|---|---:|---:|---:|---:|---|"]
                for c in x.칸.drop_duplicates():
                    y = x[x.칸 == c].set_index("국면"); a, b, h = y.loc["초기"], y.loc["중기"], y.loc["과열"]; z = lambda r: f"{g(r.배율)} · {f(r.칸초과)} [{f(r.하단)}, {f(r.상단)}]"
                    o.append(f"| {c} | {b.종목수:.0f} | {g(a.배율)} · {f(a.칸초과)} | {z(b)} | {z(h)} | {f(y.loc['그때 알 수 있는 상태'].칸초과)} | {f(y.loc['그 밖'].칸초과)} | {f(y.loc['꺾임(고점 뒤~−20% 전)'].칸초과)} | {g(real(m, ax, c, fr))} | {b.끝라벨 or '–'} / {h.끝라벨 or '–'} |")
                o.append("")
    (B.HERE / "TABLES.md").write_text("\n".join(o), encoding="utf-8", newline="\n"); L = C[C.끝라벨.ne("") & C.끝라벨.ne("비었지만 손해 아님")]
    L = L.assign(실제=[real(r.시장, r.축, r.칸, r.자) for r in L.itertuples()]); s = S.set_index(["시장", "자", "축", "칸", "감도"]).칸초과; k = lambda r, n: next(float(v) for i, v in s.loc[(r.시장, r.자, r.축, r.칸)].items() if i.startswith(n))
    L = L.assign(주=[k(r, "주") for r in L.itertuples()], S1=[k(r, "S1") for r in L.itertuples()], S3=[k(r, "S3") for r in L.itertuples()]); L["절반이상"] = L.S1 >= L.주 / 2
    print(L[["시장", "자", "국면", "축", "칸", "배율", "실제", "칸초과", "하단", "상단", "날짜밀기p", "배분몫", "주", "S1", "S3", "절반이상", "라벨", "끝라벨"]].round(3).to_string(index=False)); print(C[C.국면.isin(B.LABELED)].groupby(["시장", "국면", "끝라벨"]).size().to_string())


if __name__ == "__main__":
    main()
