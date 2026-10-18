# FinG (Financial Navigator)

## What is it?
Fing is a backend service designed to manage personal finances using a strict mathematical model. Unlike standard expense trackers that just show charts, Fing acts as a navigator, telling the user exactly how much they can spend today, when they can safely pay off debt, and how their safety cushion is growing.

## Who is it for?
For anyone who wants to escape the debt trap, build a safety cushion, and understand their true cost of living. Designed for universal use, starting as a local CLI tool.

## How it works?
Fing processes raw transactions and calculates key metrics:
*   **L_norm:** Normalized monthly living cost (including amortization of rare purchases).
*   **Current_Floor / Target_Floor:** Safety thresholds to prevent cash gaps.
*   **P1 / P2 Priority:** Balances aggressive debt payoff with safety cushion protection.

## Tech Stack
*   Language: Python 3
*   Storage: JSON (Phase 1), SQLite (Phase 2)
*   AI: LLM Integration (Phase 3)

## Current Status
Phase 1: MVP Development (CLI).