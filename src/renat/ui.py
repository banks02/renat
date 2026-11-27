"""Local dashboard (spec §16). Binds to 127.0.0.1 only. Server-rendered, every value escaped.

Screens: Graveyard (/), Recovery theatre (/run/<id>), Proof of life (/run/<id>/proof).
Live updates poll /api/runs/<id>/events?after=<cursor> (monotonic event ids). No run creation
from the browser; the only mutation is cancel, protected by a per-process CSRF token.
"""
from __future__ import annotations

import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .evidence import escape as e, redact
from .state import Store, TERMINAL

CSRF = secrets.token_urlsafe(24)
DOWNLOADABLE = {"final.patch", "report.json", "report.md"}
UUID_RE = re.compile(r"^[0-9a-f-]{36}$")

CSS = """
:root{--bg:#16181a;--panel:#1f2225;--line:#2e3236;--ink:#ece9e2;--mute:#9a9e98;--green:#7fa37a;
--green2:#a9c7a4;--amber:#d9a441;--red:#c9705f;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,
Segoe UI,Inter,sans-serif}a{color:var(--green2)}header{display:flex;align-items:baseline;gap:16px;padding:18px 28px;
border-bottom:1px solid var(--line)}header h1{margin:0;font-size:20px;letter-spacing:.18em}header .tag{color:var(--mute)}
nav{margin-left:auto;display:flex;gap:18px}main{max-width:1180px;margin:0 auto;padding:24px 28px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin-bottom:18px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.14em;color:var(--mute);margin:0 0 12px}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);
vertical-align:top}th{color:var(--mute);font-weight:500;font-size:13px}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font:12px var(--mono);border:1px solid var(--line)}
.ok{color:#10140f;background:var(--green)}.warn{color:#1a1406;background:var(--amber)}.bad{color:#1a0d0a;background:var(--red)}
.run{color:var(--ink);background:#33383c}pre{background:#121416;border:1px solid var(--line);border-radius:8px;padding:12px;
overflow:auto;font:12.5px/1.45 var(--mono);max-height:420px;white-space:pre-wrap}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.kv{display:grid;grid-template-columns:200px 1fr;gap:6px 14px}
.kv div:nth-child(odd){color:var(--mute)}.timeline{list-style:none;margin:0;padding:0}.timeline li{padding:7px 0 7px 18px;
border-left:2px solid var(--line);position:relative;font-size:14px}.timeline li:before{content:"";position:absolute;
left:-6px;top:13px;width:10px;height:10px;border-radius:50%;background:var(--mute)}.timeline li.STATE:before{background:var(--green)}
.timeline li.POLICY_REJECTED:before,.timeline li.UNAPPROVED_MUTATION:before{background:var(--amber)}
.timeline time{color:var(--mute);font:12px var(--mono);margin-right:8px}.add{color:var(--green2)}.del{color:var(--red)}
.note{color:var(--mute);font-size:13px}button{background:var(--amber);border:0;border-radius:6px;padding:6px 12px;cursor:pointer}
.big{font-size:28px;margin:4px 0 6px}
"""


def badge(status: str) -> str:
    cls = "ok" if status in ("REVIVED", "ALREADY_HEALTHY") else "warn" if status in (
        "PARTIALLY_RECOVERED", "NEEDS_OWNER_INPUT", "BLOCKED_INFRA", "BUDGET_EXHAUSTED", "CANCELLED",
        "UNSUPPORTED") else "bad" if status in ("NOT_RECOVERED", "MODEL_ERROR") else "run"
    return f'<span class="badge {cls}">{e(status)}</span>'


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport"
content="width=device-width,initial-scale=1"><title>{e(title)} · RENAT</title><style>{CSS}</style></head><body>
<header><h1>RENAT</h1><span class="tag">Dead code. Second life.</span><nav><a href="/">Graveyard</a></nav></header>
<main>{body}</main></body></html>""".encode()


def diff_html(patch: str) -> str:
    out = []
    for line in patch.splitlines():
        cls = "add" if line.startswith("+") and not line.startswith("+++") else \
              "del" if line.startswith("-") and not line.startswith("---") else ""
        out.append(f'<span class="{cls}">{e(line)}</span>' if cls else e(line))
    return "<pre>" + "\n".join(out) + "</pre>"


class App:
    def __init__(self, settings, read_only: bool = False):
        self.s, self.read_only = settings, read_only
        self.store = Store(settings.db_path)

    def report(self, run_id: str) -> dict | None:
        p = self.s.runs_dir / run_id / "evidence" / "report.json"
        return json.loads(p.read_text()) if p.exists() else None

    def graveyard(self) -> bytes:
        disc = self.s.home / "discovery.json"
        cand_rows = ""
        if disc.exists():
            for c in json.loads(disc.read_text()).get("candidates", []):
                comps = ", ".join(f"{e(k)} {v}" for k, v in c["components"].items())
                cand_rows += (f"<tr><td>{e(c['full_name'] or '?')}</td><td>{e(str(c.get('pushed_at')))}</td>"
                              f"<td>{e(str(c.get('language')))}</td><td><b>{c['total']}</b><div class=note>{comps}</div>"
                              f"<div class=note>unknown: {e(', '.join(c['unknown']) or 'none')}</div></td>"
                              f"<td>{e(c['excluded'] or 'eligible')}</td></tr>")
        cand = (f"<table><tr><th>Repository</th><th>Last push</th><th>Language</th><th>Score</th><th>Eligibility</th></tr>"
                f"{cand_rows}</table><p class=note>Only repositories in the approved scope are shown. Inactivity is a "
                f"discovery signal, not evidence of failure.</p>") if cand_rows else \
            "<p class=note>No connector discovery yet. Run <code>renat discover --allow owner/repo</code> from the " \
            "discovery Sprite; results appear here.</p>"
        rows = ""
        for r in self.store.runs():
            rep = self.report(r["run_id"]) or {}
            seeded = " <span class='badge warn'>SEEDED FIXTURE</span>" if rep.get("repository", {}).get("seeded_fixture") else ""
            ex = (rep.get("environment") or {}).get("executor", {}) if isinstance(rep.get("environment"), dict) else {}
            rows += (f"<tr><td><a href='/run/{e(r['run_id'])}'>{e(r['run_id'][:8])}</a></td><td>{e(r['repo_id'] or '')}"
                     f"{seeded}</td><td><code>{e((r['commit_sha'] or '')[:12])}</code></td><td>{badge(r['status'])}</td>"
                     f"<td>{e(ex.get('label', ex.get('kind', '?')) if ex else '?')}</td><td>{e(r['created_at'])}</td>"
                     f"<td><a href='/run/{e(r['run_id'])}/proof'>Proof of life</a></td></tr>")
        runs = f"<table><tr><th>Run</th><th>Repository</th><th>Commit</th><th>Status</th><th>Worker</th><th>Created (UTC)</th><th></th></tr>{rows}</table>" \
            if rows else "<p class=note>No runs yet.</p>"
        return page("Graveyard", f"<div class=panel><h2>Graveyard · approved candidates</h2>{cand}</div>"
                                 f"<div class=panel><h2>Recovery attempts</h2>{runs}<p class=note>Runs are started "
                                 f"from the CLI with a saved approval manifest: <code>renat run --approval FILE</code>. "
                                 f"The dashboard never creates runs.</p></div>")

    def theatre(self, run_id: str) -> bytes:
        run = self.store.run(run_id)
        rep = self.report(run_id) or {}
        events = self.store.events(run_id)
        items = "".join(self._event_li(ev) for ev in events)
        cursor = events[-1]["event_id"] if events else 0
        base_log = self._log(run_id, "baseline-1-pytest.log")
        attempts = ""
        for a in self.store.attempts(run_id):
            patch_p = self.s.runs_dir / run_id / "evidence" / "attempts" / str(a["attempt_no"]) / "candidate.patch"
            arec = next((x for x in rep.get("attempts", []) if x.get("attempt") == a["attempt_no"]), {})
            diag = "".join(f"<li>{e(d['claim'])} <span class=note>{e(', '.join(d['evidence_ids']))}</span></li>"
                           for d in arec.get("diagnosis", []))
            pol = f"<p><span class='badge warn'>policy</span> {e(arec['policy_error'])}</p>" if arec.get("policy_error") else ""
            rb = arec.get("rollback")
            rbh = (f"<p class=note>Rollback: {e(rb['mode'])}, sentinel absent={rb['sentinel_absent']}, baseline manifest "
                   f"restored={rb['manifest_matches']}, {rb['duration_ms']} ms</p>") if rb else ""
            attempts += (f"<div class=panel><h2>Recovery attempt {a['attempt_no']} · {badge(a['status'])}</h2>"
                         f"{'<ul>' + diag + '</ul>' if diag else ''}{pol}"
                         f"{diff_html(patch_p.read_text()) if patch_p.exists() else ''}"
                         f"{'<p class=note>checks: pytest ' + e(json.dumps({k: arec['pytest'].get(k) for k in ('exit_code','tests','failures','errors','skipped')})) + ' · oracle ' + e(arec.get('oracle','')) + '</p>' if arec.get('pytest') else ''}"
                         f"{rbh}</div>")
        cancel = "" if run["status"] in TERMINAL or self.read_only else (
            f"<form method=post action='/run/{e(run_id)}/cancel'><input type=hidden name=csrf value='{CSRF}'>"
            f"<button>Cancel run</button></form>")
        cp = rep.get("checkpoint") or {}
        cph = f"<pre>{e(json.dumps(cp, indent=2))}</pre>" if cp else "<p class=note>not reached</p>"
        body = f"""
<div class=panel><h2>Recovery theatre</h2><div class=kv>
<div>Run</div><div><code>{e(run_id)}</code></div><div>Repository</div><div>{e(run['repo_id'] or '')}</div>
<div>Commit</div><div><code>{e(run['commit_sha'])}</code></div><div>Status</div><div id=status>{badge(run['status'])}</div>
</div>{cancel}<p><a href='/run/{e(run_id)}/proof'>Proof of life →</a></p></div>
<div class=grid><div class=panel><h2>Timeline (live from controller events)</h2><ul class=timeline id=tl>{items}</ul></div>
<div><div class=panel><h2>Diagnosis input · baseline failure</h2><pre>{e(base_log[-3500:])}</pre></div>
<div class=panel><h2>Checkpoint</h2>{cph}</div></div></div>{attempts}
<script>
let cursor={cursor};const tl=document.getElementById('tl');
function esc(s){{const d=document.createElement('div');d.textContent=s;return d.innerHTML}}
async function poll(){{try{{const r=await fetch('/api/runs/{e(run_id)}/events?after='+cursor);const j=await r.json();
for(const ev of j.events){{cursor=ev.event_id;const li=document.createElement('li');li.className=ev.type;
li.innerHTML='<time>'+esc(ev.timestamp.slice(11,19))+'Z</time><b>'+esc(ev.type)+'</b> '+esc(ev.text);tl.appendChild(li)}}
if(j.status){{document.getElementById('status').textContent=j.status}}if(!j.terminal)setTimeout(poll,2000)}}catch(e){{setTimeout(poll,5000)}}}}
poll();
</script>"""
        return page("Recovery theatre", body)

    @staticmethod
    def _event_text(ev) -> str:
        p = ev["payload"]
        if ev["type"] == "STATE":
            return f"{p.get('from', '')} → {p.get('to')} {p.get('reason', '')}".strip()
        return redact(str(p.get("msg", json.dumps(p)[:200])))

    def _event_li(self, ev) -> str:
        return (f"<li class='{e(ev['type'])}'><time>{e(ev['timestamp'][11:19])}Z</time><b>{e(ev['type'])}</b> "
                f"{e(self._event_text(ev))}</li>")

    def _log(self, run_id, name) -> str:
        p = self.s.runs_dir / run_id / "evidence" / "logs" / name
        return p.read_text(errors="replace") if p.exists() else "(not available)"

    def proof(self, run_id: str) -> bytes:
        rep = self.report(run_id)
        if not rep:
            return page("Proof of life", "<div class=panel><p class=note>Report not written yet (run in progress).</p></div>")
        fp = self.s.runs_dir / run_id / "evidence" / "final.patch"
        b = rep.get("baseline") or {}
        v = rep.get("verification") or {}
        vp = v.get("pytest", {}) if isinstance(v, dict) else {}
        b1 = b.get("run1", {}) if isinstance(b, dict) else {}
        PASS, FAIL = '<span class="badge ok">pass</span>', '<span class="badge bad">fail</span>'
        orc_rows = "".join(f"<tr><td>{e(c['id'])}</td><td>{PASS if c['passed'] else FAIL}</td>"
                           f"<td>{c['exit_code']}</td><td class=note>{e(c['reason'])}</td></tr>"
                           for c in (v.get("oracle", []) if isinstance(v, dict) else []))
        seeded = "<p><span class='badge warn'>SEEDED DEMO FIXTURE</span> intentionally introduced defects</p>" \
            if rep["repository"].get("seeded_fixture") else ""
        env = rep.get("environment") or {}
        exl = env.get("executor", {}).get("label", "?") if isinstance(env, dict) else "?"
        mr = str((env.get("model_runtime") if isinstance(env, dict) else None) or rep["model"].get("runtime") or "?")
        mrt = (f"<span class='badge warn'>HYBRID</span> {e(mr)}" if "HYBRID" in mr or "NOT inside" in mr
               else e(mr))   # audit m: inference location must be visible, not just in report.json
        dl = "".join(f"<a href='/download/{e(run_id)}/{n}'>{n}</a> &nbsp; " for n in sorted(DOWNLOADABLE)
                     if (self.s.runs_dir / run_id / "evidence" / n).exists())
        body = f"""
<div class=panel><h2>Proof of life</h2><div class=big>{badge(rep['outcome'])}</div><p>{e(rep['outcome_reason'])}</p>{seeded}
<div class=kv><div>Repository</div><div>{e(rep['repository']['repo'])}</div><div>Exact commit</div><div><code>{e(rep['repository']['commit_sha'])}</code></div>
<div>Worker</div><div>{e(exl)}</div><div>Agent runtime</div><div>{e(str(env.get('agent_runtime', '?')) if isinstance(env, dict) else '?')}</div>
<div>Model</div><div>{e(rep['model']['provider'])} / {e(rep['model']['model'])} · {rep['model']['calls']} calls</div>
<div>Model runtime</div><div>{mrt}</div>
<div>Final patch SHA-256</div><div><code>{e((rep.get('final_patch') or {}).get('sha256', 'none'))}</code></div>
<div>Upstream</div><div>{e(json.dumps(rep.get('upstream')))}</div><div>Elapsed</div><div>{rep['elapsed_s']} s</div></div>
<p>Download: {dl or '<span class=note>nothing to download</span>'}</p></div>
<div class=grid><div class=panel><h2>Before (baseline, approved SHA)</h2><table>
<tr><th>pytest exit</th><td>{e(str(b1.get('exit_code')))}</td></tr><tr><th>tests / failures / errors</th><td>{e(str(b1.get('tests')))} / {e(str(b1.get('failures')))} / {e(str(b1.get('errors')))}</td></tr>
<tr><th>black-box oracle</th><td>{e(str(b.get('oracle1') if isinstance(b, dict) else ''))}</td></tr><tr><th>repeatable</th><td>{e(str(b.get('oracle1') == b.get('oracle2') if isinstance(b, dict) else ''))}</td></tr></table></div>
<div class=panel><h2>After (clean independent verification)</h2><table>
<tr><th>pytest exit</th><td>{e(str(vp.get('exit_code')))}</td></tr><tr><th>tests / passed / skipped</th><td>{e(str(vp.get('tests')))} / {e(str(vp.get('passed')))} / {e(str(vp.get('skipped')))}</td></tr>
<tr><th>expected test functions</th><td>{e(str(v.get('expected_test_functions') if isinstance(v, dict) else ''))}</td></tr>
<tr><th>network during checks</th><td>{e(str(vp.get('network')))}</td></tr></table>
<table><tr><th>oracle case</th><th>result</th><th>exit</th><th></th></tr>{orc_rows}</table></div></div>
<div class=panel><h2>Review patch</h2>{diff_html(fp.read_text()) if fp.exists() else '<p class=note>No verified patch.</p>'}
<p class=note>Nothing was pushed. Apply locally after review: <code>git checkout {e(rep['repository']['commit_sha'][:12])} &amp;&amp; git apply final.patch</code></p></div>
<div class=panel><h2>Reproduce</h2><pre>{e(chr(10).join(rep.get('reproduce', [])))}</pre><h2>Limitations</h2><ul>{''.join(f'<li>{e(x)}</li>' for x in rep.get('limitations', []))}</ul></div>"""
        return page("Proof of life", body)


def serve(settings, port: int = 8787, read_only: bool = False):
    app = App(settings, read_only)

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body: bytes, ctype="text/html; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; "
                                                        "script-src 'unsafe-inline'; connect-src 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlparse(self.path)
            parts = [p for p in u.path.split("/") if p]
            try:
                if not parts:
                    return self._send(200, app.graveyard())
                if parts[0] == "run" and len(parts) >= 2 and UUID_RE.match(parts[1]):
                    if len(parts) == 2:
                        return self._send(200, app.theatre(parts[1]))
                    if parts[2] == "proof":
                        return self._send(200, app.proof(parts[1]))
                if parts[:2] == ["api", "runs"] and len(parts) == 4 and UUID_RE.match(parts[2]) and parts[3] == "events":
                    after = int(parse_qs(u.query).get("after", ["0"])[0])
                    run = app.store.run(parts[2])
                    evs = [{"event_id": ev["event_id"], "type": ev["type"], "timestamp": ev["timestamp"],
                            "text": App._event_text(ev)} for ev in app.store.events(parts[2], after)]
                    return self._send(200, json.dumps({"events": evs, "status": run["status"],
                                                       "terminal": run["status"] in TERMINAL}).encode(),
                                      "application/json")
                if parts[0] == "download" and len(parts) == 3 and UUID_RE.match(parts[1]) and parts[2] in DOWNLOADABLE:
                    p = settings.runs_dir / parts[1] / "evidence" / parts[2]
                    if p.exists():
                        return self._send(200, p.read_bytes(), "text/plain; charset=utf-8",
                                          {"Content-Disposition": f"attachment; filename={parts[2]}"})
            except Exception as ex:  # noqa: BLE001
                return self._send(500, page("Error", f"<div class=panel><pre>{e(type(ex).__name__)}: {e(str(ex))}</pre></div>"))
            self._send(404, page("Not found", "<div class=panel>Not found</div>"))

        def do_POST(self):
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            n = int(self.headers.get("Content-Length", "0") or 0)
            form = parse_qs(self.rfile.read(min(n, 4096)).decode())
            if (not app.read_only and len(parts) == 3 and parts[0] == "run" and UUID_RE.match(parts[1])
                    and parts[2] == "cancel" and form.get("csrf", [""])[0] == CSRF):
                d = settings.runs_dir / parts[1]
                if d.exists():
                    (d / "CANCEL").write_text("cancel requested from dashboard\n")
                return self._send(303, b"", extra={"Location": f"/run/{parts[1]}"})
            self._send(403, page("Forbidden", "<div class=panel>Forbidden</div>"))

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"RENAT dashboard on http://127.0.0.1:{port} (localhost only)")
    srv.serve_forever()
