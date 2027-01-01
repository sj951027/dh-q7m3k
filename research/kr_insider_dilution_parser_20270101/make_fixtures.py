# -*- coding: utf-8 -*-
"""raw/ 의 실물 원문 → 저장소에 올릴 수 있는 작은 표본(fixtures/). 공개 저장소라 개인정보를 가린다.
* 이름·생년월일·사업자번호·주소·전화·메일: 칸 이름표(ACODE)로 찾아 가명으로 바꾸고, 같은 글자가 다른 곳(정정 전 표·비고)에
  있으면 거기도 바꾼다. 같은 사람은 표본 안에서 같은 가명 → 정정 연결·중복 표시 시험이 그대로 된다.
* 파서가 읽지 않는 표(표지·대표자·자금 내역·재무 등)와 모양 속성(WIDTH·style …)은 지운다. 숫자·날짜·사유는 실물 그대로.
* 끝에 남은 것이 없는지 검사하고, 있으면 저장하지 않는다. 사용: python make_fixtures.py"""
import html
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = {"IFR_NM", "SPC_NM", "RSP_MAN", "THS_IFR", "BFR_IFR", "PART", "ISSU_NM", "BAS_NAME", "BAS_NAM1", "BAS_NAM2", "BAS_NAM3"}
IDNO = {"IFR_ID", "IFR_ID2", "SPC_ID2"}
DROP = {"IFR_NM_HJ", "IFR_ADR2", "RSP_MAN_ADR2", "RSP_MAN_DPT", "RSP_MAN_DPT2", "RSP_MAN_PST", "RSP_MAN_PHN2", "RSP_MAN_FAX",
        "RSP_MAN_EML", "IFR_JOB", "IFR_BASE", "RMK", "SUM_RMK", "RLT", "SLT_JDG", "MNTH", "ETC", "ISSU_SLT", "ISSU_HST", "ISSU_ETC",
        "INT_GV_MTH", "RTN_MTH", "EXE_FUNC", "EXE_REG", "OPT_FCT", "DC_RATE_RS", "NOTE_CONT", "ISSU_NOTE", "ART_BAS", "RPT_SBM"}   # 뒤 줄은 긴 약관 글
KEEP_GROUPS = {"CRP_NM", "IFR_NM", "BFR_PS_CNT", "RPT_RSN", "SUM_INF", "RPT_DST1", "BFR_IFR", "HLD_MTH",
               "CST_CNT", "STO_ETC", "THD_ASN_INC", "CB_PUB", "BW_PUB", "EB_PUB", "THD_ASN_LST", "CRP_ISSU", "TBL_NSB"}
KEEP_CODES = {"CI_MTH", "CST_ISS_VAL", "PYM_DT", "EXE_PRC", "STK_CNT", "DNM_SUM"}
CELL = re.compile(r"<(TE|TU)\b([^>]*)>(.*?)</\1>", re.S)


def _code(attrs):
    m = re.search(r'(?:ACODE|AUNIT)="([^"]*)"', attrs)
    return m.group(1) if m else None


def _plain(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def _slim(x):
    x = re.sub(r'\s(?:WIDTH|HEIGHT|ALIGN|VALIGN|ACOPY|ADELETE|ACOPYCOL|ADELETECOL|AMOVECOL|AUPDATECONT|ENG|AFIXTABLE|BORDER|ADELETETABLE)="[^"]*"', "", x)
    x = re.sub(r"<COLGROUP.*?</COLGROUP>|<P></P>|<PGBRK></PGBRK>", "", x, flags=re.S)
    return re.sub(r"\n\s*\n+", "\n", x)


def dart(t):
    people, ids = {}, {}
    for _, a, x in CELL.findall(t):
        k, v = _code(a), _plain(x)
        if re.fullmatch(r"[-−–\s]*", v):
            continue
        if k in NAME:
            people.setdefault(v, f"가명{len(people) + 1:02d}")
        elif k in IDNO:
            ids.setdefault(v, f"{900000 + len(ids) + 1}")
    for v in re.findall(r"(?:수증자|증여자|양수자|양도자|상대방)\s*:\s*([^<\s][^<]*)", t):
        people.setdefault(_plain(v), f"가명{len(people) + 1:02d}")

    def cell(m):
        tag, a, x = m.groups()
        k = _code(a)
        v = _plain(x)
        if k in NAME | IDNO and v in (people | ids):        # 칸 안에 줄바꿈·태그가 낀 이름도 통째로
            x = (people | ids)[v]
        elif k in DROP and not re.fullmatch(r"퇴사|주\)\d|-|대여주식상환|ETF설정", _plain(x)):
            x = "-"
        return f"<{tag}{a}>{x}</{tag}>"
    t = CELL.sub(cell, t)
    head = re.search(r"<DOCUMENT\b.*?</COMPANY-NAME>", t, re.S).group(0)
    parts = [head, "<BODY>"]
    c = re.search(r"<CORRECTION>.*?</CORRECTION>", t, re.S)
    body = t
    if c:
        body = t.replace(c.group(0), "")
        tabs = re.findall(r"<TABLE\b.*?</TABLE>", c.group(0), re.S)
        keep = [x for i, x in enumerate(tabs) if i < 4 or "변동일" in x or "정정사유" in x]      # 머리(대상 서류·최초제출일·정정표)와 정정 전후 세부변동
        keep = re.findall(r"<P\b[^>]*>[^<]*최초\s*제출일[^<]*</P>", c.group(0)) + keep        # 표가 아니라 문단에 적는 회사도 있다
        parts.append("<LIBRARY><CORRECTION>" + "\n".join(keep) + "</CORRECTION></LIBRARY>")
    done = []
    for m in re.finditer(r'<TABLE-GROUP ACLASS="([^"]*)".*?</TABLE-GROUP>', body, re.S):
        done.append(m.span())
        if m.group(1).strip() in KEEP_GROUPS:
            parts.append(m.group(0))
    rest = "".join(body[a:b] for a, b in zip([0] + [e for _, e in done], [s for s, _ in done] + [len(body)]))
    for x in re.findall(r"<TABLE\b.*?</TABLE>", rest, re.S):
        if KEEP_CODES & {_code(a) for _, a, _ in CELL.findall(x)}:
            parts.append(x)
    out = _slim("\n".join(parts + ["</BODY></DOCUMENT>"]))
    for v in sorted(people, key=len, reverse=True):
        out = out.replace(v, people[v]).replace(html.escape(v), people[v])
    for v in sorted(ids, key=len, reverse=True):
        out = out.replace(v, ids[v])
    return out, [v for v in list(people) + list(ids) if len(v) > 1]


def krx(t):
    t = re.sub(r"<(style|STYLE).*?</\1>|<!--.*?-->|<meta[^>]*>", "", t, flags=re.S)
    t = re.sub(r'\s(?:style|width|border\w*|cellpadding|cellspacing|xmlns:java)="[^"]*"', "", t)
    # 철회 공시 글 속의 배정 대상자: '배정대상자 : ○○○' · '- ○○○ : 4,229,198주'
    who = set(re.findall(r"배정\s*대상자\s*:\s*([^<\n]+?)\s*(?:<|\n)", t)) | set(re.findall(r"-\s*([^<:\n-]{2,25}?)\s*:\s*[\d,]+\s*주", t))
    for i, v in enumerate(sorted(who, key=len, reverse=True), 1):
        t = t.replace(v, f"가명{i:02d}")
    return re.sub(r"\s*\n\s*", "\n", t), sorted(who)


def main():
    out = HERE / "fixtures"
    out.mkdir(exist_ok=True)
    for f in sorted((HERE / "raw").glob("doc_*.zip")):
        z = zipfile.ZipFile(f)
        t = z.read(z.infolist()[0]).decode("utf-8")
        s, secrets = (dart if "<DOCUMENT-NAME" in t else krx)(t)
        left = [v for v in secrets if v in s]
        pii = re.findall(r"\b0\d{1,2}[-)\s.]\s?\d{3,4}[-\s.]\d{3,4}\b|[\w.*-]+@[\w-]+\.\w+|\b\d{6}-\d{7}\b|\b\d{3}-\d{2}-\d{5}\b", s)
        if left or pii:
            sys.exit(f"{f.name}: 개인정보가 남음 {len(left)}·{len(pii)}건 — 저장하지 않음")
        (out / f"{f.stem[4:]}.xml").write_text(s, encoding="utf-8", newline="\n")
        print(f.stem[4:], f"{len(t):,} → {len(s):,}")


if __name__ == "__main__":
    main()
