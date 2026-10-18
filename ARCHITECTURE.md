
# FinG Architecture

## Project Structure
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

## Core Entities (Data Models)
1. **User:** `id`, `currency`, `name`.
2. **Transaction (Layer A):** `id`, `user_id`, `date`, `type`, `category`, `amount`, `period`, `comment`.
3. **Settings (Layer B):** `user_id`, `l_norm`, `current_balance`, `target_floor`, `debt_queue`.

## Transaction Types
*   `INCOME`: Salary, pension, interest.
*   `DEBT`: Loan payments, early repayments.
*   `ESSENT`: Utilities, internet, phone.
*   `REG`: Regular expenses (groceries).
*   `STOCK`: Bulk purchases (must have `period` in weeks).
*   `RARE`: Rare purchases (must have `period` in months).
*   `ONEOFF`: One-time non-consumption (gifts, repairs).