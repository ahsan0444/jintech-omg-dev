# CHANGES — jintech-omg-dev 1.7.3 → 1.7.4 (Atlassian MCP v2 tool names)

- **`procedures/inline/ticket-comment.md`** — `addOrEditJiraIssueComment` with `commentBody`.
- **`procedures/inline/ticket-transition.md`** — transitions are listed with `executeRead` / `listJiraIssueTransitions`.
- **`skills/ticket/references/conditional-steps.md`** — specs are read with `getConfluenceContent`.

---

# CHANGES — jintech-omg-dev 1.7.2 → 1.7.3 (no more _enc warnings)

- **`skills/prepr/references/check-prompts.md`** — the check for missing `_enc` function variants is removed. Encrypted sites are retired.

---

# CHANGES — jintech-omg-dev 1.7.1 → 1.7.2 (corrections are no longer dropped)

- **`hook-scripts/session-end-capture.py`** — a full queue file is renamed and a new one started; before, everything after the 400-line cap was dropped. A session that ends more than once is captured once, and a long session is no longer cut at its first 15 matches.
- **tests** — rotation and repeat capture.

---

# CHANGES — jintech-omg-dev 1.7.0 → 1.7.1 (product-graph starts again)

- **`servers/product-graph/requirements.txt`** — `mcp` held below 2. 1.7.0 let it move to 2.x, which has no `FastMCP`, so the product-graph server stopped at start.
- **`servers/_shared_venv.py`** — the environment is rebuilt when either requirements file changes.
- **tests** — both servers are started and must answer.

---

# CHANGES — jintech-omg-dev 1.6.3 → 1.7.0 (our own code graph replaces code-review-graph)

code-review-graph was weak on this codebase even after the 1.6.3 repairs: no templates, no database functions, search that matched only exact phrases, and a 1.5 GB install. **`omg-graph`** replaces it.

| Measured on omg | code-review-graph | omg-graph |
|---|---|---|
| Right function in the top 5, plain-English query | 17% | 67% |
| Edited file in the top 5, real past queries | 19% | 59% |
| Perl functions found | 7,602 | the same 7,602 and 31 more |
| Perl call links | 28,485 (0 across modules before 1.6.3) | 34,876 |
| Templates, page URL → route, Perl → database function | none | linked |
| Install | 1.5 GB | about 130 MB, optional |

- **`servers/omg_graph.py`**, **`omg_graph_server.py`** — five tools: `search`, `function`, `trace`, `file`, `impact`. Refreshed inside the server before every answer, so the refresh, linking and answer-check hooks of 1.6.3 are gone.
- **skills and agents** use the new tools. `/prepr`, `/pr` and `/implement` take their risk tier from `impact`; `/verify` tests the routes it lists; `/pgmustard` starts from the callers of the database function.
- **`graph-hint`** replaces `enforce-mcp-search`; **`product-graph-refresh`** keeps the product graph current.
- Removed: `start-crg`, `_run_embed`, `graph_fresh`, `link_perl_calls`, `graph_routes`, `graph_bench`, `graph-check-answer`, `record-graph-empty`, `post-edit-update`, `/embed-graph`.

---

# CHANGES — jintech-omg-dev 1.6.2 → 1.6.3 (code graph: correct, fresh and self-checking)

`callers_of` answered 0 for every Perl function called from another module (3,656 functions in omg): calls were stored as `module::function`, functions under their file path, and the two never met. code-review-graph 2.4.0.1 has the same gap.
- **`servers/link_perl_calls.py`** — links those calls after every refresh; ambiguous names are left alone. omg: 0% → 99.8% of 24,840 cross-module calls. Also drops embeddings of deleted code (81% of them).
- **`servers/graph_fresh.py`** + **`hook-scripts/graph-before-query.py`** — the graph is brought up to date right before each query, judged by file content, so pulls, branch switches, reverts and edits made outside Claude are covered. Worktrees get their own graph, copied from the main checkout. The product graph is rebuilt the same way. If a refresh is slow or impossible, Claude is told, or the query is refused, rather than answered wrongly.
- **`hook-scripts/graph-check-answer.py`** — `callers_of` is compared with the source: missed callers, route references (`\\&module::fn`), template functions and shortened lists are added to the answer.
- **`servers/graph_routes.py`** — which routes reach a function, with the call chain. Replaces stored flows, which all pointed at deleted nodes; the flow tools are refused with a pointer to it.
- **Depth** — impact radius uses depth 1: at 2 it returned about 60% of omg.
- **`post-edit-update`** no longer updates the code graph on every edit.
- **skills, investigator** — removed calls with arguments those tools do not have (`node=`, `flow_name=`).
- **`servers/graph_bench.py`** — scores any graph against the Perl source.
- **tests** — the runner sat mid-file, so later classes were skipped when run directly.

---

# CHANGES — jintech-omg-dev 1.6.1 → 1.6.2 (persistent shared venv, graph hint instead of grep block, read-only Postgres)

Found by the fresh-session check of 1.6.1: both graph MCP servers timed out on first start after the update.
- **`servers/_shared_venv.py`** (new) + `start-crg.py`, `start-product-graph.py`, `session-start-status.py` — the 1.5 GB venv lived inside the version-keyed plugin cache, so every update rebuilt it, the install outlived the 30 s MCP connect timeout and was killed, leaving a half-built venv (13 MB). The venv now lives in the persistent plugin data dir keyed by the requirements hash, is built once by a detached process, and `servers/venv` is a symlink to it. First start prints "reconnect with /mcp in a few minutes" instead of hanging.
- **`hook-scripts/enforce-mcp-search.py`** — a leading `cd <dir> &&` / `;` is honoured, so `cd <worktree> && grep …` is judged in the worktree (it was judged in the session cwd and denied).
- **`hook-scripts/enforce-mcp-search.py`** — now hints once per session instead of denying (`OMG_GRAPH_GATE=deny` restores blocking). 60 days of logs: 676 denials, 68% followed by a workaround, 42% with no grep on a covered folder. It also no longer returns `permissionDecision: allow`, which auto-approved everything chained after a sanctioned grep.
- **Postgres MCP** — README and `/ticket` now use DBHub in read-only mode (`servers/dbhub-readonly.toml`). The archived `@modelcontextprotocol/server-postgres` ran `COMMIT; CREATE TABLE …` and `ROLLBACK; DELETE …` in a test despite its read-only mode.
- **`tests/test_hooks.py`** — shared-venv linking and cd-into-worktree regressions.

---

# CHANGES — jintech-omg-dev 1.6.0 → 1.6.1 (upstream mattpocock/skills sync, investigator model)

- **`skills/debug`, `skills/ticket`** — code-tracing / suspect-verification investigator calls no longer pass `model="haiku"` (a per-call model beats the agent's `model:`, so the sonnet default set in 1.6.0 was being overridden). Fetch-only calls (JAM, Jira, git, pr) stay haiku.
- **`skills/grill-me`** — "word each question so yes accepts your recommended answer" (upstream grilling, Oct 2026); reads `GLOSSARY.md` (upstream renamed `CONTEXT.md`).
- **`skills/debug`** — domain-context rule reads `GLOSSARY.md`.

---

# CHANGES — jintech-omg-dev 1.5.1 → 1.6.0 (self-releasing grep gate, worktree-safe, self-refreshing graphs)

- **`hook-scripts/record-graph-empty.py`** — empty detector now parses real CRG JSON (`status:not_found`, `results:[]`, "Found 0 node(s)"). Before, no breadcrumb was ever written, so the graph-then-grep release never fired.
- **`hook-scripts/enforce-mcp-search.py`** — a linked git worktree is enforced only if it owns a complete graph (>=500 nodes); the stub graph an incremental `update` creates there no longer gates grep, and the main checkout's graph is never used for a worktree. Registry fallback uses path-boundary matching (`omg_db`/`omg-10668` no longer match `omg`).
- **`hook-scripts/session-start-status.py`** — background (detached, 30-min lock) `crg update --base <build sha>` when HEAD moved since the graph was built; background product-graph rebuild when product.db is >7 days old (worktrees resolve to the main checkout's config). Logs in `~/.agent-os/.cache/refresh-*.log`.
- **`agents/`** — `Grep`/`Glob` removed from tool lists (native macOS/Linux builds ship bfs/ugrep through Bash instead); investigator moved haiku -> sonnet (effort medium, maxTurns 30) and told about the sanctioned graph-then-grep path and worktrees.
- **`servers/product-graph/extract/registry.py`** — a malformed feature YAML is skipped with a warning instead of aborting the whole build (two bad files had frozen product-graph at 92 days old).
- **`tests/test_hooks.py`** — empty-detector and partial-worktree-graph regressions.

---

# CHANGES — jintech-omg-dev 1.5.0 → 1.5.1 (eval-driven trigger fixes, guardrail repo detection)

First `claude plugin eval` run: 7/10, mean Δ +0.50, $1.94. Fixes:
- **`skills/figma-omg`** — description leads with the trigger; `argument-hint` quoted. Eval now fires (Δ +1.00).
- **`skills/prepr`** — description adds "review their branch, diff or changes before raising a PR". Fired on rerun (single run; watch for flakiness).
- **`evals/`** — grill-me case flipped to must-not-fire (`disable-model-invocation: true` by design); `evals/results/` untracked and git-ignored.
- **`hook-scripts/git-guardrails.py`** — resolves the target repo from `cd <dir>` and `git -C <dir>` within the command (it used the session cwd, so pushes to opted-out solo repos were blocked); splits chains on newlines too. 3 tests added.

---

# CHANGES — jintech-omg-dev 1.4.0 → 1.5.0 (learning loop + guardrails)

- **`agents/omg-implementer.md`, `agents/omg-verifier.md`** — `memory: local` (per-agent notes in `<project>/.claude/agent-memory-local/`, git-ignored). Verifier lists `Write` explicitly (tools allowlist can block memory writes, anthropics/claude-code#57507). Investigator left without memory: it would gain full Read/Write and lose its no-file-reads guarantee.
- **`hook-scripts/session-end-capture.py`** (new, SessionEnd) — collects correction-shaped user messages (redacted) into the project memory dir's `_pending-corrections.md`; raw input for the weekly consolidate-memory task, capped at 15/session and 400 lines.
- **`hook-scripts/git-guardrails.py`** (new, PreToolUse Bash) — denies force-push, push/commit on `master`/`main`/`omg-s*` (env `GIT_GUARDRAIL_PROTECTED`; solo repos opted out via `GIT_GUARDRAIL_ALLOW_REPOS`), `reset --hard`, `clean -f`, `branch -D`; runs gitleaks on staged changes before `git commit` when installed.
- **`skills/pr`** — Step 9 learn classifies each correction: fact → memory, skill wording → skill edit + skill-creator + `claude plugin eval`, mechanical rule → `/hookify`; folds in `_pending-corrections.md`.
- **`evals/`** (new) — 10 routing/trigger cases for `claude plugin eval` (8 positive, 2 must-not-fire). Run from a clean clone: `servers/venv/` exceeds the eval scanner's 20k-entry limit.

---

# CHANGES — jintech-omg-dev 1.3.4 → 1.4.0 (Figma pipeline, design verification, feedback hooks)

- **`skills/figma-omg/`** (new) — Figma → OMG procedure: account/seat gate (`whoami`; View seats get 6 calls/month), node-scoped reads, screenshot kept, HTML+SCSS design context, per-variant variables, token mapping to existing SCSS vars via product-graph (never ship Figma var names), client-theme `!important` + Bryntum conflict scan, local assets, `.planning/figma-<TICKET>.md` plan with one question round, `/verify` design spec, per-client `build_sass.sh`. Router intent `figma-implement` (low).
- **`servers/verify/design-check.mjs`** (new) — Tier 2 computed-style check against `<feature>.design.json` (±1px, colour normalisation, first font family, hover states) + element/full-page screenshots beside `figma.png`. No pixel diffing.
- **`servers/verify/snapshot.mjs`** (new) — characterization snapshots: `record`/`compare` GET routes with auth, volatile content normalised; diffs reported as "behaviour changed — intended?".
- **`skills/verify`, `agents/omg-verifier.md`** — when design/snapshot checks run; optional `/goal` loop within the existing attempt cap.
- **`hook-scripts/post-edit-lint.py`** (new, PostToolUse) — in the `omg` podman container: `perl -c` + perlcritic ≥4 for `.pm/.pl/.t`, Template::Parser check for `.tt`; errors fed back via `decision: block`. Container dependency drift (module version mismatch) is ignored.
- **`.lsp.json`** (new) — PerlNavigator LSP, navigation only (compile/critic off; host perl lacks OMG deps). Requires `npm install -g perlnavigator-server`.
- **`skills/implement`** — `.planning/progress-<TICKET>.md` updated per step; resumes from it.
- **`skills/prepr`** — Step 2b blind reviewer (diff + AC only); Step 1f `plpgsql_check` for changed functions (skips when extension missing).
- **`skills/pr`** — Step 9 learn: proposes memory updates from session corrections, writes on confirm.
- **`skills/overnight/`, `tools/overnight.sh`** (new, EMERGING) — bounded unattended loop in a worktree for locale/perlcritic backlog; never pushes; `--dry-run`.

---

# CHANGES — jintech-omg-dev 1.3.3 → 1.3.4 (router noise, tool names, Jira cloudId)

- **`hook-scripts/skill-router.py`** — skips prompts not typed by the user (task notifications, `!` bash echoes, system text). Prompts over 500 chars get a soft hint instead of "MUST invoke", and skip low-confidence matching. Fixes routing on background-agent notifications (7 false routes in one session). 3 regression tests added.
- **Skills + `enforce-mcp-search.py`** — graph tool references now use the plugin namespace `mcp__plugin_jintech-omg-dev_code-review-graph__*`; the standalone `code-review-graph` MCP registration is removed from user config.
- **`skills/ticket`, `skills/pr`** — Jira cloudId pinned to the oliveruk site UUID; the bare string `oliveruk` fails with "Failed to fetch cloud ID".

---

# CHANGES — jintech-omg-dev 1.3.2 → 1.3.3 (sync with mattpocock/skills c55ee46)

Ports upstream improvements from [mattpocock/skills](https://github.com/mattpocock/skills) (HEAD `c55ee46`, 2026-09-18). OMG machinery (Jira MCP, `.planning/grill-<TICKET>.md`, `/ticket` handoff, subagent routing) unchanged.

- **`skills/grill-me/SKILL.md`** — adopts upstream `grilling` frontier-round format: ask every unblocked question in one numbered round with `❓ Q` / `➡️` recommended answers, instead of strictly one at a time. Facts are looked up by haiku subagents without blocking the rest of the round. Reads `CONTEXT.md`/ADRs before round 1. Now `disable-model-invocation: true` (user-invoked via `/grill-me` only), matching upstream and avoiding overlap with the standalone `grilling` skill.
- **`skills/debug/SKILL.md`** — from upstream `diagnosing-bugs`: Redact ground rule for JAM/console/psql/curl output; CONTEXT.md/ADR grep in Step 2a; hypotheses must state a falsifiable prediction; ranked list shown to user before Step 4 verification.

---

# CHANGES — jintech-omg-dev 1.3.1 → 1.3.2 (implement skill — extract reference files)

Reduces `implement/SKILL.md` by 113 lines (503 → 390, −22%) by extracting two large inline
blocks to on-demand reference files:

- **`skills/implement/references/omg-layer-rules.md`** — OMG Perl layer rules (dao/dom/helper/
  controller/i18n). Were inlined unconditionally in every implementer subagent prompt despite
  being redundant — `omg-implementer` agent type has these rules baked into its system prompt.
  Fallback note left in SKILL.md for `general-purpose` agent usage.

- **`skills/implement/references/playwright-spec-template.md`** — Playwright Tier-2 spec JS
  template + selector strategy + YAML registry format. Was loaded unconditionally on every
  `/implement` run. Now loaded only when Step 2c triggers (UI changes present);
  backend-only runs skip it entirely.

Added SKILL_DIR detection to the Step 0 bash block — tries plugin cache first
(`~/.claude/plugins/cache/jintech-claude-marketplace/jintech-omg-dev/*/skills/implement`,
sorted by version, latest wins), falls back to dev repo path — enabling reference file loading
by absolute path from either install location.

---

# CHANGES — jintech-omg-dev 1.2.3 → 1.2.4 (plugin agent namespace fix)

All skills referenced plugin agents as bare `omg-investigator` / `omg-implementer`.
Claude Code's agent registry requires the full `plugin-name:agent-name` form —
bare names caused "agent not found" on every skill invocation, forcing Claude to
self-correct at runtime. All `subagent_type` values and prose references updated
to `jintech-omg-dev:omg-investigator` / `jintech-omg-dev:omg-implementer` across
8 skill files.

---

# CHANGES — jintech-omg-dev 1.2.2 → 1.2.3 (grill-me MCP tool name fix)

### `skills/grill-me/SKILL.md` — plugin-namespaced MCP tool names

Both subagent prompts (architectural orientation + codebase exploration) referenced
bare `mcp__code-review-graph__*` tool names. Since v1.2.1, `omg-investigator` only
exposes `mcp__plugin_jintech-omg-dev_code-review-graph__*` — the bare names were
silently failing with "unknown tool" on every MCP call during a grill-me session.
All 8 occurrences updated to the plugin-namespaced prefix.

---

# CHANGES — jintech-omg-dev 1.2.1 → 1.2.2 (Windows compatibility)

First-ever CI run (the workflow shipped untracked in v1.2.0) exposed two Windows failures:

### `hook-scripts/skill-router.py` — UTF-8 stdout
On Windows, pipe stdout defaults to cp1252, which cannot encode "⚡"; the resulting UnicodeEncodeError hit the fail-open handler and silently disabled all routing. stdout is now reconfigured to UTF-8. `tests/test_skill_router.py` decodes subprocess output as UTF-8 explicitly.

### `hook-scripts/enforce-mcp-search.py` — canonical path comparison
The Bash-branch deny logic regex-matched repo-root spellings against command text. On Windows, git emits forward-slash long paths while tempfile/tools emit backslash and 8.3 short-name (RUNNER~1) variants — the spellings never matched, so directory greps into lib/ were silently allowed. Replaced with canonical comparison (`normcase(realpath(...))`) of individual command tokens; this also subsumes the macOS `/var` → `/private/var` alias hack. Behaviour on Linux/macOS unchanged (all 8 exemption/deny cases re-verified).

### CI
windows-latest restored to the matrix; README support claim updated.

---

# CHANGES — jintech-omg-dev 1.2.0 → 1.2.1 (perlcritic consolidation + audit fixes)

## Perlcritic consolidation (single source of truth: the `/perlcritic` skill in the OMG repo)

### `skills/prepr/references/check-prompts.md` — §1a PHASE 1 rewritten
Replaced the host-binary try-order (`/opt/homebrew/bin/perlcritic` → `perlcritic`, no profile) with the canonical container command: `podman exec omg ... --profile=/var/www/OMG/tools/perl_critic/.perlcriticrc --severity 3 --verbose '%f|%l|%s|%p|%m\n'`. The host binary ran without the project profile, producing a different policy set per machine. Container down now reports `unavailable` instead of silently degrading.

### `skills/pr/SKILL.md` — Perlcritic Check agent rewritten; Step 6 message updated
Same canonical-command replacement. The "fix and re-run" message now directs the user to `/perlcritic` for the interactive fix loop.

## Audit fixes

### `skills/prepr/SKILL.md` — Step 3b antipatterns path (BLOCKER)
`$HOME/.claude/projects/-Users-Shared-Code/memory/antipatterns.md` hardcoded this machine's hashed project key — silently wrote nowhere elsewhere. Now `$HOME/.claude/memory/antipatterns.md` with `mkdir -p`.

### `hook-scripts/enforce-mcp-search.py` — single-file grep exemption
Skill steps (implement Step 2b layer checks, debug Step 2c route greps) instructed greps the hook itself denied. The hook now allows greps scoped to explicit file targets with an extension (`grep -n 'bless' lib/foo/dao/foo_db.pm`, `lib/OMG*.pm`); directory sweeps stay blocked. Block message documents the exception. 4 new tests in `tests/test_hooks.py`.

### `skills/debug/SKILL.md` — Step 2c rewritten
Route-keyword lookup now uses an explicit-file grep (`lib/OMG*.pm`, permitted under the exemption); controller/helper symbol lookup moved to `semantic_search_nodes_tool` instead of a directory-wide Grep the hook would deny.

### `agents/omg-investigator.md` — grep rule clarified
"Grep there is hook-blocked" → directory-wide Grep blocked, explicit single-file greps permitted.

### `skills/ticket/SKILL.md` — plan template extracted
Inline plan template (≈50 lines) moved to `references/plan-template.md`, loaded with one Read before `EnterPlanMode`. File 518 → ~424 lines.

### `agents/omg-investigator.md`, `agents/omg-implementer.md` — duplicate tool names removed
Bare `mcp__code-review-graph__*` entries dropped from `tools:`; plugin-namespaced `mcp__plugin_jintech-omg-dev_code-review-graph__*` set kept (canonical when the plugin is installed). NOTE: sessions that load code-review-graph only via a repo `.mcp.json`/`enabledMcpjsonServers` (bare namespace) will no longer expose graph tools inside these agents — load the server through the plugin instead.

### `docs/superpowers/` — personal home paths scrubbed
`/Users/ahsanzaheer/...` → `~` in the skill-router plan and spec docs. Historical `/Users/Shared/Code/...` references in the same docs left as-is (non-executable implementation records).

## OMG-specific tuning (implement + ticket)

### `skills/implement/SKILL.md` — layer rules expanded; new compliance checks
The OMG LAYER RULES block in the Step 2 implementer prompt now states: dao is the only layer that touches the database (stored functions via `database->prepare('SELECT * FROM <fn>(?, ?)')` + binds — no string-built SQL, no ORM patterns); dom is Moo-based (not Moose/manual bless) with no DB access; controller is route-handlers-only with no business logic and no `database->` calls; plus a Locale::Wolowitz i18n rule (`<% l('key') %>` in TT, JS translation helper, key added to all 7 `locale/default/*.json`). Step 2b gains two checks: `use Moo` in dom files (WARNING if missing) and `database->` in any non-dao .pm (BLOCKER).

### `skills/ticket/SKILL.md` + `references/plan-template.md` — layer-aware plans, locale DoD
Step 4 synthesis now requires splitting steps along the 4-layer convention and forbids vague "update the database" steps (must name the stored function, the dao caller, and the dbscripts deploy + rollback pair). Plan template's Definition of Done gains a conditional locale-coverage checkbox for user-facing string changes.

### Housekeeping
`chmod +x hook-scripts/*.py` (consistency with skill-router/enforce-skill-usage); version bump to 1.2.1.

---

# CHANGES — jintech-omg-dev 1.1.0 → 1.2.0 (improved-plugin)

Every change made during the plugin audit, grouped by file, with the reason. Anything not listed below is unchanged from the original.

---

## Critical fixes (correctness / contract violations)

### `hooks/hooks.json` — rewritten
1. **Registered the `skill-router` UserPromptSubmit hook.** The router script shipped in `hook-scripts/` and had tests, but was never registered in the plugin's hooks.json — it only worked on machines where someone had wired it up out-of-band in user settings. The plugin was not self-contained.
2. **Registered `enforce-skill-usage` (PreToolUse, Bash matcher).** Previously it lived only in the root `settings.json` with a **hardcoded absolute path** (`/Users/Shared/Code/jintech-omg-dev/...`) — broken on every machine except the author's, and never loaded anyway because Claude Code does not read a plugin-root `settings.json`.
3. **Replaced `sh -c '[ -f ... ] && python3 ... || exit 0'` wrappers with a Python dispatcher** (`hook-scripts/run-hook.py`). `sh` does not exist on Windows, directly contradicting the README's "Supports macOS and Windows" claim. The dispatcher preserves the fail-open guarantee (missing/broken script → exit 0, never blocks tools) using only Python, which is already a hard prerequisite.
4. **Widened PostToolUse matcher** from `Edit|Write` to `Edit|Write|MultiEdit|NotebookEdit` so graph updates fire for all file-mutating tools.
5. **SessionStart matcher** changed from `""` to `startup|resume` — no need to re-print graph status after `/clear`.
6. **Added explicit `timeout` values to every hook** (router 5s, PreToolUse 5–10s, PostToolUse 60s).

### `hook-scripts/run-hook.py` — new file
Cross-platform fail-open dispatcher (see above). Passes stdin/stdout/exit codes through unchanged so each target script's hook contract is preserved.

### `hook-scripts/enforce-mcp-search.py` — rewritten
1. **Fixed the PreToolUse output contract.** The original printed its block message to **stdout** and exited 2 — but for exit 2, Claude Code feeds **stderr** (not stdout) back to Claude, so the carefully written MCP-redirect instructions never reached the model. Replaced with the official JSON decision format: `{"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": ...}}` on stdout + exit 0.
2. **Fixed a false-positive class.** The old Bash regex `grep.+[/\\](lib|public[/\\]javascripts|t)([/\\]|$)` blocked *any* grep touching *any* `lib/` path — e.g. `grep foo /usr/lib/python3` was blocked. The check is now anchored to the active repo root (verified by smoke test).
3. **Parse stdin before subprocess work.** The original ran `git rev-parse` (and potentially the CRG `repos` subprocess) on *every* Grep/Bash call before knowing whether the call was even grep-shaped. Now non-matching calls exit in microseconds — this hook fires on every Bash call in a session, so latency matters.
4. **Uses `cwd` from the hook input** (official field) instead of `os.getcwd()`, which can differ from the session's working directory.

### `hook-scripts/enforce-skill-usage.py` — rewritten
Same stdout/exit-2 contract fix as above → official JSON deny format. Logic unchanged.

### `.claude-plugin/plugin.json` — fixed
1. **Removed `"CRG_DB_PATH": "${PROJECT_ROOT}/..."`.** `${PROJECT_ROOT}` is not a variable Claude Code expands (only `${CLAUDE_PLUGIN_ROOT}` and `${CLAUDE_PROJECT_DIR}` exist), so the env var was set to a literal junk path. Harmless only because `start-crg.py`'s own docstring says the server is multi-repo and ignores a fixed DB path — so the correct fix is deletion, not substitution.
2. Added `homepage` and `license` fields; bumped version to 1.2.0.

### Stale Atlassian MCP tool names — fixed everywhere
`mcp__claude_ai_Atlassian__*` (13 occurrences across `skills/ticket`, `skills/pr`, `procedures/inline/ticket-status.md`, `ticket-comment.md`, `ticket-transition.md`, and `settings.json`) renamed to the current `mcp__plugin_atlassian_atlassian__*` prefix used by the installed Atlassian plugin. With the old names, every ticket fetch/comment/transition step would fail tool resolution and burn a retry round in a Haiku subagent.

### `skill-routing-manifest.json` — fixed paths + over-trigger
1. **Inline procedure paths** changed from `~/.claude/procedures/inline/*.md` (a location the plugin never installs to — every inline route silently no-opped on a fresh install) to `${CLAUDE_PLUGIN_ROOT}/procedures/inline/*.md`, resolved by the router (user-absolute paths still honoured as overrides).
2. **`ticket-id-direct` demoted from high → low confidence.** Any prompt *mentioning* an OMGXI id ("review my notes on OMGXI-12") force-routed to a full ticket investigation. As low confidence it now hedges ("possible match — verify") instead of mandating.
3. **`prepr` patterns tightened.** `\bpre.?pr\b` matched any *mention* of the word — including "evaluate the prepr skill", which misrouted the very audit request that produced this report. Now requires the prompt to start with `prepr`, use an imperative ("run/do/start pre-pr"), or name "pre-pr checks/audit/review".

### `hook-scripts/skill-router.py` — inline path resolution
Added `resolve_inline_file()`: expands `${CLAUDE_PLUGIN_ROOT}`, then `~`, then falls back to plugin-root-relative — matching the manifest fix above. Everything else (timeout watchdog, fail-open, logging, slash interception) unchanged.

---

## Robustness / error-handling fixes

### `servers/start-crg.py` — rewritten
1. **Install failures no longer crash with a raw traceback.** `subprocess.run(..., check=True)` exceptions are caught; the user gets an actionable stderr message with the exact manual commands, and a half-built venv is removed so the next start retries cleanly. Added an explicit Python ≥3.12 pre-check with a clear message (previously surfaced as an opaque pip resolution error).
2. **Windows serve fix:** `os.execv` on Windows spawns a child and returns in the parent, severing the MCP stdio pipes — the server would die immediately. Now: `subprocess.run` (blocking) on win32, `execv` on POSIX.
3. **`python -m pip`** instead of a hardcoded `pip`/`pip.exe` binary path (pip shim not guaranteed to exist in all venv configurations).
4. **`embed.log` capped at 5 MB** with one-generation rotation (previously unbounded append forever).
5. Windows-correct detached spawn flags for the background embed process (`DETACHED_PROCESS` instead of POSIX-only `start_new_session`).

### `hook-scripts/post-edit-update.py` — rewritten
1. **Reads the hook input** (previously ignored stdin entirely) and **skips non-source files** — the original ran a full `code-review-graph update` subprocess after every `.md`/`.json`/plan-file edit.
2. Repo root derived from the **edited file's directory**, falling back to the input's `cwd` — edits made from a parent directory now update the right repo.
3. Subprocess timeout raised 30s → 50s, within the new 60s hook timeout.

### `hook-scripts/session-start-status.py` — updated
1. Consumes the hook's stdin JSON and uses its `cwd` field.
2. Fixed the not-found message: it recommended `/plugin reinit jintech-omg-dev`, **a command that does not exist**. Now explains the server self-installs on first MCP start and points at `/plugin` → reinstall.

### `tests/test_skill_router.py` — fixed
1. **`PLUGIN_ROOT` no longer hardcoded** to the author's checkout path — derived from the test file's location (overridable via `PLUGIN_ROOT_OVERRIDE`).
2. **Fixed a pre-existing red test:** `test_slash_prefix` asserted empty output for `/ticket OMGXI-1234`, but the script's Stage 0.5 (added later) intentionally emits a routing instruction for known slash commands — the shipped suite failed against the shipped script. Split into `test_slash_prefix_known_command_routes` (asserts routing + ARGUMENTS passthrough) and `test_slash_prefix_unknown_command_silent`.
3. Full suite verified green against the improved plugin: **14/14 pass** (original: 11/13).

---

## Security fixes

### Bitbucket credentials out of process argv
`curl -u "$BITBUCKET_USER:$BITBUCKET_TOKEN"` exposes the token to any local process via `ps` for the duration of the call. All 7 call sites (`skills/pr/SKILL.md` ×4, `procedures/inline/pr-address-comments.md` ×2, `pr-fetch-comments.md` ×2) now pipe a curl config stanza via stdin:
```bash
printf 'user = "%s:%s"\n' "$BITBUCKET_USER" "$BITBUCKET_TOKEN" | curl -s -K - ...
```
`printf` is a shell builtin, so the credentials never appear in a process list. The `/pr` skill's Auth ground rule was updated to state this as the requirement. README gained a note on minimal app-password scoping.

---

## Schema-compliance / standards fixes

### `settings.json` — converted to documented template
Claude Code does not load a `settings.json` shipped at a plugin root, so the original's hook registration (hardcoded path) and permissions silently did nothing. The hook moved to `hooks/hooks.json` (see above); the file is now an explicitly labelled **permissions template** with a `_comment` telling users to copy the allow-list into their project's `.claude/settings.json`. Allow-list updated: stale `mcp__claude_ai_Atlassian__*` entries replaced, and `mcp__plugin_jintech-omg-dev_code-review-graph__*` variants added (the prefix the tools get when served via the plugin).

### Skills — frontmatter cleanup (all 6)
Removed the nonstandard `trigger: /x` frontmatter key (not part of the SKILL.md schema; the slash command comes from the skill/command name itself). `name` and `description` retained — both already compliant (dir-matching names, third-person descriptions with trigger conditions).

### Commands — argument handling added (all 4)
- `resume-session.md`: `argument-hint` + explicit `$ARGUMENTS` reference (it documented argument forms but never consumed `$ARGUMENTS`).
- `save-session.md`: `argument-hint` + dynamic `!`date +%Y-%m-%d`` injection so the dated filename uses the real date instead of a guessed one.
- `embed-graph.md`: `argument-hint` + `allowed-tools` allow-list (both MCP name variants + the git detection commands).
- `learn.md`: `argument-hint` + `disable-model-invocation: true` (pattern extraction should be a deliberate user action, not something the model self-triggers).

---

## Portability fixes (macOS + Windows)

1. **Repo-detection fallback loops** in `skills/ticket`, `skills/debug`, `skills/grill-me`, and `commands/embed-graph.md` now include `/c/Code/*` (Git Bash) candidates alongside `/Users/Shared/Code/*`.
2. `skills/pr` `/tmp` payload guidance gained a Windows note (Git Bash maps `/tmp`; fallback to `<REPO_ROOT>/.planning/` if not).
3. `sh -c` removal and `os.execv` fix above are also portability fixes.

---

## Documentation fixes

### `README.md`
1. New **Hooks** section: all five hooks, their events, fail-open guarantee, router kill switch (`CLAUDE_SKILL_ROUTER_DISABLED=1`), manifest override paths, and `\`-prefix bypass. The router — the plugin's most user-visible behaviour — was previously undocumented.
2. "What's included" hooks row corrected (was missing `skill-router` and `enforce-skill-usage`).
3. Security note for token scoping (above).
4. Permissions-template note explaining what `settings.json` is and is not.
5. Removed both references to the nonexistent `/plugin reinit` command (also in `commands/embed-graph.md`).

### `WORKFLOW.md`
Persistence map claimed `session-log.md` is "auto-written by Stop hook" — **no Stop hook exists anywhere in the plugin**. Replaced with the real artifact: `~/.claude/session-data/` files written by `/save-session` / read by `/resume-session`.

### `CLAUDE.md`
Added an **Active Hooks** table so the model knows how to respond to each hook's output — including explicit guidance that a router instruction is a strong hint, not a mandate, when the matched skill clearly doesn't fit (the failure mode observed during this audit).

### `.gitignore`
Added `servers/embed.log.1` (new rotation artifact).

---

## Verified
- `python3 -m py_compile` clean on all hook scripts, server scripts, and tests.
- All JSON files validate.
- Router test suite: 14/14 green.
- Smoke tests: `enforce-skill-usage` denies `gh pr create` with valid JSON decision; `enforce-mcp-search` denies grep in `omg/lib` and **allows** `grep foo /usr/lib/python3` (original blocked it); dispatcher exits 0 on malformed stdin and missing target script.

---

# Round 2 — architectural improvements

## Custom agents (`agents/` — new)
- **`agents/omg-investigator.md`** — read-only locator agent (haiku). Tool list contains **no Read/Edit/Write** — the "no file reads in subagents / locations not contents" discipline, previously repeated as HARD RULES prose in every subagent prompt, is now enforced by tool permissions. Includes both `mcp__code-review-graph__*` and `mcp__plugin_jintech-omg-dev_code-review-graph__*` tool-name variants plus Grep/Glob/Bash/ToolSearch/WebFetch/WebSearch. MCP-first policy, budgets, "absent by design" rule, and a default output schema baked into its system prompt.
- **`agents/omg-implementer.md`** — single-step executor (sonnet). OMG layer rules table, grep-first edit procedure, Chesterton's Fence, and the red-green TDD loop live in the agent's system prompt instead of being re-pasted into every `/implement` step prompt.
- **Skills rewired:** all codebase/lint/psql subagents (`subagent_type="Explore"`) → `omg-investigator` (ticket ×4, debug ×3, grill-me ×2, prepr ×7, pr ×2, implement ×2); all edit subagents (`general-purpose`) → `omg-implementer` (implement Step 2, prepr Step 3c). Jira/JAM/Confluence fetch agents **stay on `Explore`** — they need Atlassian/Jam MCP tools the investigator deliberately lacks. A fallback note under each skill's Model Usage section covers installs with plugin agents disabled.

## Bitbucket pagination (real truncation bug)
`procedures/inline/pr-fetch-comments.md` and `pr-address-comments.md` rewritten: the comments endpoint defaults to `pagelen=10`, so PRs with 11+ comments silently dropped the rest. Now a single Python (urllib) block requests `pagelen=100` **and follows `next` links** until exhausted. Side benefit: credentials move from curl argv to an Authorization header built inside Python from env vars — never visible in the process list at all.

## CI + hook test coverage
- **`.github/workflows/ci.yml`** — matrix (ubuntu/windows × Python 3.12/3.14): compileall, JSON validation, plugin-manifest field check, full unittest run. Windows leg creates a `python3` shim, matching the plugin's documented prerequisite.
- **`tests/test_hooks.py`** — 11 new tests covering the dispatcher (missing script fails open), `enforce-skill-usage` (deny JSON contract for `gh pr create`, allow, malformed stdin), and `enforce-mcp-search` (deny in covered dirs of a fixture git repo with graph.db, `views/` exemption, no-graph repos allowed, and a regression test for the `/usr/lib` false positive).
- **Bug found by the new tests:** repo-anchored matching in `enforce-mcp-search.py` broke under macOS path aliasing (`/var` vs `/private/var` — git returns the resolved root, tool input uses the alias). Fixed with realpath normalisation for Grep paths and root-spelling variants for Bash command matching. Suite: **25/25 green**.

## Antipatterns log hygiene (`skills/prepr/SKILL.md` Step 3b)
Appends are now deduplicated (`grep -qF` guard — re-running /prepr on the same blocker no longer duplicates the entry; branch dropped from the entry key so the same issue found on two branches dedupes too) and the file is capped at ~400 entries, keeping the newest.

---

# Round 3 — remaining audit items

## Progressive disclosure (official skill-authoring guidance: lean SKILL.md, on-demand references)
Conditional sections moved verbatim into per-skill `references/` files, loaded with one Read only when their condition fires:
- `skills/ticket/` 634 → **518 lines**; `references/conditional-steps.md` holds Step 2a (Confluence), 2b (JAM), 2c retry, 2c-db — none load for the common no-URL, no-DB, high-confidence ticket.
- `skills/prepr/` 560+ → **318 lines**; `references/check-prompts.md` holds all five 1a–1e check templates; SKILL.md keeps a bucket→§ table and spawns only non-empty buckets.
- `skills/pr/` 518+ → **448 lines**; `references/update-existing-pr.md` holds the PR_EXISTS=yes branch (rebase check, force-with-lease, description PUT).
All SKILL.md files now under 520 lines; pointer text states exactly when to Read each reference.

## Workspace/environment extraction — one place to relocate
- `OMG_WORKSPACE_ROOT` (default `/Users/Shared/Code`) now drives every repo-detection fallback loop (ticket, debug, grill-me, embed-graph) — replaced the duplicated macOS + `/c/Code` hardcoded lists.
- `OMG_BITBUCKET_WORKSPACE` (default `zlalani`) now drives every Bitbucket URL: `/pr` sets `BB_WORKSPACE` once in Step 1; both comment procedures read it via `os.environ`. The literal `zlalani` survives only as the documented default.
- README gained an "Optional environment overrides" section; CLAUDE.md instructs never to hardcode either value again.

## Atlassian tool-name resilience
TOOL DISCOVERY notes added to every Jira/Confluence call site (ticket Step 1 + 2a, pr ticket fetch, ticket-status/comment/transition procedures): if the named tool is unknown, discover the install's actual prefix via `ToolSearch(query="+jira <tool>")` instead of failing — the `mcp__plugin_atlassian_atlassian__` names are now documented defaults, not hard dependencies.

## Router feedback loop — `commands/router-stats.md` (new)
Parses `~/.claude/logs/intent-router-*.jsonl`: total matches, per-intent counts, action-type breakdown over N days (arg, default 30); flags interpretation guidance (loose patterns, dead patterns, menu collisions). Prunes log files older than 30 days — the log dir previously grew forever with no consumer.

## Docs
- README: Windows `python3` troubleshooting now gives the actual shim command (python.org builds ship no `python3.exe`); commands row includes `/router-stats`; design note added on regex-router limits and the long-term direction (prefer skill-description triggers; router for inline procedures only).

---

## Not changed (deliberately)
- Skill body logic/prose for all 6 skills (orchestration design is strong; only tool names, frontmatter, auth, and paths were touched).
- `docs/superpowers/` design artifacts (historical records).
- `servers/_run_embed.py`, `requirements.txt` (correct as-is).
- `tests/router-fixtures.jsonl` (all fixtures still pass against the tightened manifest).
