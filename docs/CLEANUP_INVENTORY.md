# Cleanup inventory — Auto-Nixo

Phase 3 deliverable. **Nothing in this list has been deleted.** Each item
needs Mota's explicit approval before removal; this document only records
what looks extra/legacy, why, and the risk of removing it.

Groups: **A. Safe to remove** (low risk, still needs approval) ·
**B. Needs decision** (real trade-off) · **C. Keep** (looks extra, is not).

## A. Safe to remove (5 items)

| Path | Why candidate | Risk of removal | Recommended |
|---|---|---|---|
| `Darkoob_phase0 (2).zip` (root, ~277 KB) | Binary archive committed at root; `*.zip` is already gitignored, so it slipped in before the rule. Duplicate-upload naming `(2)`. | Low — contents are presumably an old snapshot; git history keeps it recoverable. | Delete from tree (history retains it). |
| `patch_report.py` (root) | One-off script that already ran: it rewrites one line of `reports/research/PHASE4_REPORT.md`. It also embeds a proxy host/port in source. | Low for function; note the embedded address also lives in git history — removing the file does not scrub history (separate decision). | Delete; decide separately whether history scrubbing is worth it. |
| `README_BATCH1.md` (root) | Batch-era readme parallel to `README.md`; overlapping onboarding docs drift apart. | Low — check nothing links to it first. | Merge anything unique into `README.md`, then delete. |
| `PUSH_INSTRUCTIONS.md` (root) | One-time push instructions from an earlier workflow. | Low. | Delete or fold into `OPERATING.md`. |
| `reports/M4_report.md`, `M5_report.md`, `M6_report.md` | 26-byte stubs (placeholders never filled). | Low. | Delete stubs; keep `reports/INDEX.md` updated. |

## B. Needs decision (7 items)

| Path | Why candidate | Risk of removal | Recommended |
|---|---|---|---|
| `archive/legacy_dart_flutter/` (whole tree: `apps/engine`, `apps/ui`, `packages/core`) | Archived copy of the Dart/Flutter implementation, duplicating `apps/engine` + `packages/core` plus an old UI app. Biggest source of "which panel/settings is real?" confusion. | Medium — it is the only copy of the old Flutter UI (`apps/ui`) and may hold reference behaviour not ported to Python. | Decision: delete after confirming Python engine + new panel cover needed behaviour, or move to a separate archive repo/tag. Do not keep in-tree long term. |
| `apps/engine/` (Dart engine: `lib/src/*`, tests) | Second, parallel engine implementation (pipeline, sizing/roulette in Dart via `packages/core`). Settings edited here do not affect the Python engine. | High if anything still runs it in production; low if Python `engine_py` is the only runtime. | Decision: confirm runtime. If Python-only, archive/delete together with `packages/core`; if Dart still runs, document which is authoritative instead. |
| `packages/core/` (Dart core: risk, parser, classifier) | Duplicate roulette/sizing/parser logic in Dart. | Same as `apps/engine` — coupled to it. | Decide together with `apps/engine`. |
| `apps/engine/engine_config.json` (real config beside `engine_config.example.json`) | Real local config tracked in git; may contain environment-specific values. Contents were **not** inspected for this inventory. Phase 3 added it to `.gitignore`, but gitignore does not untrack an already-tracked file. | Medium — untracking is safe for the local copy, but if values inside are sensitive they remain in history. | Decision: `git rm --cached` to untrack (keeps local file), review whether history scrubbing/rotation is needed. Owner should eyeball contents. |
| `STATUS.md` + `CHECKLIST.md` + `DECISIONS.md` + `GLUE_REGISTER.md` (root) | Four parallel status/decision docs; they lag the code and contradict each other over time. | Medium — they hold project history/decisions not elsewhere. | Decision: pick one living doc (e.g. `STATUS.md`), move the rest under `docs/history/` or delete after extracting open items. |
| `reports/` milestone + research reports (`M0`–`M3`, `research/*`) | Historical phase reports; useful audit trail, noisy in-tree. | Low–medium — loss of in-repo history (git history retains). | Decision: keep, or move to `docs/history/`. |
| `Health_Check.bat`, `Start_Nixo.bat`, `Stop_Nixo.bat` (root) | Windows launchers; may reference old Dart/panel paths. | Medium — may be Mota's actual start/stop workflow. | Decision: verify they start the current Python stack + panel; update paths or delete. |

## C. Keep (6 items)

| Path | Why it looks extra | Why keep |
|---|---|---|
| `mt5/NixoLink.mq5` | Large single MQL5 file, separate language. | It is the MT5 bridge (risk-per-lot, OPEN gate); the Python engine depends on it. |
| `listener/` (`listener.py`, `api.py`, `panel.html`) | Separate from `engine_py`. | Telegram listener + management panel backend; Phase 3 panel lives here. |
| `engine_py/` | Newer Python engine beside Dart code. | Current source of truth for risk/roulette/execution planning. |
| `engine_py/engine_config.example.json`, `apps/engine/engine_config.example.json`, `telegram_proxy.example.json` | Config-looking files. | Examples only; real configs are gitignored. |
| `docs/architecture.md`, `OPERATING.md`, `AGENTS.md`, `THIRD_PARTY.md` | More docs. | Architecture, operations, agent rules, licensing — distinct purposes. |
| `scripts/fetch_tdjson.ps1` | One-off looking script. | Fetches a native dependency; keep until listener setup is documented another way. |

## Notes

- `.gitignore` (Phase 3) now covers real `engine_config.json` /
  `telegram_proxy.json` at any depth (examples exempted) and Python
  caches. Already-tracked files stay tracked until explicitly untracked.
- Deleting from the tree never erases git history. Anything sensitive
  that was committed (real config, proxy address in `patch_report.py`)
  needs a separate history/rotation decision by Mota.
- Suggested order after approval: A-group first (one PR), then the
  Dart/archive decision (B) as its own PR, then docs consolidation.
