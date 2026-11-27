# Demo plan (60–90 s), to be recorded only from real runs

1. Graveyard: approved candidate list from `renat discover` (live via the Sprites GitHub connector on renat-agent; `evidence/sample/discover-2026-11-27-connector.json`), labelled SEEDED FIXTURE.
2. Exact commit, then the real baseline failure (pytest collection error, oracle 0/4).
3. Recovery theatre: attempt 1 import fix, kept as base; rollback event; attempt 2 config fix.
4. Proof of life: 7/7 tests, oracle 4/4, patch diff, download, upstream unchanged.
5. Sprite + connector evidence (redacted `sprite-proof` JSON). Mark any time compression. A 14B call on CPU takes about 80–300 s; a full HYBRID run took about 15 min, so speed-ups must be labelled. Say clearly that the model ran on the build machine (HYBRID) Show the connector lines (repo id, commit verified, clone tree == connector tree) from run `87bdf406`, about 6 min end to end.
