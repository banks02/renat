# Submission drafts (use only once the corresponding gates are real)

Short description:
"RENAT is a personal AI agent that discovers neglected GitHub projects, diagnoses reproducible failures and
attempts reversible repairs inside Fly.io Sprites. It uses the GitHub connector and returns a reviewable patch
with independently verified before-and-after test evidence, leaving the original repository untouched."

Social post (adapt to the actual result): "i built an ai that digs through my github graveyard and tries to bring
dead projects back to life. it reads the code, attempts repairs inside a sprite, and gives me proof of what
actually works. @flydotio #hacksgiving"

## Final drafts (2026-11-28, after the independent re-audit; supersede all drafts above)

X post (272 chars):
"RENAT, my #hacksgiving agent, revives broken repos in @flydotio Sprites. Its loop, GitHub connector reads and a 14B model run in one Sprite; code runs in a sealed second Sprite and failed fixes roll back from checkpoints. Seeded demo repo. https://github.com/banks02/renat"

Submission description:
"RENAT is a personal agent that revives broken GitHub projects inside Fly.io Sprites. Its whole loop runs in one Sprite: the controller, planner and verdicts, reads through the Sprites GitHub connector, and a local 14B open model (Qwen2.5-Coder, IQ3_XS on Ollama, CPU only). The project's code runs in a second, network-locked Sprite with no credentials. RENAT reproduces the failure twice, tries small bounded repairs, and undoes each failed attempt by restoring a real Sprite checkpoint. It reports REVIVED only after a clean independent verification: the original tests with no skips, plus a hidden black-box check whose inputs and expected outputs the model never sees. It hands back a reviewable patch and never pushes. The Sprites login stays on the operator's machine, which acts only as a credential broker for an allowlist of worker operations. Honest limits: the demo targets are seeded fixtures, and in-Sprite inference is slow (~16 min per recovery). On a second seeded fixture RENAT did not recover: its first, unseen try fixed 1 of 3 defects, and a retry after a policy fix reached 2 of 3."
