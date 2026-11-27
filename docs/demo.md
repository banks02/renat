# Demo plan (60–90 s), to be recorded only from real runs

1. Graveyard: approved candidate list from `renat discover` (connector; pending, so skip this step or show it as pending), labelled SEEDED FIXTURE.
2. Exact commit, then the real baseline failure (pytest collection error, oracle 0/4).
3. Recovery theatre: attempt 1 import fix, kept as base; rollback event; attempt 2 config fix.
4. Proof of life: 7/7 tests, oracle 4/4, patch diff, download, upstream unchanged.
5. Sprite + connector evidence (redacted `sprite-proof` JSON). Mark any time compression. A 14B call on CPU takes about 80–300 s; a full HYBRID run took about 15 min, so speed-ups must be labelled. Say clearly that the model ran on the build machine (HYBRID) and that the GitHub connector step is pending, unless it has since been done live.
