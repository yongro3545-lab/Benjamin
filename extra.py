# -*- coding: utf-8 -*-
r"""할 일, 문서 읽기, 폴더 정리, 주간 정리, 계산. AI 없이 이 PC 안에서만 한다.

python extra.py todo_add 글 | todo | todo_done 번호나 글 | doc 말 | tidy | tidy_undo | week | newmail
\f 앞은 읽어 줄 말, 뒤는 대시보드에 보여 줄 제목과 내용이다."""
import datetime as dt
import json
import os
import re
import shutil
import sys
import time
import zipfile
from html import escape, unescape
from pathlib import Path

import agenda

BASE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("JARVIS_OUTPUT") or BASE / "output")
TODO, UNDO, SEEN = OUT / "todo.json", OUT / "tidy_undo.json", OUT / "mail_seen.json"
KINDS = {"문서": "doc docx hwp hwpx txt md rtf pdf", "엑셀": "xls xlsx xlsm csv", "발표자료": "ppt pptx", "그림": "png jpg jpeg gif bmp webp svg heic", "영상·소리": "mp4 mov avi mkv mp3 wav m4a",
         "압축파일": "zip 7z rar tar gz", "설치파일": "exe msi"}


def read_json(path, empty):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ── 할 일 ──
def todo_add(text):
    when, timed, title = agenda.read(text)
    title = " ".join(title.split()).strip(" .,까지") or text
    rows = read_json(TODO, [])
    rows.append({"id": max([r["id"] for r in rows], default=0) + 1, "title": title[:200], "due": when.isoformat(timespec="minutes") if when else "", "timed": timed,
                 "made": dt.datetime.now().isoformat(timespec="minutes"), "done": ""})
    write_json(TODO, rows)
    return f"할 일에 넣었습니다. {title}" + (f", {agenda.say_time(when, timed)}까지입니다." if when else ".")


def todo_open():
    rows = [r for r in read_json(TODO, []) if not r["done"]]
    return sorted(rows, key=lambda r: (not r["due"], r["due"], r["id"]))


def todo_line(i, r):
    due = dt.datetime.fromisoformat(r["due"]) if r["due"] else None
    late = due and due.date() < dt.date.today()
    return f"{i}번, {r['title']}" + (f", {agenda.say_time(due, r['timed'])}까지{' (지남)' if late else ''}" if due else "")


def todo():
    rows = todo_open()
    if not rows:
        return "남은 할 일이 없습니다."
    today = f"{dt.date.today()}"
    late = sum(1 for r in rows if r["due"] and r["due"][:10] <= today)
    return f"할 일은 {len(rows)}건입니다." + (f" 오늘까지이거나 지난 것이 {late}건입니다." if late else "") + "\n" + "\n".join(todo_line(i, r) for i, r in enumerate(rows[:7], 1)) + \
        "\f할 일\n" + "\n".join(todo_line(i, r) for i, r in enumerate(rows, 1))


def todo_done(text):
    rows, m = todo_open(), re.search(r"(\d+)\s*번", text)
    words = {"첫": 1, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "두": 2, "세": 3, "네": 4, "다섯": 5}
    n = int(m[1]) if m else next((v for k, v in words.items() if re.search(k + r"\s*번", text)), 0)
    hit = rows[n - 1:n] if n else []
    if not hit:
        word = re.sub(r"할\s*일|끝났어|끝냈어|완료|했어|처리|체크|지워|줘|해|번", " ", text).split()
        hit = [r for r in rows if word and all(w in r["title"] for w in word)][:1]
    if not hit:
        return "어느 할 일인지 찾지 못했습니다. '할 일 알려 줘'로 번호를 확인해 주세요."
    all_rows = read_json(TODO, [])
    for r in all_rows:
        if r["id"] == hit[0]["id"]:
            r["done"] = dt.datetime.now().isoformat(timespec="minutes")
    write_json(TODO, all_rows)
    return f"{hit[0]['title']}, 끝낸 것으로 표시했습니다. 남은 일은 {len(rows) - 1}건입니다."


# ── 문서 읽기 ──
def text_of(path, limit=60000):
    """워드, 엑셀, 파워포인트, 글 파일의 내용. 고치지 않는다"""
    path, kind = Path(path), Path(path).suffix.lower()
    if path.stat().st_size > 60_000_000:
        raise ValueError("파일이 너무 큽니다.")
    if kind in (".txt", ".md", ".csv", ".log", ".json", ".py"):
        data = path.read_bytes()[:limit * 3]
        for enc in ("utf-8-sig", "cp949"):
            try:
                return data.decode(enc)[:limit]
            except UnicodeDecodeError:
                pass
        return data.decode("utf-8", "replace")[:limit]
    strip = lambda x: unescape(re.sub(r"<[^>]+>", "", x))
    if kind == ".docx":
        with zipfile.ZipFile(path) as z:
            x = z.read("word/document.xml").decode("utf-8")
        x = re.sub(r"</w:tc>", "\t", re.sub(r"</w:p>(?=\s*</w:tc>)", "", x))
        return re.sub(r"\n{3,}", "\n\n", strip(re.sub(r"</w:p>|</w:tr>|<w:br/>", "\n", re.sub(r"<w:tab/>", "\t", x))))[:limit]
    if kind == ".pptx":
        with zipfile.ZipFile(path) as z:
            names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
            return "\n\n".join(f"[{i}쪽]\n" + "\n".join(s for s in (strip(p).strip() for p in re.findall(r"<a:p>.*?</a:p>|<a:p [^>]*>.*?</a:p>", z.read(n).decode("utf-8"), re.S)) if s)
                               for i, n in enumerate(names, 1))[:limit]
    if kind in (".xlsx", ".xlsm"):
        return sheet_text(path)[:limit]
    if kind == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("PDF 는 화면에 띄운 뒤 '화면 정리해 줘'라고 말씀해 주세요.") from None
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages[:80])[:limit]
    raise ValueError(f"{kind or '이 형식'}은 읽지 못합니다. 화면에 띄운 뒤 '화면 정리해 줘'라고 말씀해 주세요.")


def sheet_text(path, rows=60):
    out, strip = [], lambda x: unescape(re.sub(r"<[^>]+>", "", x))
    with zipfile.ZipFile(path) as z:
        shared = [strip(re.sub(r"<rPh.*?</rPh>", "", x, flags=re.S)) for x in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S)] if "xl/sharedStrings.xml" in z.namelist() else []
        names = re.findall(r'<sheet [^>]*?name="([^"]*)"', z.read("xl/workbook.xml").decode("utf-8"))
        files = sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
        for i, f in enumerate(files[:8]):
            x = z.read(f).decode("utf-8")
            every = re.findall(r"<row [^>]*?>(.*?)</row>", x, re.S)
            out.append(f"[{unescape(names[i]) if i < len(names) else f'시트 {i + 1}'}] {len(every)}줄")
            for r in every[:rows]:
                cells = []
                for attr, body in re.findall(r"<c ([^>]*?)(?:/>|>(.*?)</c>)", r, re.S):
                    v = re.search(r"<v>(.*?)</v>", body or "", re.S)
                    if v:
                        cells.append(shared[int(v[1])] if 't="s"' in attr else unescape(v[1]))
                    elif "<is>" in (body or ""):
                        cells.append(strip(body))
                if cells:
                    out.append(" | ".join(cells))
            if len(every) > rows:
                out.append(f"… 나머지 {len(every) - rows}줄은 줄였습니다")
    return "\n".join(out)


def folders():
    """바탕화면, 문서, 다운로드의 실제 위치"""
    home = Path.home()
    out = {"바탕화면": home / "Desktop", "문서": home / "Documents", "다운로드": home / "Downloads"}
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for name, key in (("바탕화면", "Desktop"), ("문서", "Personal"), ("다운로드", "{374DE290-123F-4565-9164-39C4925E467B}")):
                try:
                    out[name] = Path(os.path.expandvars(winreg.QueryValueEx(k, key)[0]))
                except OSError:
                    pass
    return out


READS = {".docx", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".csv", ".pdf"}


def find_doc(text):
    """말한 이름의 문서, 없으면 가장 최근 다운로드"""
    m = re.search(r"(.+?)\s*(?:파일|문서|엑셀|보고서\s*파일|피피티)(?:을|를)?\s*(?:읽|정리|요약|열어서)", text)
    word = re.sub(r"(방금|최근|받은|다운로드한?|새|그|이|내|벤자민)(?=\s|$)", " ", m[1]).strip().replace(" ", "").lower() if m else ""
    places, best, end = folders(), [], time.monotonic() + 3
    for base in ([places["다운로드"]] if not word else places.values()):
        for root, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d not in ("node_modules", "__pycache__")]
            if time.monotonic() > end:
                break
            best += [Path(root) / n for n in names if Path(n).suffix.lower() in READS and not n.startswith("~$") and word in n.replace(" ", "").lower()]
            if not word:
                break
    best = [p for p in best if p.exists()]
    return max(best, key=lambda p: p.stat().st_mtime) if best else None


def doc(text):
    import digest
    p = find_doc(text)
    if not p:
        return "그런 문서를 찾지 못했습니다. 바탕화면, 문서, 다운로드 폴더에서 찾습니다."
    try:
        body = text_of(p).strip()
    except (ValueError, KeyError, zipfile.BadZipFile, OSError) as e:
        return f"{p.name}을 찾았지만 읽지 못했습니다. {e}"
    got = digest.pick(body, 10)
    n = {k: len(v) for k, v in got.items()}
    found = digest.lines(got, "") if any(n[k] for k in ("기한", "요청", "회의")) else []
    return (f"{p.stem} 파일을 읽었습니다. 글자는 {len(body):,}자이고, 기한 {n['기한']}건, 요청 {n['요청']}건을 찾았습니다."
            f"\f{p.name}\n" + ("\n".join(["찾은 것"] + found + ["", ""]) if found else "") + "읽은 글\n" + body[:30000])


# ── 다운로드 폴더 정리 ──
def tidy():
    """다운로드 폴더 바로 아래의 파일을 종류별 폴더로 옮긴다. 지우지 않고, 오늘 받은 것과 열려 있는 것은 둔다"""
    base, moved = folders()["다운로드"], []
    kind = {"." + e: k for k, v in KINDS.items() for e in v.split()}
    today = time.mktime(dt.date.today().timetuple())
    for p in list(base.iterdir()):
        k = kind.get(p.suffix.lower())
        try:
            if not p.is_file() or not k or p.stat().st_mtime > today or p.name.startswith("~$"):
                continue
            to = base / k / p.name
            to.parent.mkdir(exist_ok=True)
            i = 1
            while to.exists():
                to, i = to.with_name(f"{p.stem} ({i}){p.suffix}"), i + 1
            p.rename(to)
            moved.append([str(p), str(to)])
        except OSError:
            continue
    if not moved:
        return "정리할 파일이 없습니다. 오늘 받은 파일은 그대로 둡니다."
    write_json(UNDO, moved)
    n = {}
    for _, t in moved:
        n[Path(t).parent.name] = n.get(Path(t).parent.name, 0) + 1
    return f"파일 {len(moved)}개를 종류별 폴더로 옮겼습니다. " + ", ".join(f"{k} {v}개" for k, v in n.items()) + ". 되돌리려면 '정리 되돌려 줘'라고 말씀해 주세요."


def tidy_undo():
    rows, n = read_json(UNDO, []), 0
    for a, b in rows:
        try:
            if Path(b).exists() and not Path(a).exists():
                shutil.move(b, a)
                n += 1
        except OSError:
            pass
    UNDO.unlink(missing_ok=True)
    return f"파일 {n}개를 원래 자리로 돌려놓았습니다." if n else "되돌릴 것이 없습니다."


# ── 한 주 ──
def week():
    import pcinfo
    start = dt.date.today() - dt.timedelta(days=dt.date.today().weekday())
    since, out = f"{start}", [f"{start:%m월 %d일}부터 이번 주 업무 정리 (초안)"]
    part = lambda name, rows: out.extend(["", f"■ {name}"] + [f"- {r}" for r in rows]) if rows else None
    part("끝낸 일", [r["title"] for r in read_json(TODO, []) if r["done"] >= since])
    part("일정", [f"{agenda.say_time(dt.datetime.fromisoformat(r['when']), r['timed'])} {r['title']}" for r in agenda.load() if since <= r["when"][:10] <= f"{dt.date.today()}"])
    app, _ = pcinfo.outlook()
    if app:
        try:
            a = dt.datetime.combine(start, dt.time(0))
            part("회의", [f"{t:%m-%d %H:%M} {s}" for t, _, s, _ in pcinfo.outlook_events(app, a, a + dt.timedelta(days=7)) if t.date() <= dt.date.today()])
        except Exception:
            pass
    part("작업한 파일", pcinfo.recent_files(start)[:30])
    part("메모", [r[:10] + " " + r[18:] for r in pcinfo.memos(raw=True) if r[:10] >= since])
    part("남은 할 일", [r["title"] for r in todo_open()])
    n = sum(x.startswith("- ") for x in out)
    return f"이번 주 기록 {n}건을 모아 초안을 만들었습니다.\f" + "\n".join(out) if n else "이번 주 기록에서 모을 것이 없습니다."


# ── 계산 ──
def calc(text):
    """'1250 곱하기 37은' 같은 사칙연산과 퍼센트. 못 읽으면 None"""
    t = text.replace(",", "")
    if m := re.search(r"(\d+(?:\.\d+)?)\s*의\s*(\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로)", t):
        return say_number(float(m[1]) * float(m[2]) / 100)
    for a, b in (("곱하기", "*"), ("나누기", "/"), ("더하기", "+"), ("빼기", "-"), ("×", "*"), ("÷", "/")):
        t = t.replace(a, b)
    m = re.search(r"\d+(?:\.\d+)?(?:\s*[-+*/]\s*\d+(?:\.\d+)?)+", t)
    if not m or not re.search(r"(은|는|이|얼마|계산|=|\?|곱하기|나누기|더하기|빼기)", text):
        return None
    parts = re.findall(r"\d+(?:\.\d+)?|[-+*/]", m[0])
    nums, ops = [float(parts[0])], []
    try:
        for op, n in zip(parts[1::2], parts[2::2]):
            if op == "*":
                nums[-1] *= float(n)
            elif op == "/":
                nums[-1] /= float(n)
            else:
                ops.append(op)
                nums.append(float(n))
    except ZeroDivisionError:
        return "0으로는 나눌 수 없습니다."
    total = nums[0]
    for op, n in zip(ops, nums[1:]):
        total += n if op == "+" else -n
    return say_number(total)


def say_number(x):
    return f"{x:,.0f}입니다." if abs(x - round(x)) < 1e-9 else f"{x:,.4f}".rstrip("0") + "입니다."


# ── 정리 결과를 워드 파일로 ──
def save_docx(title, text, folder=None):
    folder = Path(folder or folders()["문서"] / "자비스")
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r'[\\/:*?"<>|]', " ", title).strip()[:60] or "정리"
    path = folder / f"{name} {dt.datetime.now():%m-%d %H%M}.docx"
    para = lambda s, big=False: f'<w:p><w:r><w:rPr>{"<w:b/>" if big else ""}<w:rFonts w:ascii="맑은 고딕" w:eastAsia="맑은 고딕" w:hAnsi="맑은 고딕"/><w:sz w:val="{32 if big else 22}"/></w:rPr><w:t xml:space="preserve">{escape(s, False)}</w:t></w:r></w:p>'
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    body = para(title, True) + "".join(para(line) for line in clean.split("\n"))
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1200" w:bottom="1440" w:left="1200"/></w:sectPr></w:body></w:document>')
    return path


def to_plan(text, now=None):
    """정리한 글에서 기한과 회의를 뽑아 일정 후보로: [(시각, 시각을 말했는지, 제목)]"""
    import digest
    now, out, subject = now or dt.datetime.now(), [], ""
    for line in text.split("\n"):
        if line.startswith("■"):
            subject = re.sub(r"^■\s*(\[중요\]\s*)?", "", line).strip()
            continue
        m = re.match(r"\s*(기한|회의):\s*(.+)", line)
        if not m:
            continue
        when, timed, _ = agenda.read(re.sub(r"(\d{4})[.\-/]\s?(\d{1,2})[.\-/]\s?(\d{1,2})", r"\2월 \3일", re.sub(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", r"\1월 \2일", m[2])), now)
        if when and when >= now - dt.timedelta(days=1):
            title = (subject + ": " if subject else "") + m[2]
            row = (when, timed, ("[기한] " if m[1] == "기한" else "") + title[:90])
            if row not in out:
                out.append(row)
    return out


# ── 새 메일 알림 ──
def newmail():
    """지난번 이후 온 메일 중 찾는 사람이나 낱말이 있는 것. 없으면 빈 글"""
    import pcinfo
    words = [w.strip() for w in re.split(r"[,\n]", pcinfo.settings().get("watch_mail") or "") if w.strip()]
    app, _ = pcinfo.outlook()
    if not words or not app:
        return ""
    last, now = read_json(SEEN, {}).get("at", ""), dt.datetime.now().isoformat(timespec="seconds")
    write_json(SEEN, {"at": now})
    if not last:
        return ""
    rows = [r for r in pcinfo.inbox(app, True, "", 0, 20) if r["time"].isoformat() >= last[:16] and any(w.lower() in (r["from"] + r["subject"]).lower() for w in words)]
    return "\n".join(f"{r['from']}에게서 메일이 왔습니다. {r['subject'][:60]}" for r in rows[:3])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    what, rest = sys.argv[1], " ".join(sys.argv[2:])
    print({"todo_add": lambda: todo_add(rest), "todo": todo, "todo_done": lambda: todo_done(rest), "doc": lambda: doc(rest), "tidy": tidy, "tidy_undo": tidy_undo,
           "week": week, "newmail": newmail}[what]())
