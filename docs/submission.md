# Submission drafts (use only once the corresponding gates are real)

Short description:
"RENAT is a personal AI agent that discovers neglected GitHub projects, diagnoses reproducible failures and
attempts reversible repairs inside Fly.io Sprites. It uses the GitHub connector and returns a reviewable patch
with independently verified before-and-after test evidence, leaving the original repository untouched."

Social post (adapt to the actual result): "i built an ai that digs through my github graveyard and tries to bring
dead projects back to life. it reads the code, attempts repairs inside a sprite, and gives me proof of what
actually works. @flydotio #hacksgiving"

## Final drafts (2026-11-27, matching the verified evidence)
X post (279 chars):
"I built RENAT: an agent that revives broken repos on @flydotio Sprites. It reads GitHub via the Sprites connector, runs code in a sealed Sprite, undoes failed fixes with real checkpoints, and only says REVIVED after clean tests pass. #hacksgiving https://github.com/banks02/renat"

Submission description:
"RENAT is a personal agent that finds a broken GitHub project through the Sprites GitHub connector, reproduces the failure inside a network-locked Fly.io Sprite, and tries small repairs, undoing each failed attempt with a real Sprite checkpoint restore. It hands back a reviewable patch only after independent clean verification (original tests plus a hidden black-box check) and never pushes to the repo. In the demo, model inference runs on a separate build machine (HYBRID)."
