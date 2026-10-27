# FinG Architecture

## Status and Terminology

Current project status:

```text
Stage: 0
Education phase: Phase 0
Current milestone: M0 skeleton / M1 CLI menu
```

Important:

> Target architecture is not a licence to implement future layers early.

FinG uses **Stage** for product evolution. The education system uses **Phase**.

| Project stage | Education phase | Scope |
|---|---|---|
| Stage 0 | Phase 0 | Local CLI foundation, plain data structures, JSON after L6, deterministic logic within verified skills |
| Stage 1 | Phase 1 | Backend service, database, API, authentication, Docker, modules/OOP |
| Stage 2 | Phase 2 | Analytics, forecasting, performance, possible C++ hot path |
| Stage 3 | Phase 3 | AI advisor and infrastructure integration |

## Stage 0 Implementation Boundary

Stage 0 is deliberately small.

Until the corresponding Python level is reached:

- no custom package split;
- no premature classes;
- no database;
- no async;
- no web framework;
- no external AI dependency;
- no complex inheritance;
- no hidden state.

A single entry point is acceptable and often preferable:

```text
main.py
```

The code may grow into modules only after functions, modules, and safer refactoring are understood.

At Stage 0, domain entities may be represented as plain dictionaries. Dataclasses, typed models, and validation belong to Stage 1.

## Target Project Structure

The structure below is the target architecture for Stage 1 and later. Do not create it prematurely.

```text
FinG/
├── README.md
├── MANIFESTO.md
├── ARCHITECTURE.md
├── ROADMAP.md
├── main.py             # CLI entry point
├── data/
│   ├── transactions.json # Layer A: Immutable log
│   ├── settings.json     # Layer B: User settings, L_norm, Floor
│   └── journal.json      # Layer D: Error log
├── src/
│   ├── __init__.py
│   ├── models.py       # Data classes (Transaction, User, Settings)
│   ├── storage.py      # Read/Write operations for JSON
│   └── logic.py        # Math engine (Calculations, Forecasts)
└── tests/
```

## Stage 0 Minimal Structure

For the current milestone, a simpler layout is preferred:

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

The `data/` directory must not be committed with real financial records.

Typical `.gitignore` rules:

```gitignore
data/*
!data/.gitkeep
__pycache__/
*.pyc
.env
.venv/
venv/
.pytest_cache/
.coverage
```

## Core Entities (Data Models)

1. **User:** `id`, `currency`, `name`.
2. **Transaction (Layer A):** `id`, `user_id`, `date`, `type`, `category`, `amount`, `period`, `comment`.
3. **Settings (Layer B):** `user_id`, `l_norm`, `current_balance`, `target_floor`, `debt_queue`.

At Stage 0 these may be plain dictionaries. At Stage 1 they may become dataclasses or typed models.

## Transaction Types

- `INCOME`: Salary, pension, interest.
- `DEBT`: Loan payments, early repayments.
- `ESSENT`: Utilities, internet, phone.
- `REG`: Regular expenses (groceries).
- `STOCK`: Bulk purchases (must have `period` in weeks).
- `RARE`: Rare purchases (must have `period` in months).
- `ONEOFF`: One-time non-consumption (gifts, repairs).

## Data Layers

- **Layer A (Observation):** Immutable transaction log. Source of truth.
- **Layer B (Model):** Dynamic calculations: `L_norm`, floors, debt queue, priorities.
- **Layer C (Forecast):** Algorithmic prediction of cash flow. May be simple or absent at Stage 0. Advanced forecasting belongs to Stage 2.
- **Layer D (Calibration):** Journal of errors, discrepancies, and corrections. This is the learning system inside the product.

Derived data must be rebuildable from raw data. If derived data disagrees with raw data, raw data wins.

## Persistence Evolution

| Stage | Persistence |
|---|---|
| Stage 0 | in-memory, then JSON / JSON Lines |
| Stage 1 | SQLite and/or PostgreSQL, migrations, backups |
| Stage 2 | analytical store or optimized cache |
| Stage 3 | context/vector storage for AI advisor if needed |

SQLite is not a Stage 0 requirement. It may appear as a transitional Stage 1 storage option before PostgreSQL.

## AI Advisor Boundary

AI is optional intelligence, not the foundation.

The core system must satisfy:

```text
ledger + rules + calculations = useful without AI
```

AI may be added as an advisor layer:

```text
sanitized context -> model suggestion -> user confirmation -> explicit event/proposal
```

Required properties:

- explainable;
- revocable;
- non-destructive;
- privacy-aware;
- fallback-safe.

AI integration belongs to Stage 3.

## Security and Privacy

Minimum rules:

- never commit real financial data;
- never commit secrets;
- keep `data/` local;
- backup before destructive migrations;
- require confirmation for deletion;
- prefer append-only corrections over mutation;
- keep exports simple and human-readable.

Stage 0 does not need authentication. Stage 1 may add auth if it becomes a service.

## Decision Records

Important architectural decisions should be recorded as ADRs.

Location:

```text
docs/decisions/
```

Naming:

```text
FIN-ADR-NN-slug.md
```

Examples:

```text
FIN-ADR-01-local-first-json-storage.md
FIN-ADR-02-append-only-event-log.md
FIN-ADR-03-ai-as-advisor-not-engine.md
```

An ADR should contain:

- context;
- decision;
- alternatives;
- consequences;
- stage/level constraint.

## Architecture Anti-patterns for Stage 0

Avoid:

- creating `models.py`, `storage.py`, `logic.py` before they are needed;
- using classes because "real projects have classes";
- adding a database before files and errors are understood;
- adding FastAPI before HTTP, backends, and Python fundamentals are learned;
- adding Docker before Linux and services are understood;
- adding AI before deterministic logic exists;
- building a beautiful empty skeleton;
- confusing folder structure with progress.

The architecture is a map. The learner must still walk the road.