"""Which of Triple's code runs in any check at all.   python eval_cover.py tests|windows|apps|more   (each under coverage, its child processes as well); then: report"""
import glob, os, subprocess, sys
from pathlib import Path
RC = Path("cover.rc").resolve()
if sys.argv[1] != "report":
    RC.write_text("[run]\nsource = triple\nparallel = True\nrelative_files = True\npatch = subprocess, _exit, execv\n" + f"data_file = {Path('covdata/.coverage').resolve()}\n", encoding="ascii"); Path("covdata").mkdir(exist_ok=True)
    env = {**os.environ, "COVERAGE_PROCESS_START": str(RC)}
    parts = {"tests": [["-m", "pytest", "-q", "-x", "--maxfail=50"]], "windows": [["scripts/windows_check.py", "--shots", "shots"]],
             "apps": [["scripts/chrome_check.py", "--test-machine", "--browser", "chrome", "--web"], ["scripts/chrome_check.py", "--test-machine", "--browser", "chrome", "--draw"], ["scripts/care_check.py", "--test-machine"], ["scripts/more_apps_check.py", "--test-machine"]],
             "more": [["scripts/reading_check.py", "--test-machine"], ["scripts/korean_check.py"], ["scripts/korean_pc_check.py", "--test-machine"], ["scripts/scorecard.py", "run", "--out", "new.json"], ["scripts/scorecard.py", "tasks", "--without-claude", "--times", "1", "--out", "t.json"], ["scripts/settings_check.py"], ["scripts/mcp_check.py"]]}
    for p in parts[sys.argv[1]]:
        try: r = subprocess.run([sys.executable, "-m", "coverage", "run", f"--rcfile={RC}", *p], env=env, timeout=900).returncode
        except subprocess.TimeoutExpired: r = "too long"
        print("COVERED BY", p, "->", r, flush=True)
    print(len(list(Path("covdata").glob(".coverage*"))), "files")
else:
    RC.write_text("[run]\nsource = triple\nrelative_files = True\n[report]\nshow_missing = True\n", encoding="ascii")
    subprocess.run([sys.executable, "-m", "coverage", "combine", f"--rcfile={RC}", "--keep", *[d for d in glob.glob("all/*") if os.path.isdir(d)]])
    subprocess.run([sys.executable, "-m", "coverage", "report", f"--rcfile={RC}", "--sort=miss", "--ignore-errors"])
