import json, os, time
from renat.relay import RelayExecutor
from renat.cli import _runtime
from renat.config import Settings
ex = RelayExecutor("renat-worker")
t = time.time()
print("worker identity:", json.dumps(ex.identity()["info"]))
r = ex.run(["python3", "-c", "import socket;print(socket.gethostname())"], ".", 30)
print("worker run:", r.exit_code, r.stdout.strip(), r.network)
print("net probe:", ex.probe_connector("https://api.sprites.dev/v1/gateway/list"))
rt = _runtime(Settings())
import socket; print("controller host:", socket.gethostname(), "| connector runtime:", rt.label)
g = rt.call({"op": "github", "mode": "gateway", "allowlist": ["banks02/renat-demo-weather"], "calls": [{"kind": "repo", "repo": "banks02/renat-demo-weather"}]})
print("connector from controller host:", g.get("ok"), [l.get("status") for l in g.get("log", [])])
time.sleep(int(os.environ.get("SMOKE_SILENCE_S", "40")))   # silence > heartbeat interval
print("after the silence, still connected:", ex.tree_hashes("proof") is not None, round(time.time() - t, 1), "s")
