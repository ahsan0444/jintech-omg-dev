---
name: verify
description: Autonomous tiered verification of a code change against the OMG testing runbook — restart, readiness, auth, render/behaviour — judged by assertions, never impression. Reports done ONLY on passing evidence (Definition of Done). Slots between /implement and /prepr; also standalone. Use after implementing a change, when asked to verify a fix works, or to confirm UI behaviour before a PR.
---

# /verify [feature]

Proves a change actually does what it should — or reports NOT done with evidence. Assertions
are the source of truth. Never a green status on unverified work.

This is the AUTONOMOUS verifier (scripted, headless, assertion-based). For interactive FE
exploration / visual debugging use the Claude Code Chrome extension in a SEPARATE session —
it is NOT a substitute for this skill (it declares success by glancing; that is the exact
false-completion failure this skill exists to prevent).

## 0. Resolve context (no re-pasting — pull from the graph + registry)
- repo = active repo (git root mapped in `~/.agent-os/config.yml`). data_dir = `~/.agent-os/<repo>`.
- affected routes = `mcp__plugin_jintech-omg-dev_omg-graph__impact(base="<base>", repo_root="<repo>")`: lists every route the diff reaches, also through helpers and database functions. Exercise the nearest ones, not only the route named in the ticket.
- feature = arg, or infer from those routes via product-graph (`pg_route` → `tests_route` → feature).
- Load: `pg_feature(feature)`, `pg_selectors(feature)`, registry `env`/`auth.yml`/`features/<feature>.yml`, RUNBOOK (`servers/verify/RUNBOOK.md`). These give test URL, selectors, acceptance, restart cmd, readiness contract.

## 1. Classify the change (decides tier — never browse when curl suffices)
`git diff --name-only <base>...HEAD` (base = merge-base with the destination branch).
- **Backend-only** (.pm/.pl/.sql, and NO `.tt`/`.scss`/`.js` and not a UI-facing route via `pg_route`) → **Tier 1 only**.
- **Touches `.tt`/`.scss`/`.js`, OR a route file (`OMG*.pm`) feeding a UI route** (`impact` maps changed code → affected routes) → **Tier 1 then Tier 2**.
- Unsure → Tier 1+2 (bias to proof).
- **Add-ons** (independent of the above, decided here, passed to the agent):
  - **design** — `<data_dir>/.verify/design/<feature>.design.json` exists (written by the figma-omg skill) → run design check (Tier 2).
  - **snapshot** — diff touches `.pm`/`.tt`/`OMG*.pm` AND the affected GET routes are identifiable (`impact`, `pg_route`, feature YAML) → run characterization snapshots (Tier 1).

## 2. Run via the omg-verifier agent (isolated — diagnosis/self-fix churn stays out of main context)
Before dispatch, if Tier 2: record sha256 of the feature's spec file → **SPEC-TAMPER GUARD**.
Spawn `Agent(subagent_type="jintech-omg-dev:omg-verifier", model="sonnet", ...)` with repo/feature/tier/base/data_dir + resolved context. It runs the harness (restart → tier1 → auth → run-spec), judges by the result file, and on behavioral failure self-fixes (impl only, max 2). It returns the STATUS schema.

**Snapshot baseline (orchestrator owns git, the script only fetches).** Before dispatch, if the
snapshot add-on applies: `git stash -u` (or check out the base) → restart if `.pm` changed →
`node snapshot.mjs record --repo <r> --routes <list> --label base --feature <f>` → `git stash pop`
→ restart. Stash-pop failure → STOP, alert, do not continue. Include the design spec path and
the snapshot label in the agent prompt; the agent runs `design-check.mjs` and `snapshot.mjs compare`.

After the agent returns, if Tier 2: re-hash the spec file. **If it changed → REJECT the run** ("spec modified during self-fix"), treat as FAIL, alert. This makes "self-fix never edits the test" mechanical, not prompt-trust.

## 3. Definition of Done — decision tree (the trust core)
```
STATUS == PASS and the assertion exercises THE CHANGE?
 └─ yes → DONE. Report PASS + result.json + screenshot path.
NOT_PROVEN (app up, no assertion covers the change)
 └─ NOT DONE. State the missing assertion. Do not report success.
FAIL_INFRA (no compile / container not Up / port dead)
 └─ revert verify-session edits to last-known-good (git stash the working changes) so the
    env is never left broken → ALERT (assertion + what + that it was reverted).
FAIL_BEHAVIORAL (app up, assertion failed after 2 self-fix attempts)
 └─ leave server up + edits INTACT for inspection → ALERT (failing assertion + screenshot
    + observed vs expected). Never silent. Never done.
AUTH (storageState expired/missing)
 └─ STOP → ALERT "re-capture auth: node servers/verify/capture-auth.mjs --repo <repo>".
```
Add-ons:
- **Design** (`<feature>.design.result.json`): any property mismatch = FAIL_BEHAVIORAL (self-fix
  eligible; the design.json is a spec — same tamper guard, hash it too). Report per-property
  expected/actual + `full.png`/`el-<n>.png`; if `figma.png` is present, point the user at it for
  side-by-side review (no pixel diffing).
- **Snapshot** (`<feature>.snapshot.result.json`): a diff is NOT an auto-fail. Report each changed
  route (+/- counts, first diff lines) as **"behaviour changed — intended?"**. If the ticket intends
  that change it is expected evidence; if not, treat as FAIL_BEHAVIORAL. Never self-fix a snapshot
  diff without the user confirming it is unintended.

Rules: alert BEFORE any revert; behavioral→leave intact, infra→revert; a self-fix edits
implementation only; "app loaded" is never "done".

## 3b. /goal loop (optional) — EMERGING
For multi-attempt verification the orchestrator MAY run Claude Code's `/goal` with the condition
`all tiered assertions in <feature>.result.json pass` (plus `.design`/`.snapshot` results when those
add-ons ran). It does not lift the cap: max **2** self-fix attempts total, the spec-tamper guard
and every §3 rule still apply; on hitting the cap, stop the goal and report the §3 status.

## 4. Alert
Terminal summary + `PushNotification` (load via ToolSearch): `VERIFY <STATUS> <feature> — <assertion> — <screenshot>`. Compact; the full page never enters context.

## 5. Write-back (discovery → proposal, never auto-trust)
Facts confirmed live during the run (a real selector, the working test URL/campaign id, a flow
step) → write to `<data_dir>/registry/.pending/<feature>.yml` and tell the user to review/merge.
Never edit the committed (trusted) registry directly.

## 6. End
Report STATUS + evidence paths. On DONE you may hand to /prepr. Say: "Done — start a fresh session for the next phase."
