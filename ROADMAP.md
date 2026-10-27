# FinG (Financial Navigator)

## What is it?

FinG is a personal financial navigation system.

Its target form is a backend service designed to manage personal finances using a strict mathematical model. Unlike standard expense trackers that just show charts, FinG acts as a navigator, telling the user exactly how much they can spend today, when they can safely pay off debt, and how their safety cushion is growing.

Current implementation stage:

```text
Stage 0 — local CLI foundation
```

The target architecture is described in `ARCHITECTURE.md`, but it is not the current implementation requirement.

## Who is it for?

For anyone who wants to escape the debt trap, build a safety cushion, and understand their true cost of living. Designed for universal use, starting as a local CLI tool.

## How it works?

FinG processes raw transactions and calculates key metrics:

- **L_norm:** Normalized monthly living cost (including amortization of rare purchases).
- **Current_Floor / Target_Floor:** Safety thresholds to prevent cash gaps.
- **P1 / P2 Priority:** Balances aggressive debt payoff with safety cushion protection.

The deterministic core comes first. AI may later be added as an advisor, not as the engine.

## Tech Stack

- Language: Python 3
- Stage 0 storage: in-memory, then JSON / JSON Lines after the corresponding Python level is reached
- Stage 1 storage: SQLite and/or PostgreSQL
- Stage 1 service: FastAPI, REST, Docker, authentication
- Stage 2: analytics, forecasting, possible C++ hot path
- Stage 3: LLM integration as advisory layer

## Current Status

```text
Stage 0: Foundation & CLI
Milestone: M0 skeleton / M1 CLI menu
Education phase: Phase 0
Repository type: private
Data policy: local-first, no real financial data committed
```

## Documents

- `MANIFESTO.md` — product and engineering principles.
- `ARCHITECTURE.md` — current and target architecture.
- `ROADMAP.md` — staged evolution from CLI to backend, analytics, and AI advisor.

## Repository Layout

```text
FinG/
├── README.md
├── MANIFESTO.md
├── ARCHITECTURE.md
├── ROADMAP.md
├── .gitignore
├── main.py
├── data/
├── docs/
│   └── decisions/
└── tests/
```

The `data/` directory is for local private financial data and must not be committed with real records.

## Stage 0 Scope

Stage 0 is a local CLI foundation.

Allowed eventually:

- Python CLI;
- conditions;
- loops;
- collections;
- functions;
- files;
- JSON / JSON Lines;
- error handling;
- basic tests;
- Linux backup integration.

Not allowed yet:

- FastAPI;
- PostgreSQL;
- Docker;
- ORM;
- async;
- external AI dependency;
- premature class hierarchy;
- web UI.

## Planned Quickstart

After M1 is implemented:

```bash
python main.py
```

Before that, the repository is documentation and skeleton only.

## Current Progress

Last updated: 2026-10-28.

| Item | Status | Note |
|---|---|---|
| Documentation alignment to Reloaded stages | in progress | `MANIFESTO`, `ARCHITECTURE`, `ROADMAP`, `README` updated |
| M0 skeleton | in progress | repository structure, docs, gitignore |
| M1 CLI menu | planned | Python L2, `if/elif/else` |
| M2 input validation | backlog | Python L3 |
| M3 in-memory domain model | backlog | Python L4 |
| M4 functions | backlog | Python L5 |
| M5 JSON persistence | backlog | Python L6 |
| M6 verified math engine subset | backlog | only after relevant Math mastery |
| M7 Linux backup | backlog | Linux L2/L3 |
| M8 demo-ready CLI | backlog | Stage 0 exit |

## How Progress Is Tracked

FinG does not have an Obsidian knowledge map.

Progress is tracked through:

- this `README.md`;
- `ROADMAP.md`;
- git history;
- working code;
- commits;
- milestones;
- daily log lines with subject `FIN`.

Example daily log line:

```text
FIN | 0.5 | M0 | in_progress | skeleton and docs
```

## Privacy Rule

Never commit:

- real transaction data;
- account numbers;
- personal balances;
- API keys;
- tokens;
- passwords;
- exported private financial reports.

Use synthetic data for examples and tests.

## Long-Term Vision

FinG may evolve through four stages:

| Stage | Education phase | Form |
|---|---|---|
| Stage 0 | Phase 0 | Local CLI navigator |
| Stage 1 | Phase 1 | Backend service with API and database |
| Stage 2 | Phase 2 | Analytics and performance layer |
| Stage 3 | Phase 3 | AI-assisted advisor and infrastructure integration |

The destination is serious. The first step is small.

## Principle

```text
Data is Sacred.
AI is an Advisor, not the Engine.
Clarity over Cleverness.
One visible milestone at a time.
```