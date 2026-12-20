"""Aether orb server: serves the orb UI and runs a small whitelist of PC actions.

Standard library only, so it works on any Python version (including 3.14).
Put this file in E:\\Aether and the page in E:\\Aether\\ui\\aether_orb.html
"""
import http.server
import json
import os, time
import subprocess
import sys
import threading
import urllib.parse
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "ui")
PORT = 8765
URL = f"http://127.0.0.1:{PORT}/aether_orb.html"
ORIGIN = f"http://127.0.0.1:{PORT}"

sys.path.insert(0, HERE)
try:
    from ensure_ollama import ensure_ollama
except Exception:  # helper missing: carry on, Ollama may already be running
    def ensure_ollama():
        return False

# Spoken name -> what Windows `start` should launch. Only apps listed here can be opened.
APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "paint": "mspaint",
    "task manager": "taskmgr",
    "file explorer": "explorer",
    "explorer": "explorer",
    "files": "explorer",
    "command prompt": "cmd",
    "cmd": "cmd",
    "terminal": "powershell",
    "powershell": "powershell",
    "settings": "ms-settings:",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "snipping tool": "ms-screenclip:",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpoint",
}

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

import difflib
import re

# App target -> process names to close. explorer/cmd/powershell are deliberately missing:
# closing them would break Windows or Aether itself. Chrome is handled specially.
PROCS = {
    "notepad": ["notepad.exe"],
    "calc": ["CalculatorApp.exe", "calc.exe", "Calculator.exe"],
    "mspaint": ["mspaint.exe"],
    "taskmgr": ["Taskmgr.exe"],
    "msedge": ["msedge.exe"],
    "code": ["Code.exe"],
    "winword": ["WINWORD.EXE"],
    "excel": ["EXCEL.EXE"],
    "powerpoint": ["POWERPNT.EXE"],
    "ms-settings:": ["SystemSettings.exe"],
    "ms-screenclip:": ["SnippingTool.exe", "ScreenClippingHost.exe"],
}
NOT_CLOSABLE = {"explorer", "cmd", "powershell"}

# More apps. Purely additive: the open/close logic below is unchanged and simply sees these too.
APPS.update({
    "whatsapp": "whatsapp:",
    "spotify": "spotify:",
    "discord": "discord:",
    "telegram": "tg:",
    "teams": "msteams:",
    "microsoft teams": "msteams:",
    "outlook": "outlook",
    "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:",
    "photos": "ms-photos:",
    "calendar": "outlookcal:",
    "store": "ms-windows-store:",
})
PROCS.update({
    "whatsapp:": ["WhatsApp.exe", "WhatsApp.Root.exe"],
    "spotify:": ["Spotify.exe"],
    "discord:": ["Discord.exe"],
    "tg:": ["Telegram.exe"],
    "msteams:": ["ms-teams.exe", "Teams.exe"],
    "outlook": ["OUTLOOK.EXE", "olk.exe"],
    "microsoft.windows.camera:": ["WindowsCamera.exe"],
    "ms-clock:": ["Time.exe"],
    "ms-photos:": ["Microsoft.Photos.exe"],
    "outlookcal:": ["olk.exe", "OUTLOOK.EXE"],
    "ms-windows-store:": ["WinStore.App.exe"],
})


def resolve_app(spoken):
    """Match what the mic heard ('note pad', 'calculater') to a known app name."""
    s = re.sub(r"\b(the|app|application|program|please)\b", " ", str(spoken).lower())
    s = " ".join(s.split())
    if s in APPS:
        return s
    squashed = {k.replace(" ", ""): k for k in APPS}
    flat = s.replace(" ", "")
    if flat in squashed:
        return squashed[flat]
    close = difflib.get_close_matches(flat, list(squashed), n=1, cutoff=0.75)
    return squashed[close[0]] if close else None


CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
def chrome_open(url="about:blank"):
    if not os.path.isfile(CHROME_EXE):
        return False, "Chrome not found at configured path"
    try:
        subprocess.Popen([CHROME_EXE, "--profile-directory=Default", "--new-window", url])
        return True, "Chrome launch requested"
    except OSError as e:
        return False, f"Chrome launch failed: {e}"

# ---------- contacts and messaging (WhatsApp desktop) ----------
import base64

CONTACTS_FILE = os.path.join(HERE, "contacts.json")   # {"mom": {"whatsapp": "+91..."}}


def load_contacts():
    try:
        with open(CONTACTS_FILE, "r", encoding="utf-8-sig") as f:   # utf-8-sig: Notepad/PowerShell may add a BOM
            data = json.load(f)
        return {str(k).lower().strip(): v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def match_contact(spoken, contacts):
    s = " ".join(re.sub(r"\b(my|the)\b", " ", str(spoken).lower()).split())
    if not s:
        return None
    if s in contacts:
        return s
    partial = [k for k in contacts if s in k.split()]       # "rahul" -> "rahul sharma"
    if len(partial) == 1:
        return partial[0]
    close = difflib.get_close_matches(s, list(contacts), n=1, cutoff=0.7)
    return close[0] if close else None


# Finds the WhatsApp window and presses Enter ONLY if that window was found and focused.
SEND_PS = r"""
Add-Type -AssemblyName Microsoft.VisualBasic
Add-Type -AssemblyName System.Windows.Forms
$p = $null
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Milliseconds 500
  $p = Get-Process | Where-Object { $_.MainWindowTitle -eq 'WhatsApp' } | Select-Object -First 1
  if ($p) { break }
}
if (-not $p) { Write-Output 'NOT_FOUND'; exit 2 }
Start-Sleep -Milliseconds 1800
try { [Microsoft.VisualBasic.Interaction]::AppActivate($p.Id) } catch { Write-Output 'NO_FOCUS'; exit 3 }
Start-Sleep -Milliseconds 700
[System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
Write-Output 'SENT'
"""


def send_whatsapp(name, text):
    contacts = load_contacts()
    key = match_contact(name, contacts)
    if not key:
        return False, f"I don't have {name} in your contacts"
    phone = re.sub(r"\D", "", str(contacts[key].get("whatsapp", "")))
    if not 7 <= len(phone) <= 15:
        return False, f"{key} has no valid WhatsApp number in the contacts file"
    url = "whatsapp://send?phone=" + phone + "&text=" + urllib.parse.quote(text, safe="")
    try:
        os.startfile(url)          # Windows only; avoids cmd mangling the & in the link
    except (AttributeError, OSError) as e:
        return False, f"I couldn't open WhatsApp: {e}"
    encoded = base64.b64encode(SEND_PS.encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded],
                           capture_output=True, text=True, timeout=45, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, "WhatsApp took too long, so I did not press send"
    if r.returncode == 0 and "SENT" in r.stdout:
        return True, f"Sent your message to {key}"
    if "NOT_FOUND" in r.stdout:
        return False, "I couldn't find the WhatsApp window, so nothing was sent"
    return False, f"I typed the message to {key} but couldn't press send, it's waiting in WhatsApp"


CLOSE_TAB_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class W {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint a, uint b, bool f);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
}
'@
$chosen = $null
foreach ($p in @(Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })) {
  try {
    $w = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $p.Id) -ErrorAction Stop
    if ($w.CommandLine -notmatch 'AetherChrome') { $chosen = $p; break }
  } catch {}
}
if ($null -eq $chosen) { Write-Output 'NOT_FOUND'; exit 2 }
$h = $chosen.MainWindowHandle
[W]::ShowWindow($h, 9) | Out-Null

$ok = $false
for ($i = 0; $i -lt 4 -and -not $ok; $i++) {
  $d = [uint32]0
  $ft = [W]::GetWindowThreadProcessId([W]::GetForegroundWindow(), [ref]$d)
  $me = [W]::GetCurrentThreadId()
  [W]::AttachThreadInput($me, $ft, $true) | Out-Null
  [W]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero); [W]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
  [W]::SetForegroundWindow($h) | Out-Null
  [W]::AttachThreadInput($me, $ft, $false) | Out-Null
  Start-Sleep -Milliseconds 250
  if ([W]::GetForegroundWindow() -eq $h) { $ok = $true }
}
if ($ok) {
  [System.Windows.Forms.SendKeys]::SendWait('^w')
  Write-Output 'SENT'
  exit 0
}

# Windows refused to give Chrome focus: click the selected tab's own close button instead
$AE = [System.Windows.Automation.AutomationElement]
$root = $AE::FromHandle($h)
for ($try = 0; $try -lt 3; $try++) {
  $tc = New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::TabItem)
  foreach ($t in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $tc)) {
    $sp = $null
    if ($t.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$sp) -and $sp.Current.IsSelected) {
      $bc = New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
      $btn = $t.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $bc)
      if ($btn) {
        $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        Write-Output 'SENT'
        exit 0
      }
    }
  }
  Start-Sleep -Milliseconds 600
}
Write-Output 'NO_FOCUS'
exit 3
"""


def close_chrome_tab():
    """Close the active tab of the regular Chrome (never the Aether window)."""
    enc = base64.b64encode(CLOSE_TAB_PS.encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", enc],
                           capture_output=True, text=True, timeout=40, creationflags=NO_WINDOW)
    except Exception as e:
        return False, f"Close tab failed: {e}"
    out = (r.stdout or "").strip()
    if "SENT" in out:
        return True, "Closed the tab"
    if "NOT_FOUND" in out:
        return False, "I couldn't find a regular Chrome window with a tab to close"
    detail = (r.stderr or out or "no details").strip().splitlines()[-1][:160]
    return False, "I couldn't close the tab: " + detail



PROFILE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profile.json")
PROFILE_KEYS = {"name", "city", "work", "birthday"}


def load_profile():
    """{"current": "Name", "people": {"Name": {details}}, "aether": {"notes": []}}  (older flat files are upgraded)"""
    try:
        with open(PROFILE_FILE, "r", encoding="utf-8-sig") as f:
            d = json.load(f)
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    if "people" not in d:                       # old format: one flat profile
        old = {k: v for k, v in d.items() if k in ("city", "work", "birthday", "favourites", "notes")}
        who = str(d.get("name") or ("Unnamed" if old else "")).strip()
        d = {"current": who if d.get("name") else "", "people": ({who: old} if who else {}), "aether": {"notes": []}}
    d.setdefault("current", "")
    d.setdefault("aether", {"notes": []})
    if not isinstance(d["people"], dict):
        d["people"] = {}
    return d


def save_profile(d):
    with open(PROFILE_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def _person_key(d, name):
    name = " ".join(str(name).split())[:40].strip()
    for k in d["people"]:
        if k.lower() == name.lower():
            return k
    return name.title()


def profile_action(name, args):
    """Everything Aether knows, grouped per person, in E:\\Aether\\profile.json (only what they say out loud)."""
    d = load_profile()
    if name == "profile_get":
        return True, json.dumps(d, ensure_ascii=False)
    if name == "profile_clear":
        who = str(args.get("person", "")).strip()
        if who:
            k = _person_key(d, who)
            d["people"].pop(k, None)
            if d["current"] == k:
                d["current"] = ""
        else:
            d = {"current": "", "people": {}, "aether": {"notes": []}}
        save_profile(d)
        return True, "Forgotten"
    if name == "profile_switch":                # someone introduces themselves: open (or reopen) their list
        who = str(args.get("person", "")).strip()
        if not who:
            return False, "No name"
        k = _person_key(d, who)
        existed = k in d["people"]
        d["people"].setdefault(k, {})
        if "Unnamed" in d["people"] and k != "Unnamed":   # facts told before the name belong to them
            for kk, vv in d["people"].pop("Unnamed").items():
                d["people"][k].setdefault(kk, vv)
        d["current"] = k
        save_profile(d)
        return True, ("known:" if existed else "new:") + k
    # profile_set
    key = str(args.get("key", "")).strip().lower()
    val = str(args.get("value", "")).strip()[:200]
    if not val:
        return False, "Nothing to remember"
    who = str(args.get("person", "")).strip()
    if who.lower() == "aether":
        box = d["aether"]
    else:
        k = _person_key(d, who) if who else (d["current"] or "Unnamed")
        box = d["people"].setdefault(k, {})
    if key in PROFILE_KEYS:
        box[key] = val
    elif key == "notes":
        notes = box.get("notes") if isinstance(box.get("notes"), list) else []
        if val not in notes:
            notes.append(val)
        box["notes"] = notes[-30:]
    elif key.startswith("favourite "):
        fav = box.get("favourites") if isinstance(box.get("favourites"), dict) else {}
        fav[key[10:40]] = val
        box["favourites"] = fav
    else:
        return False, "I can't store that kind of detail"
    save_profile(d)
    return True, "Remembered"


def run_action(name, args):
    if name == "open_app":
        key = resolve_app(args.get("name", ""))
        if not key:
            return False, f"I can't open {args.get('name') or 'that'} yet"
        if APPS[key] == "chrome":
            return chrome_open()
        subprocess.Popen(["cmd", "/c", "start", "", APPS[key]], creationflags=NO_WINDOW)
        return True, f"Opening {key}"

    if name == "close_app":
        key = resolve_app(args.get("name", ""))
        if not key:
            return False, f"I don't know an app called {args.get('name') or 'that'}"
        target = APPS[key]
        if target in NOT_CLOSABLE:
            return False, f"I won't close {key}, it would take Aether or Windows down with it"
        if target == "chrome":
            # Close visible non-Aether Chrome windows gracefully.
            ps = (
                "$windows = @(Get-Process chrome -ErrorAction SilentlyContinue | "
                "Where-Object { $_.MainWindowHandle -ne 0 }); "
                "$closed = 0; foreach ($p in $windows) { "
                "try { $w = Get-CimInstance Win32_Process -Filter "
                "('ProcessId=' + $p.Id) -ErrorAction Stop; "
                "if ($w.CommandLine -match 'AetherChrome') { continue }; "
                "if ($p.CloseMainWindow()) { $closed++ } } catch {} }; "
                "if ($closed -gt 0) { exit 0 } else { exit 2 }"
            )
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            return (True, "Asked Chrome to close") if r.returncode == 0 else (False, "No regular Chrome window closed")
        closed = False
        for exe in PROCS.get(target, []):
            r = subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True, creationflags=NO_WINDOW)
            closed = closed or r.returncode == 0
        if closed:
            return True, f"Closing {key}"
        return False, f"{key} doesn't seem to be open"

    if name == "close_tab":
        return close_chrome_tab()

    if name == "open_website":
        url = str(args.get("url", "")).strip()
        if not url:
            return False, "I didn't catch the website"
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        host = urllib.parse.urlparse(url).netloc
        if not host or " " in host:
            return False, "That doesn't look like a website"
        webbrowser.open(url)
        return True, f"Opening {host}"

    if name in ("web_search", "image_search"):
        query = str(args.get("query", "")).strip()[:300]
        if not query:
            return False, "I didn't catch what to search for"
        url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        if name == "image_search":
            url += "&tbm=isch"
        ok, message = chrome_open(url)
        return (True, f"Opening results for {query}") if ok else (False, message)

    if name in ("profile_get", "profile_set", "profile_clear", "profile_switch"):
        return profile_action(name, args)

    if name == "find_contact":
        key = match_contact(args.get("contact", ""), load_contacts())
        if key:
            return True, key
        return False, f"I don't have {args.get('contact') or 'that person'} in your contacts"

    if name == "send_message":
        # The page sets confirmed=True only after you said yes out loud; nothing sends without it.
        if args.get("confirmed") is not True:
            return False, "I need your spoken yes before I send anything"
        if str(args.get("app", "whatsapp")).lower() != "whatsapp":
            return False, "I can only send WhatsApp messages for now"
        contact = str(args.get("contact", "")).strip()
        text = str(args.get("message", "")).strip()[:1000]
        if not contact or not text:
            return False, "I need a contact and a message"
        return send_whatsapp(contact, text)

    return False, "I can't do that yet"


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=UI, **k)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # always load the newest page
        super().end_headers()

    def log_message(self, fmt, *args):
        if self.command == "POST":
            print("action:", self.requestline)

    def do_POST(self):
        # Only our own page may trigger actions (blocks other websites from poking this server)
        origin = self.headers.get("Origin")
        if (self.path != "/action"
                or self.headers.get("Host") != f"127.0.0.1:{PORT}"
                or (origin and origin != ORIGIN)):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            data = json.loads(self.rfile.read(length) or b"{}")
            ok, message = run_action(str(data.get("name", "")), data.get("args") or {})
        except Exception as e:
            ok, message = False, f"Something went wrong: {e}"
        body = json.dumps({"ok": ok, "message": message}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def stop_aether_window():
    """Close only Aether's own Chrome (the D:\\AetherChrome profile) so the launch flags apply fresh."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
          "Where-Object { $_.CommandLine -like '*AetherChrome*' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(0.8)
    except Exception:
        pass


def open_ui():
    stop_aether_window()
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in candidates:
        if os.path.exists(exe):
            # borderless app-style window; its profile and cache live on D:, not C:
            subprocess.Popen([exe, "--app=" + URL,
                              r"--user-data-dir=D:\AetherChrome",
                              r"--disk-cache-dir=D:\AetherChrome\cache",
                              "--no-first-run",
                              # lets Aether speak and listen from the first second, no click needed
                              "--autoplay-policy=no-user-gesture-required"])
            return
    webbrowser.open(URL)


if __name__ == "__main__":
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print("Aether is already running. Opening it.")
        open_ui()
        sys.exit(0)
    print("Starting Ollama if needed...")
    ensure_ollama()
    threading.Timer(1.0, open_ui).start()
    print(f"Aether orb is live at {URL}")
    print("Leave this window open. Close it to stop Aether.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
