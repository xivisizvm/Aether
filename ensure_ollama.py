import os, shutil, subprocess, time, urllib.request

def ollama_running():
    try:
        urllib.request.urlopen("http://127.0.0.1:11434", timeout=1)
        return True
    except Exception:
        return False

def find_ollama():
    exe = shutil.which("ollama")
    if exe:
        return exe
    for p in (r"D:\ollama\app\ollama.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")):
        if os.path.exists(p):
            return p
    return None

def ensure_ollama(wait=20):
    if ollama_running():
        return True
    exe = find_ollama()
    if not exe:
        print("Ollama not found. Install it from ollama.com")
        return False
    env = os.environ.copy()
    env.setdefault("OLLAMA_MODELS", r"D:\ollama\models")  # keeps models on D
    subprocess.Popen([exe, "serve"], env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(wait):
        if ollama_running():
            return True
        time.sleep(1)
    print("Ollama did not start in time")
    return False
