# -*- coding: utf-8 -*-
"""이슈 #9 적용 뒤 확인(읽기 전용): 운영 kis_flows.py 가 ① 문법이 맞고 ② upsert_short 만 바뀌었고
③ 그 함수가 대조에 쓴 고친 안(patched_upsert_short.py)과 같은지. kis_flows 를 import 하지 않는다."""
import ast, os, subprocess, sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def funcs(src):
    tree = ast.parse(src)
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[n.name] = ast.dump(n)
    rest = [ast.dump(n) for n in tree.body if not isinstance(n, ast.FunctionDef)]
    return out, rest


new_src = open(os.path.join(REPO, "kis_flows.py"), encoding="utf-8").read()
old_src = subprocess.run(["git", "show", "HEAD:kis_flows.py"], cwd=REPO, capture_output=True).stdout.decode("utf-8")
compile(new_src, "kis_flows.py", "exec")
print("[1] 문법: 통과")
fo, ro = funcs(old_src); fn, rn = funcs(new_src)
changed = sorted(k for k in set(fo) | set(fn) if fo.get(k) != fn.get(k))
print(f"[2] 바뀐 함수: {changed} · 함수 밖 코드 같음: {ro == rn} · 함수 수 {len(fo)} → {len(fn)}")
p_src = open(os.path.join(os.path.dirname(__file__), "patched_upsert_short.py"), encoding="utf-8").read()
fp, _ = funcs(p_src)
print(f"[3] 운영 upsert_short == 대조에 쓴 고친 안: {fp['upsert_short'] == fn['upsert_short']}")
ok = changed == ["upsert_short"] and ro == rn and fp["upsert_short"] == fn["upsert_short"]
print("통과" if ok else "실패")
sys.exit(0 if ok else 1)
