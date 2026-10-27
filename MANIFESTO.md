# FinG Philosophy & Methodology

## Terminology

FinG uses **Stage** for product evolution. The education system uses **Phase**. This avoids naming conflicts.

| Project stage | Education phase | Scope |
|---|---|---|
| Stage 0 | Phase 0 | Local CLI foundation, plain data structures, JSON after L6, deterministic logic within verified skills |
| Stage 1 | Phase 1 | Backend service, database, API, authentication, Docker, modules/OOP |
| Stage 2 | Phase 2 | Analytics, forecasting, performance, possible C++ hot path |
| Stage 3 | Phase 3 | AI advisor and infrastructure integration |

Current project status:

```text
Stage: 0
Milestone: M0 skeleton / M1 CLI menu
Education phase: Phase 0
Implementation constraint: current verified Python/Linux level
```

## Core Principles

1. **Data is Sacred:** The local data store is the absolute source of truth. At Stage 0 this means local files, initially in-memory structures and later JSON / JSON Lines. SQLite and PostgreSQL belong to later stages. Data is never rewritten, only appended or corrected through explicit adjustment events. The immutable log is the foundation.

2. **AI is an Advisor, not the Engine:** AI is used only to read local data and generate human-readable dashboards, explanations, suggestions, and scenario summaries. If the AI API fails, the core math engine still works perfectly. AI must never silently mutate the ledger. AI integration belongs to Stage 3, not Stage 0.

3. **Cash Flow vs. Accrual:** We separate actual cash flow (what we spend today) from normalized cost of living (`L_norm` — how much our life costs on average per month).

4. **Priority Matrix:**
   - **P1 (Debt Payoff):** Aggressive debt reduction (Avalanche/Snowball).
   - **P2 (Safety Cushion):** Protected by the `Target_Floor`. Debt cannot be paid if it drops the cushion below the safety threshold.

5. **Normalization:** We do not judge a month by its raw expenses. We use amortization for rare and bulk purchases.

6. **Learning-Aligned Engineering:** The target architecture is a destination, not a licence to implement future layers early. Stage 0 may use only tools already learned or explicitly assigned as the current learning target. If a feature requires classes, modules, databases, async, web frameworks, Docker, or external AI services before the corresponding level is mastered, it belongs in the backlog.

## Data Architecture (4 Layers)

- **Layer A (Observation):** Immutable transaction log.
- **Layer B (Model):** Dynamic calculations (`L_norm`, Floors, Queue).
- **Layer C (Forecast):** Algorithmic prediction of cash flow. At Stage 0 this may be intentionally simple or absent. Advanced forecasting belongs to Stage 2.
- **Layer D (Calibration):** Journal of errors and discrepancies. This is the learning system inside the product.

## Non-negotiable Boundaries

- Raw ledger is the source of truth.
- Derived data must be rebuildable from raw data.
- AI must not be required for the ledger to work.
- Privacy and local ownership come before convenience.
- One visible milestone at a time.
- A simple working system is better than a sophisticated illusion.