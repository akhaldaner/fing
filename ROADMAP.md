
# FinG Development Roadmap
## Phase 1: Foundation & CLI (Current)
*   [ ] Project documentation (README, Manifesto, Architecture, Roadmap).
*   [ ] Project skeleton (Folders and files).
*   [ ] Define data models in Python (`src/models.py`).
*   [ ] Implement JSON storage (`src/storage.py`).
*   [ ] Build basic CLI in `main.py` (Add transaction, Show balance).
## Phase 2: Core Logic & Math Engine
*   [ ] Implement `L_norm` calculation with amortization (`src/logic.py`).
*   [ ] Implement `Current_Floor` and `Target_Floor` calculations.
*   [ ] Implement P1 status check (Active/Frozen).
*   [ ] Write unit tests for math engine.
## Phase 3: AI Advisor Integration
*   [ ] Connect to LLM API (OpenAI/Claude).
*   [ ] Create Prompt Template based on `FINANCE CONFIG v11.4`.
*   [ ] Generate dynamic textual dashboards and recommendations.
## Phase 4: Database & Scale
*   [ ] Migrate from JSON to SQLite.
*   [ ] Implement multi-user support (Auth).
## Phase 5: User Interfaces
*   [ ] Build Telegram Bot (aiogram).
*   [ ] Build Web Dashboard (FastAPI + React).