# -*- coding: utf-8 -*-
"""Windows 에서 실제 입력 확인 (직접 실행): python tests/win_typing.py [기다릴 초]

키보드와 마우스를 45초 넘게 쉬는 동안에만 작은 시험 창 두 개를 잠깐 띄워 적어 보고 닫는다. 사용자의 창에는 적지 않는다."""
import ctypes, os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.stdout.reconfigure(encoding="utf-8")
import holdkey, pcdo, writing
u = ctypes.WinDLL("user32")
class L(ctypes.Structure): _fields_ = [("c", ctypes.c_uint), ("t", ctypes.c_uint)]
def idle():
    l = L(8, 0); u.GetLastInputInfo(ctypes.byref(l)); return ((ctypes.windll.kernel32.GetTickCount() - l.t) & 0xFFFFFFFF) / 1000
end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 300)
while idle() < 45:
    if time.time() > end: print("BUSY"); sys.exit(3)
    time.sleep(1)
was = writing.front()
tmp = Path(tempfile.mkdtemp())
page = tmp / "t.html"
page.write_text("""<meta charset=utf-8><title>BENJ-TEST</title><body tabindex=0 style="font:16px sans-serif">
<input id=a><textarea></textarea><div contenteditable=true role=textbox style="border:1px solid">&nbsp;</div><div contenteditable=true style="border:1px solid">x</div><input type=password><input readonly value=ro><button>btn</button><a href=#>link</a>""", encoding="utf-8")
ps = r'''Add-Type -AssemblyName System.Windows.Forms;$f=New-Object Windows.Forms.Form;$f.Text='BENJ-FORM';$y=5
foreach($k in 'TextBox','RichTextBox','Secret','ReadOnly','Button'){$t=switch($k){'RichTextBox'{'RichTextBox'}'Button'{'Button'}default{'TextBox'}};$c=New-Object "Windows.Forms.$t";$c.Top=$y;$c.Height=25;$c.Width=200;if($k -eq 'Secret'){$c.UseSystemPasswordChar=$true};if($k -eq 'ReadOnly'){$c.ReadOnly=$true};$f.Controls.Add($c);$y+=32};[void]$f.ShowDialog()'''
edge = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
def find(title, sec=12):
    e = time.time() + sec
    while time.time() < e:
        for r in pcdo.windows():
            if r[2].startswith(title): return r[0]
        time.sleep(.2)
def value():
    try:
        U, e = writing._uia.U, writing._uia.it.GetFocusedElement(); p = e.GetCurrentPattern(U.UIA_ValuePatternId)
        return p.QueryInterface(U.IUIAutomationValuePattern).CurrentValue if p else None
    except Exception as x: return repr(x)[:60]
SAY = "한글과 English 123, 됐어요?"
def patterns():
    """글 칸인지 가리는 데 쓸 수 있는 다른 단서"""
    try:
        e = writing._uia.it.GetFocusedElement()
        return [n for n, i in (("text", 10014), ("text2", 10024), ("edit", 10032)) if e.GetCurrentPattern(i)], hex(e.GetCurrentPropertyValue(30096)), e.CurrentAriaProperties[:80]
    except Exception as x: return repr(x)[:80]
def bring(h):
    """뒤에서 켠 프로그램은 창을 앞으로 못 가져온다. 아무 일도 하지 않는 키를 한 번 보내 그 제한을 푼다"""
    for _ in range(4):
        u.keybd_event(0xE8, 0, 0, 0); u.keybd_event(0xE8, 0, 2, 0); time.sleep(.1)
        if pcdo.front(h): return True
        u.ShowWindow(ctypes.c_void_p(h), 6); u.ShowWindow(ctypes.c_void_p(h), 9); time.sleep(.3)
        if writing.front() == h: return True
    return False
def walk(title, names, first_tab):
    h = find(title)
    if not h or not bring(h):
        name = ctypes.create_unicode_buffer(100)
        u.GetClassNameW(ctypes.c_void_p(writing.front()), name, 100)
        print(title, "앞으로 못 가져옴", h, "지금 앞:", name.value); return
    time.sleep(1)
    for i, n in enumerate(names):
        if i or first_tab: pcdo.press((9,)); time.sleep(.35)
        try: about = writing.box()
        except Exception as x: about = repr(x)[:80]
        more = patterns()
        t = time.time(); why = writing.put(SAY, h); took = time.time() - t; time.sleep(.3)
        print(f"{title} {n}: box={about} why={why!r} {took:.2f}s value={value()!r} {more}")
    return h
procs = []
try:
    procs.append(subprocess.Popen(["powershell", "-NoProfile", "-STA", "-Command", ps], creationflags=0x08000000))
    h = walk("BENJ-FORM", ["TextBox", "RichTextBox", "Secret", "ReadOnly", "Button"], False)
    if h:
        got = []; k = holdkey.HoldKey(got.append, "alt+win"); k.start(); bring(h)
        for vk in (0x5B, 0x12): u.keybd_event(vk, 0, 0, 0)
        time.sleep(.7)
        for vk in (0x12, 0x5B): u.keybd_event(vk, 0, 2, 0)
        time.sleep(.8); k.running = False
        print("hold", got, "창 그대로", writing.front() == h)
    if edge:
        procs.append(subprocess.Popen([edge, f"--app={page.as_uri()}", f"--user-data-dir={tmp/'p'}", "--no-first-run", "--inprivate", "--disable-sync", "--no-default-browser-check", "--window-size=500,400"]))
        walk("BENJ-TEST", ["body", "input", "textarea", "editable-role", "editable", "password", "readonly", "button", "link"], True)
        print("desktop", end=" ")
finally:
    for x in procs: subprocess.run(["taskkill", "/T", "/F", "/PID", str(x.pid)], capture_output=True)
    if was: pcdo.front(was)
print("\nEND")
