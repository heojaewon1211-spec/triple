"""Does an import in a thread stand still on Windows while the main thread waits for a line on a piped stdin?"""
import subprocess, sys, threading, time
CHILD = r'''
import sys, threading, time, os
mode, name = sys.argv[1:3]
if mode == "own":
    import ctypes, io
    mine = os.dup(0)
    nul = os.open(os.devnull, os.O_RDONLY); os.dup2(nul, 0); os.close(nul)
    import msvcrt
    k = ctypes.WinDLL("kernel32"); k.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    k.SetStdHandle(0xFFFFFFF6, msvcrt.get_osfhandle(0))
    sys.stdin = open(mine, encoding="utf-8")
def load():
    time.sleep(0.3)
    a = time.perf_counter()
    try: __import__(name); said = "ok"
    except Exception as e: said = repr(e)
    print(f"{said} {time.perf_counter()-a:.2f}", flush=True)
threading.Thread(target=load, daemon=True).start()
for line in sys.stdin:
    if line.strip() == "quit": break
'''
def one(mode, name):
    p = subprocess.Popen([sys.executable, "-c", CHILD, mode, name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    got = []
    t = threading.Thread(target=lambda: got.append(p.stdout.readline().strip()), daemon=True); t.start()
    t.join(12); alone = got[0] if got else "STANDS STILL for 12 s"
    p.stdin.write("anything\n"); p.stdin.flush(); t.join(12)
    after = "" if alone[0] != "S" else f" -> after a line: {got[0] if got else 'still nothing'}"
    p.kill(); print(f"{name:16} {mode:6} {alone}{after}", flush=True)
names = ["numpy", "ctranslate2", "onnxruntime", "av", "faster_whisper", "sherpa_onnx", "sounddevice", "PIL.Image", "mss", "lxml.etree", "openpyxl", "pypdf", "winrt.windows.media.ocr", "comtypes", "pynput"]
ts = [threading.Thread(target=one, args=(m, n)) for n in names for m in ("plain", "own")]
for i in range(0, len(ts), 4):
    for t in ts[i:i+4]: t.start()
    for t in ts[i:i+4]: t.join()
