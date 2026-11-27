# Security notes

RENAT treats every target repository as potentially hostile: build hooks, tests, prompt injection and
dependencies are all assumed untrusted.

Controls that exist in code:
- Source: full-SHA pin with `rev-parse` check; refuses symlinks, gitlinks/submodules, LFS pointers, non-regular files, oversize trees and secret-looking files or content. Hooks are disabled for every git call.
- Execution: argv arrays only (no shell strings from the model), an allowlisted environment, a new process group, wall-clock timeouts, truncated output, and `unshare -rn` to deny the network when the worker supports it (checked at runtime and recorded per check).
- Dependencies: pinned wheels installed with `--no-index --require-hashes`.
- Model: strict JSON (duplicate and unknown keys rejected), one repair re-ask, cited evidence IDs must exist, exact unique old_text edits, editable globs only, protected test/config/CI/dependency files, prohibited-pattern scan of added code (pytest detection, env sniffing, dynamic exec, network/process access, exit manipulation), 5 file / 300 line caps.
- Verification: fresh clone + `git apply --check`, a manifest equal to the baseline plus exactly the authorised diff, a fresh venv in a fresh slot, junit counts compared against static test-function counts, no skips, and a frozen black-box oracle compared on the controller side.
- Connector: GET only, route and repo allowlist, no redirects, sanitised request log (status/route/time only).
- Dashboard: 127.0.0.1 only, all text escaped, CSP header, no run creation, CSRF-protected cancel, download allowlist.

Proven live on real Sprites (2026-11-27, `evidence/sample/sprite-proof-2026-11-27.json`):
- worker egress is denied by the Sprite network policy and by the netns;
- the worker cannot reach the connector gateway;
- checkpoint restore removes a sentinel file and restores the manifest;
- isolation still holds after a restore.

GitHub connector (live, `evidence/sample/sprite-proof-2026-11-27-connector.json`):
- GETs from the agent Sprite succeed (T04);
- the worker cannot reach the exact connector URL or the gateway list;
- RENAT itself sends only GETs on allowlisted routes.

Caveats:
- The OAuth scope `repo` would allow writes. A dashboard `allowed_endpoints` rule (e.g. `/repos/banks02/renat-demo-weather*`) would enforce read-only on the gateway side too.
- A name prefix `renat-agent` also matches future Sprites named `renat-agent…`.
Only the reviewed seeded fixture has been run.
