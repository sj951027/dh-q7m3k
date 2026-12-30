# -*- coding: utf-8 -*-
"""q1_check.py — collect_main_check.py 를 그대로 돌리되 결과만 이 폴더에 쓴다(기존 main_parsed.db · out_collect_main.json 을 덮지 않음)."""
import qc_lib as L
import collect_main_check as cc
if __name__ == "__main__":
    cc.ro = L.ro
    cc.OUT = L.QC / "out_q1_check.json"; cc.PARSED = L.QC / "qc_parsed.db"
    cc.main()
