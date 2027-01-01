# -*- coding: utf-8 -*-
"""공시 원문(document.xml) 읽기 — DART 편집기 XML 과 거래소(KRX) HTML 을 같은 표 구조로.

* DART 편집기 문서: 값 칸이 <TE ACODE="…"> · <TU AUNIT="…" AUNITVALUE="…"> 로 이름표를 달고 있다.
* 거래소 문서: 이름표가 없고, 사람이 적은 칸에만 class="xforms_input" 이 붙는다.
* 정정공시의 <CORRECTION> 안에는 정정 '전' 표가 통째로 들어 있다 → 칸마다 in_corr 로 표시해 본문과 섞지 않는다.
XML 파서를 쓰지 않는 까닭: 실제 문서에 'B&M' 처럼 이스케이프 안 된 글자가 있어 엄격한 XML 로는 깨진다.
"""
import datetime as dt
import io
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser

from . import ParseError

MAX_UNZIPPED = 50 * 1024 * 1024
_CELL = {"td", "th", "te", "tu"}


class DocumentUnavailable(ParseError):
    """DART 가 zip 대신 상태 코드를 돌려줌(013·014·020 …)."""

    def __init__(self, status, message=""):
        super().__init__(f"DART status {status}: {message}")
        self.status = status


@dataclass
class Cell:
    code: str = None        # ACODE / AUNIT
    value: str = None       # AUNITVALUE (기계용 값)
    text: str = ""
    is_input: bool = False  # 사람이 적은 칸(거래소 HTML)
    rowspan: int = 1
    colspan: int = 1


@dataclass
class Table:
    group: str              # TABLE-GROUP ACLASS (없으면 None)
    in_corr: bool
    rows: list = field(default_factory=list)

    def codes(self):
        """이름표 → 첫 칸."""
        out = {}
        for r in self.rows:
            for c in r:
                if c.code:
                    out.setdefault(c.code, c)
        return out

    def grid(self):
        """rowspan·colspan 을 편 격자. 같은 Cell 이 여러 자리에 놓인다."""
        g = []
        for i, row in enumerate(self.rows):
            while len(g) <= i:
                g.append([])
            j = 0
            for c in row:
                while j < len(g[i]) and g[i][j] is not None:
                    j += 1
                for di in range(c.rowspan):
                    while len(g) <= i + di:
                        g.append([])
                    line = g[i + di]
                    while len(line) < j + c.colspan:
                        line.append(None)
                    for dj in range(c.colspan):
                        if line[j + dj] is None:
                            line[j + dj] = c
                j += c.colspan
        return g


@dataclass
class Document:
    kind: str                       # 'dart' | 'krx'
    form_code: str = None           # DOCUMENT-NAME ACODE (00634 임원소유 · 00636/00637 대량보유 · 11306 유상증자 · 11324 CB …)
    form_name: str = ""
    corp_code: str = None
    corp_name: str = ""
    tables: list = field(default_factory=list)
    text: str = ""                  # 정정 부분을 뺀 글
    corr_text: str = ""
    has_correction: bool = False

    def body_tables(self, group=None):
        return [t for t in self.tables if not t.in_corr and (group is None or t.group == group)]

    def body_codes(self, group=None):
        out = {}
        for t in self.body_tables(group):
            for k, c in t.codes().items():
                out.setdefault(k, c)
        return out


def _span(v):
    try:
        return max(1, min(200, int(v)))
    except (TypeError, ValueError):
        return 1


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.doc = Document(kind="krx")
        self._groups, self._tables, self._cells = [], [], []
        self._corr = 0
        self._skip = 0
        self._name = None
        self._buf, self._cbuf = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("style", "script"):
            self._skip += 1
        elif tag == "document":
            self.doc.kind = "dart"
        elif tag == "document-name":
            self.doc.form_code, self._name = a.get("acode"), "form_name"
        elif tag == "company-name":
            self.doc.corp_code, self._name = a.get("aregcik"), "corp_name"
        elif tag == "correction":
            self._corr += 1
            self.doc.has_correction = True
        elif tag == "table-group":
            self._groups.append((a.get("aclass") or "").strip() or None)
        elif tag == "table":
            t = Table(group=self._groups[-1] if self._groups else None, in_corr=self._corr > 0)
            self._tables.append(t)
            self.doc.tables.append(t)
        elif tag == "tr" and self._tables:
            self._tables[-1].rows.append([])
        elif tag in _CELL and self._tables:
            t = self._tables[-1]
            if not t.rows:
                t.rows.append([])
            c = Cell(code=a.get("acode") or a.get("aunit"), value=a.get("aunitvalue"),
                     rowspan=_span(a.get("rowspan")), colspan=_span(a.get("colspan")))
            t.rows[-1].append(c)
            self._cells.append(c)
        if self._cells and "xforms_input" in (a.get("class") or ""):
            self._cells[-1].is_input = True
        if tag in ("br", "p", "tr", "td", "div", "table"):
            self._emit(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("document-name", "company-name"):
            self._name = None
        elif tag == "correction":
            self._corr = max(0, self._corr - 1)
        elif tag == "table-group" and self._groups:
            self._groups.pop()
        elif tag == "table" and self._tables:
            self._tables.pop()
        elif tag in _CELL and self._cells:
            self._cells.pop()

    def _emit(self, s):
        if self._cells:
            self._cells[-1].text += s
        (self._cbuf if self._corr else self._buf).append(s)

    def handle_data(self, data):
        if self._skip:
            return
        if self._name:
            setattr(self.doc, self._name, getattr(self.doc, self._name) + data)
            return
        self._emit(data)


def squash(s):
    return re.sub(r"\s+", " ", s or "").strip()


def decode(raw):
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("글자 인코딩을 알 수 없음(utf-8·cp949 아님)")


def read_text(text):
    r = _Reader()
    r.feed(text)
    r.close()
    d = r.doc
    for t in d.tables:
        for row in t.rows:
            for c in row:
                c.text = squash(c.text)
                c.value = (c.value or "").strip() or None
    d.form_name, d.corp_name = squash(d.form_name), squash(d.corp_name)
    d.text, d.corr_text = squash("".join(r._buf)), squash("".join(r._cbuf))
    if not d.tables:
        raise ParseError("표가 하나도 없음 — 공시 원문이 아닌 응답으로 봄")
    return d


def read_zip(blob, rcept_no=None):
    """document.xml 응답(zip) → Document. 첨부가 여럿이면 접수번호와 이름이 같은 본문만 읽는다."""
    if blob[:2] != b"PK":
        head = blob[:2000].decode("utf-8", "replace")
        m = re.search(r"<status>\s*(\d+)\s*</status>", head) or re.search(r'"status"\s*:\s*"(\d+)"', head)
        if m:
            msg = re.search(r"<message>([^<]*)", head)
            raise DocumentUnavailable(m.group(1), msg.group(1) if msg else "")
        raise ParseError("zip 이 아님")
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
        infos = [i for i in z.infolist() if not i.is_dir()]
        pick = [i for i in infos if rcept_no and i.filename.rsplit("/", 1)[-1] == f"{rcept_no}.xml"]
        if not pick and len(infos) == 1:
            pick = infos
        if len(pick) != 1:
            raise ParseError(f"본문 파일을 하나로 고를 수 없음({len(infos)}개)")
        if pick[0].file_size > MAX_UNZIPPED:
            raise ParseError("본문이 비정상적으로 큼")
        return read_text(decode(z.read(pick[0])))
    except zipfile.BadZipFile as e:
        raise ParseError(f"zip 이 깨짐: {e}") from None


# ------------------------------------------------------------------ 값 해석
_NUM = re.compile(r"^([-−–△+]?)\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(?:주|원|%)?$")
_BLANK = re.compile(r"^[-−–\s]*$")


def num(s):
    """수량·금액 칸 하나 → 숫자. 빈칸·'-' 는 None(0 이 아니다). 읽을 수 없으면 ValueError."""
    s = squash(s)
    if _BLANK.match(s):
        return None
    m = _NUM.match(s)
    if not m:
        raise ValueError(f"숫자가 아님: {s[:40]!r}")
    v = float(m.group(2).replace(",", "") + (m.group(3) or ""))
    v = int(v) if v == int(v) else v
    return -v if m.group(1) and m.group(1) != "+" else v


_DATE = re.compile(r"(\d{4})\s*(?:[.\-/년])\s*(\d{1,2})\s*(?:[.\-/월])\s*(\d{1,2})")


def ymd(s):
    """'2026년 12월 30일' · '2026.12.30' · '2026-12-30' · '20261230' → 'YYYYMMDD'. 없는 날짜면 None."""
    s = squash(s)
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s) or _DATE.search(s)
    if not m:
        return None
    try:
        return dt.date(*map(int, m.groups())).strftime("%Y%m%d")
    except ValueError:
        return None


def cell_date(c):
    """기계용 값(AUNITVALUE)과 글자가 둘 다 있으면 서로 맞는지 본다. (날짜, 어긋남?)"""
    if c is None:
        return None, False
    a, b = ymd(c.value or ""), ymd(c.text)
    return a or b, bool(a and b and a != b)
