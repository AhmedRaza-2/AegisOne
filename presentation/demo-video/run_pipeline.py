"""Rebuild the demo world and re-record every product clip, in dependency order."""
import subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).parent
STEPS = [
    ("reset demo instance",       "env/reset_demo.py"),
    ("record setup wizard",       "record/rec_setup.py"),
    ("set demo passwords",        "env/set_demo_passwords.py"),
    ("seed a working day",        "env/seed_activity.py"),
    ("prime secure chat",         "env/prime_chat.py"),
    ("record employee clips",     "record/rec_employee.py"),
    ("record admin tour",         "record/rec_admin.py"),
]
start = int(sys.argv[sys.argv.index('--from') + 1]) if '--from' in sys.argv else 0
for name, script in STEPS[start:]:
    t0 = time.time()
    print(f"\n=== {name} ({script})", flush=True)
    r = subprocess.run([sys.executable, "-X", "utf8", Path(script).name], cwd=ROOT / Path(script).parent)
    print(f"--- {name}: exit {r.returncode} in {time.time()-t0:.0f}s", flush=True)
    chk = subprocess.run(["docker","exec","aegisdemo-db","psql","-U","aegis","-d","aegisone","-Atc","select count(*) || ' departments: ' || coalesce(string_agg(name, ','), '-') from departments;"], capture_output=True, text=True)
    print("    DB check ->", chk.stdout.strip() or chk.stderr.strip()[:80], flush=True)
    if r.returncode:
        sys.exit(f"pipeline stopped at: {name}")
print("\nPIPELINE OK")
