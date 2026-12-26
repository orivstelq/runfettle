"""macOS smoke check for the wheel and migration from the previous official wheel.

Arguments are the new asset directory, a directory with verified v0.1.0
assets, then the four local model parameters used by real_model.py.
All work is confined to a new temporary directory and the two loopback ports.
"""

import json
import os
import pty
import secrets
import select
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

repo = Path.cwd()
old = Path(sys.argv[2]).resolve()
assets = (repo / sys.argv[1]).resolve()
workspace = TemporaryDirectory(prefix="runfettle-install-")
working = Path(workspace.name)
print(working.name, flush=True)
os.chdir(working)
shutil.copyfile(repo / "scripts/real_model.py", working / "real_model.py")
start = time.perf_counter()


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


run("uv", "venv", "--python", "3.12")
run("uv", "pip", "sync", "--require-hashes", assets / "runfettle-runtime.txt")
run("uv", "pip", "install", "--no-deps", next(assets.glob("*.whl")))
rf = working / ".venv/bin/runfettle"
python = working / ".venv/bin/python"


def ready(p, port, path):
    for _ in range(120):
        assert p.poll() is None
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{port}/" + path, timeout=1).read()
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Startup failed")


def close(p):
    p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=20) == 0


p = subprocess.Popen([rf, "demo", "--port", "8241"])
try:
    data = json.loads(ready(p, 8241, "records.json"))
    run(
        python,
        "-c",
        """from runfettle.replay import replay
import sys,json
traces=json.load(sys.stdin)["runs"]
assert any(replay(r["trace"])["terminal"]=="succeeded" for r in traces)
""",
        input=json.dumps(data).encode(),
    )
    print("Recorded success from fresh venv", round(time.perf_counter() - start, 3), flush=True)
    assert not Path("runfettle-state").exists()
finally:
    close(p)
# Provision accounts through the interactive path. Keep all terminal output private.
child, fd = pty.fork()
if not child:
    os.execv(str(rf), [str(rf), "setup"])
for name in ("author", "pilot", "reviewer"):
    password = secrets.token_urlsafe(24)
    for prompt, value in [
        (b"username: ", name),
        (b"characters): ", password),
        (b"Confirm password: ", password),
    ]:
        block = b""
        while prompt not in block:
            assert select.select([fd], [], [], 6)[0]
            block += os.read(fd, 4096)
        os.write(fd, (value + "\n").encode())
assert select.select([fd], [], [], 8)[0]
while True:
    try:
        if not os.read(fd, 4096):
            break
    except OSError:
        break
os.close(fd)
assert os.waitpid(child, 0)[1] == 0
model = sys.argv[3:]
run(rf, "model-config", *model)
p = subprocess.Popen([rf, "up", "--port", "8242"])
try:
    assert b"Sign in" in ready(p, 8242, "signin")
    run(rf, "doctor")
    run(
        python,
        "-c",
        """from runfettle import control
from runfettle.settings import Settings
from runfettle.evaluation import evaluate,DATASET
from runfettle.replay import export,replay
import time,json
from pathlib import Path
s=Settings(Path("runfettle-state"))
m=s.model()
from real_model import config
author=dict(name="author",role="developer")
review=dict(name="reviewer",role="reviewer")
pilot=dict(name="pilot",role="operator")
spec=config("document")
cases=evaluate(spec,m)
with s.control.connect(write=True) as c:
    v=control.create_version(c,author,"first",spec.asdict())
    e=control.save_evaluation(c,author,v,DATASET,m.fingerprint,cases)
    control.deploy(c,review,v,dataset=DATASET,model=m.fingerprint,decision="deploy",note="Verified local examples",evaluation_id=e)
    rid=control.start(c,pilot,"first","DOC-216","",model=m.fingerprint)
for _ in range(100):
    with s.control.connect() as c: result=replay(export(c,rid))
    if result["terminal"]:break
    time.sleep(.1)
assert result["terminal"]=="succeeded" and result["prediction"]["fields"]["amount_minor"]==126050
""",
        env={**os.environ, "PYTHONPATH": str(working)},
    )
    print("First successful live workflow", round(time.perf_counter() - start, 3), flush=True)
finally:
    close(p)
run("uv", "venv", "--python", "3.12", "previous")
run(
    "uv",
    "pip",
    "sync",
    "--python",
    "previous/bin/python",
    "--require-hashes",
    old / "runfettle-runtime.txt",
)
run(
    "uv",
    "pip",
    "install",
    "--python",
    "previous/bin/python",
    "--no-deps",
    old / "runfettle-0.1.0-py3-none-any.whl",
)
run("previous/bin/runfettle", "--state", "existing", "init", "--sample")
# Upgrade a populated prior schema with genuine workflow history.
run(
    "previous/bin/python",
    "-c",
    """from pathlib import Path
from runfettle.settings import Settings
from real_model import measure
from runfettle.inference import LocalModel
import sys
result=measure(LocalModel(*sys.argv[1:]),Settings(Path("existing")))
assert result["verified"]==18
""",
    *model,
)
run(rf, "--state", "existing", "init")
run(rf, "--state", "existing", "init")
run(
    python,
    "-c",
    """from runfettle.settings import Settings
from runfettle.replay import replay,export
from pathlib import Path
s=Settings(Path("existing"))
with s.control.connect() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0]==2
    assert len([replay(export(c,r[0])) for r in c.execute("SELECT id FROM runs")])==3
with s.connector.connect() as c:
    assert c.execute("SELECT count(*) FROM effects").fetchone()[0]==1
""",
)
print("Existing wheel upgrade and 3 legacy replays passed")
