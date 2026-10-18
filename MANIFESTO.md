# FinG Philosophy & Methodology

## Core Principles
1. **Data is Sacred:** The local database (JSON/SQLite) is the absolute source of truth. It is independent of AI or external services. Data is never rewritten, only appended (immutable log).
2. **AI is an Advisor, not the Engine:** AI is used only to read local data and generate human-readable dashboards. If the AI API fails, the core math engine still works perfectly.
3. **Cash Flow vs. Accrual:** We separate actual cash flow (what we spend today) from normalized cost of living (L_norm - how much our life costs on average per month).
4. **Priority Matrix:**
   *   **P1 (Debt Payoff):** Aggressive debt reduction (Avalanche/Snowball).
   *   **P2 (Safety Cushion):** Protected by the `Target_Floor`. Debt cannot be paid if it drops the cushion below the safety threshold.
5. **Normalization:** We don't judge a month by its raw expenses. We use amortization for rare and bulk purchases.

## Data Architecture (4 Layers)
*   **Layer A (Observation):** Immutable transaction log.
*   **Layer B (Model):** Dynamic calculations (L_norm, Floors, Queue).
*   **Layer C (Forecast):** Algorithmic prediction of cash flow.
*   **Layer D (Calibration):** Journal of errors and discrepancies (Learning system).