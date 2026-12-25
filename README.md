# jintech-omg-dev

[![CI](https://github.com/ahsan0444/jintech-omg-dev/actions/workflows/ci.yml/badge.svg)](https://github.com/ahsan0444/jintech-omg-dev/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ahsan0444/jintech-omg-dev)](https://github.com/ahsan0444/jintech-omg-dev/releases)

Claude Code plugin for Jintech OMG development. Bundles the full SDLC skill pipeline, the omg-graph MCP server, an autonomous verify trust core (product-graph + scripted assertion-based testing), and enforcement hooks into a single installable unit.

**Supports macOS, Linux, and Windows** (CI-tested on ubuntu and windows).

---

## What's included

| Component | What it does |
|---|---|
| `/ticket` | Investigates a Jira ticket via subagents, produces a Plan Mode proposal |
| `/implement` | Executes an approved plan via subagents with TDD and layer compliance |
| `/verify` | **Autonomous trust core** — proves a change does what it should (or reports NOT done with evidence). Tiered (cheap curl-first → scripted headless Playwright), assertion-based, never a green status on unverified work. See [Agent OS](#agent-os) below. |
| `/prepr` | Pre-PR audit: Perl::Critic, OMG layer conventions, TT/JS/SQL/SCSS |
| `/pr` | Creates a Bitbucket draft PR, posts PR link back to Jira |
| `/grill-me` | Stress-tests a design/plan before /ticket runs |
| `/debug` | Root cause analysis — traces, ranks hypotheses, routes to /implement or /ticket |
| `/agent-os-setup` | One-time per-machine bootstrap for the verify workflow (data home, registry, Playwright harness, auth capture). Cross-platform, idempotent. |
| `omg-graph` MCP | Code graph of Perl, JavaScript, templates, routes and database functions — 5 tools, always current |
| `product-graph` MCP | Semantic graph of product **behaviour** — routes, Template Toolkit inventory/includes, SCSS design tokens, registered features. Tools: `pg_feature`, `pg_selectors`, `pg_route`, `pg_design_tokens`, `pg_query`. Complements (does not duplicate) omg-graph. |
| Hooks | `skill-router` (UserPromptSubmit), `graph-hint` + `enforce-skill-usage` + `product-graph-refresh` (PreToolUse), `post-edit-lint` (PostToolUse), `session-start-status` (SessionStart) — all registered automatically via `hooks/hooks.json` |
| Commands | `/learn`, `/save-session`, `/resume-session`, `/router-stats` |
| Routing manifest | `skill-routing-manifest.json` — regex intents → skills/inline procedures (see Hooks below) |
| Agents | `omg-investigator` (read-only locator — no Read/Edit/Write tools, MCP-graph-first), `omg-implementer` (single-step executor — OMG layer rules + TDD baked in), and `omg-verifier` (isolated /verify executor — runs the harness, judges by assertions, bounded impl-only self-fix). Skills spawn these instead of generic `Explore`/`general-purpose`, turning "no file reads in subagents" from a prompt rule into a tool permission. |

---

## Prerequisites

| Requirement | macOS | Windows |
|---|---|---|
| Claude Code (latest stable) | ✅ | ✅ |
| Python 3.12+ (3.14 recommended) | ✅ | ✅ — install from [python.org](https://www.python.org/downloads/) or Microsoft Store; ensure `python3` is on PATH. **the servers requires Python 3.12 minimum** — Python 3.9 will fail at install. |
| Git | ✅ | ✅ — [Git for Windows](https://git-scm.com/download/win) (includes Git Bash) |
| Perl + Perl::Critic | ✅ | ✅ — [Strawberry Perl](https://strawberryperl.com/) recommended |
| Bitbucket credentials | ✅ | ✅ |
| Jira/Atlassian MCP | ✅ | ✅ |

> **Windows note:** All hook scripts and the CRG server are written in Python — no bash required. `python3` must be on your PATH (verify with `python3 --version` in a terminal).

---

## Installation

### 1. Add the Jintech plugin marketplace

```
/plugin marketplace add https://github.com/ahsan0444/claude-marketplace
```

### 2. Install this plugin

```
/plugin install jintech-omg-dev
```

This will:
- Copy skills and commands into your Claude Code installation
- Register the `omg-graph` MCP server (works at once; search by meaning installs in the background)
- Wire up the lifecycle hooks

### 3. Set required environment variables

#### macOS / Linux — add to `~/.zshrc` or `~/.bashrc`

```bash
export BITBUCKET_USER="your-bitbucket-username"
export BITBUCKET_TOKEN="your-bitbucket-app-password"
```

Then run `source ~/.zshrc`.

> **Security:** Use a Bitbucket **app password scoped to Pull Requests read/write only** — never your account password. The plugin's curl calls pass credentials via stdin (`curl -K -`), so the token never appears in the process list. Rotate the token if a session transcript is ever shared.

#### Windows — add to your PowerShell profile (`$PROFILE`) or System Environment Variables

```powershell
$env:BITBUCKET_USER = "your-bitbucket-username"
$env:BITBUCKET_TOKEN = "your-bitbucket-app-password"
```

To persist across sessions, set them as **System Environment Variables**:
> Start → "Edit the system environment variables" → Environment Variables → New

#### Optional environment overrides (all platforms)

Defaults match the standard Jintech setup — set these only if your machine differs. This is the **single place** to relocate the workspace; no skill files need editing.

```bash
export OMG_WORKSPACE_ROOT="/Users/Shared/Code"   # parent dir of omg/omg_db/omg_ice checkouts (Windows Git Bash: /c/Code)
export OMG_BITBUCKET_WORKSPACE="zlalani"         # Bitbucket Cloud workspace slug
export CLAUDE_SKILL_ROUTER_DISABLED=1            # kill switch for prompt routing (unset = enabled)
```

### 4. Code graph

Nothing to do. `omg-graph` reads your checkout the first time it is asked something (about 10 seconds) and keeps up by itself.

---

## Usage

Skills are invoked by short name within an active OMG project session:

```
/grill-me OMGXI-1234     # optional pre-investigation alignment
/ticket OMGXI-1234        # investigate + produce approved plan
/implement                # execute the approved plan
/verify <feature>         # autonomously prove the change works (assertion-based)
/prepr                    # pre-PR audit
/prepr fix                # audit + auto-fix warnings
/pr                       # create Bitbucket draft PR
/debug OMGXI-1234         # root cause analysis
/agent-os-setup           # one-time per-machine setup for /verify
```

Or with the fully-qualified plugin namespace from any directory:

```
/jintech-omg-dev:ticket OMGXI-1234
```

---

## Pipeline

```
/grill-me (optional, Session 1)
    ↓  saves .planning/grill-TICKET.md
/ticket (Session 2)
    ↓  saves .planning/approved-plan-TICKET.md
/implement (Session 3)
    ↓  deletes approved-plan after completion
/verify (Session 3b)
    ↓  STATUS: PASS — assertion exercises the change
/prepr (Session 4)
    ↓  no blockers
/pr (Session 5)
```

Each skill is a fresh session. See [WORKFLOW.md](WORKFLOW.md) for full architecture diagrams.

---

## omg-graph

| Tool | Answers |
|---|---|
| `search` | Where is the code for this? Names, plain words or a description |
| `function` | Everything about one function, template or database function: callers, what it calls, database functions, routes, tests |
| `trace` | A route or URL from page to database, or a database function up to its routes |
| `file` | Outline of a file with line ranges and caller counts |
| `impact` | What the current changes, or changes since a ref, can affect |

It reads every tracked or new file that changed since the last question, so there is no build, schedule or hook. Data is in `~/.agent-os/.cache/omg-graph/`, one small database per checkout; delete the folder to start again. The database repo is found through `db_repo_root` in `~/.agent-os/config.yml`, or as a sibling named `<repo>_db`.

Search by meaning uses a 23 MB model that runs locally. It installs in the background on first start; until then search matches words.

From a terminal: `python3 servers/omg_graph_server.py <repo> function <module::function>`

Links are found by reading names, not by running code. A call through a variable (`$obj->$method`, `$class->new`) is not linked, and a name that fits several places is listed as a possible caller.

`servers/graph_check.py <repo>` compares the graph with an independent scan of the Perl source.

---

## Agent OS

Two layers on top of the SDLC pipeline:

1. **Product-knowledge graph** (`product-graph` MCP) — what the product *does* and *looks like*: routes (`OMG*.pm`), Template Toolkit inventory/includes, SCSS design tokens, and a hand-editable **registry** of features. Complements `omg-graph` (code structure); never duplicates it.
2. **Autonomous verify trust core** (`/verify` + `omg-verifier`) — tiered, assertion-based, never false-done:
   - **Tier 1** (always, cheap): dev-server restart + readiness probe + `curl` endpoint asserts. Backend-only changes stop here.
   - **Tier 2** (when the diff touches `.tt`/`.scss`/`.js` or a UI route): a **scripted headless Playwright** spec (selectors/URL pulled from the graph + registry). Result = exit code + a tiny result file; the page never enters the model's context. Specs persist as regression tests.
   - **Definition of Done**: a passing assertion that exercises THE CHANGE — not "app loaded". On failure: behavioral → leave server up + edits intact + alert; infrastructural → revert to last-known-good + alert. Self-fix is implementation-only (a spec-tamper guard rejects any run that modified the test).

**The plugin ships the engine** (MCP server, skill, agent, harness under `servers/`). **Per-product data** (registry, auth, specs) lives outside any production repo in a data home at `~/.agent-os/`.

### Setup

Run once per machine:

```
/agent-os-setup
```

This scaffolds the data home, builds the product graph, installs the Playwright harness, and walks you through capturing an authenticated session. The data-home scaffold + a full step-by-step setup guide live in a separate repo — see **[jintech-agent-os](https://github.com/ahsan0444/jintech-agent-os)** — which you clone to `~/.agent-os` and fill with your environment's (non-secret) registry facts. Secrets (`.env.local`, captured auth state) are gitignored and never committed.

**The exact files you edit and commands you run are spelled out in that repo's README + `docs/`** (a "Manual configuration" checklist — nothing is left implicit, with macOS/Linux **and** Windows commands). In short:

1. Clone the data home:
   - macOS/Linux: `git clone …/jintech-agent-os ~/.agent-os`
   - Windows (PS): `git clone …/jintech-agent-os $HOME\.agent-os`
2. Copy + edit `config.yml` → set `repo_root` (and `db_repo_root`):
   - macOS/Linux: `cp config.yml.example config.yml`
   - Windows (PS): `Copy-Item config.yml.example config.yml`
3. Edit `<data-home>/<repo>/registry/env` for your environment (`BASE_URL`, `RESTART_CMD`, `RESTART_CMD_FALLBACK` compose path, `APP_CONTAINER`, `HEALTH_URL`). Defaults target the Jintech `britvic` sandbox.
4. `/agent-os-setup` (installs harness deps + browsers, builds the product graph) — same on all platforms.
5. Capture SSO once:
   - macOS/Linux: `node "$CLAUDE_PLUGIN_ROOT/servers/verify/capture-auth.mjs" --repo <repo>`
   - Windows (PS): `node "$env:CLAUDE_PLUGIN_ROOT\servers\verify\capture-auth.mjs" --repo <repo>`

Prereqs: Node 18+, the dev app running locally, access to your environment's host. **No manual `npm install` after plugin updates** — the verify harness self-heals (`ensureDeps()` runs `npm ci` automatically if its `node_modules` is missing on a freshly-cloned cache).

---

## Companion plugins, MCP servers & tools

The plugin works on its own, but the full workflow expects a few companions. Commands below
are copy-paste. The **official Anthropic marketplace is auto-installed** in Claude Code, so
its plugins install by name (`<plugin>@claude-plugins-official`) with no `marketplace add`.

### Required

```bash
# 1. This plugin (its own marketplace)
/plugin marketplace add https://github.com/ahsan0444/claude-marketplace
/plugin install jintech-omg-dev

# 2. Atlassian — Jira reads for /ticket, /pr, and the issue-tracker skill
/plugin install atlassian@claude-plugins-official
#    then authenticate the Atlassian MCP when prompted (OAuth via claude.ai)

# 3. Bitbucket credentials for /pr — see "Set required environment variables" above for the
#    full macOS/Linux (export, ~/.zshrc) AND Windows (PowerShell $env: / System env) forms.
#    macOS/Linux:  export BITBUCKET_USER="…"; export BITBUCKET_TOKEN="…"
#    Windows (PS): $env:BITBUCKET_USER="…"; $env:BITBUCKET_TOKEN="…"
```

```bash
# 4. Postgres MCP — DB lookups used by /db-script and investigations (same on all platforms).
#    Connection string = your local omg-docker Postgres (defaults shown).
#    Read-only: servers/dbhub-readonly.toml. Do not use @modelcontextprotocol/server-postgres: it is
#    archived, and "COMMIT; <write>" escapes its read-only mode.
claude mcp add postgres --scope user -e DATABASE_URI=postgresql://pgdev:pgdev@localhost:5432/OMG -- \
  npx -y @bytebase/dbhub@2.6.0 --transport stdio --config "<path to this plugin>/servers/dbhub-readonly.toml"
```
> `/plugin …`, `claude mcp add …`, `npx …`, and `node …` are identical on macOS, Linux, and
> Windows. Only shell-specific bits differ (env vars, `cp`→`Copy-Item`, `~`→`$HOME`, paths).

### Recommended

```bash
# Greenfield UI lane (frontend-design skill referenced by Agent OS)
/plugin install frontend-design@claude-plugins-official

# context7 — third-party library docs (CLAUDE.md routes lib internals here, not file reads)
/plugin install context7@claude-plugins-official

# Jam — bug repro capture for /debug (HTTP MCP; authenticate in browser)
claude mcp add --transport http Jam https://mcp.jam.dev/mcp
```

### Optional / personal (safe to skip — not required by any skill)

These are in the maintainer's setup but **not** needed for the OMG workflow:

| Tool | What it is | Install |
|---|---|---|
| `caveman` | Token-compression response style | `/plugin marketplace add JuliusBrussee/caveman` → `/plugin install caveman@caveman` |
| `superpowers` | General-purpose skill pack | `/plugin install superpowers@claude-plugins-official` |
| `claude-code-setup` | Setup-recommender skill | `/plugin install claude-code-setup@claude-plugins-official` |
| RTK (Rust Token Killer) | Personal CLI proxy hook | external binary — maintainer-only, ignore |
| Figma / Stitch / Canva MCPs | Design connectors | via `/plugin` or claude.ai connectors, as needed |

### Host tools / libraries

| Tool | Required? | Notes |
|---|---|---|
| Node 18+ | ✅ | verify harness (Playwright) |
| Python 3.12+ | ✅ | omg-graph + product-graph |
| Podman + podman-compose | ✅ | the OMG dev container + `/verify` restart/readiness |
| `omg-docker` checkout | ✅ | the compose project the container runs from |
| Git | ✅ | repos + PR flow |
| Perl::Critic | — | **not** a host install — the `perlcritic` skill runs it inside the omg Podman container |
| Playwright browsers | auto | `/agent-os-setup` installs them; harness self-heals node_modules after updates |

---

## Hooks

All hooks register automatically from `hooks/hooks.json` when the plugin is enabled. Every hook fails open — a broken or missing script never blocks your tools.

| Hook | Event | What it does |
|---|---|---|
| `skill-router` | UserPromptSubmit | Matches natural-language prompts against `skill-routing-manifest.json` and injects a routing instruction (e.g. "create a PR" → `/pr`). Kill switch: `export CLAUDE_SKILL_ROUTER_DISABLED=1`. Override the manifest by copying it to `~/.claude/skill-routing-manifest.json` or setting `SKILL_ROUTER_MANIFEST_OVERRIDE`. Prefix a prompt with `\` to bypass routing once. |
| `graph-hint` | PreToolUse (Grep/Bash) | The first time a session greps a whole code folder, mentions the omg-graph tools. The grep always runs. `OMG_GRAPH_HINT=off` silences it. |
| `enforce-skill-usage` | PreToolUse (Bash) | Denies `gh pr create` (OMG uses Bitbucket) and points to `/pr`. |
| `product-graph-refresh` | PreToolUse (product-graph tools) | Rebuilds the product graph first if a route, template or style file changed. |
| `session-start-status` | SessionStart | Prints product-graph status and rebuilds it in the background when it is old. |

> **Permissions template:** `settings.json` at the plugin root is a *template* — Claude Code does not load it from a plugin. Copy its `permissions.allow` block into your project's `.claude/settings.json` to pre-approve the read-only Bash and MCP calls the skills make.

> **Design note — router limits:** regex intent matching has a permanent false-positive tail (it matches *mentions*, not intent — e.g. a prompt *discussing* the prepr skill can route to it). Run `/router-stats` periodically and tighten noisy patterns. Longer term, prefer letting Claude pick skills from their `description` triggers and keep the router only for the inline procedures that have no skill equivalent; if a routing instruction clearly doesn't fit the request, Claude is instructed (CLAUDE.md) to say so and proceed correctly rather than force-run the skill.

---

## Updating the plugin

```
/plugin update jintech-omg-dev
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python3: command not found` (Windows) | Hooks invoke `python3` literally. python.org installs ship only `python.exe` — create a shim once: `copy "%LocalAppData%\Programs\Python\Python314\python.exe" "%LocalAppData%\Programs\Python\Python314\python3.exe"` (adjust path; the Microsoft Store build already provides `python3`). Verify with `python3 --version`. |
| omg-graph finds only exact words | Search by meaning is still installing, or failed: see `venv-install.log` in the plugin data folder |
| Hook not firing | Verify hooks are registered: check `.claude/settings.json` in your project |

---

## Contributing

Changes to skills, hooks, or the CRG server go through the standard OMG development pipeline. Raise a PR against [github.com/ahsan0444/jintech-omg-dev](https://github.com/ahsan0444/jintech-omg-dev).

For questions: #dev-tooling on Slack or raise a Jira ticket in the TOOLS project.
