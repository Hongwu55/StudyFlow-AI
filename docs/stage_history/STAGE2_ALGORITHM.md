# Stage 2 — Explainable task-prioritization model

## Purpose

Stage 2 implements **RO2 / Functional Requirement FR2** of the CP1 proposal: recommend which academic tasks need attention first. It builds on Stage 1 task CRUD, deadlines, estimated minutes, importance, difficulty, and status. Scores are calculated dynamically and never written into the SQLite database, avoiding a schema migration and keeping old Stage 1 records compatible.

This is a **deterministic, explainable weighted scoring model** (rule-based decision support), **not** a trained machine learning model. The complete project remains a proposed hybrid AI system: a later stage will add an LLM chatbot. Students retain the final decision about which task to do.

## Formula

`score = 0.55 * U + 0.25 * I + 0.12 * W + 0.08 * D - 0.02 * T`

Every factor is normalized to **0–100**, and the final result is clipped to **0–100**.

| Factor | Source / transformation | Weight |
|---|---|---:|
| U — deadline urgency | Current local time vs. deadline. Overdue/≤24h = 100; 48h = 90; 72h = 80; 7 days = 35; ≥30 days = 0. Linear interpolation between reference points | +0.55 |
| I — importance | Student-entered 1–5 scaled to 0–100 as `(importance - 1) / 4 * 100` | +0.25 |
| W — deadline congestion / workload | Count **other incomplete tasks** whose deadlines are within ±48 hours of the target task's deadline. 0 competing tasks = 0; 5+ = 100, capped | +0.12 |
| D — difficulty | Student-entered 1–5 scaled as `(difficulty - 1) / 4 * 100` | +0.08 |
| T — estimated time required | Student-entered 15–1440 minutes scaled linearly to 0–100 | −0.02 |

**Categories:** High if `score >= 55`; Medium if `30 <= score < 55`; Low otherwise. Completed tasks are excluded from active recommendations and displayed after open tasks.

**Sorting:** Descending numeric score; ties broken by earlier deadline then task ID.

**Why the time penalty is small:** The CP1 proposal introduced a minus term for time required. A large negative weight could unfairly deprioritize important long assignments. Stage 2 retains the conceptual factor but caps its influence at **2 points**; deadline urgency and importance dominate. These are **initial design choices** to be evaluated with students and synthetic cases, not learned or empirically optimal weights.

## How scoring reacts to data changes

- **Add task:** New item becomes eligible for ranking; it may also increase congestion for nearby deadlines.
- **Edit deadline:** Urgency, congestion and ranking are recalculated when the page reruns.
- **Edit importance/difficulty/duration:** Weighted contributions change.
- **Mark completed:** Task is removed from the active ranking and ceases to contribute to competing workload.
- **Time passes:** Urgency will change at subsequent page refresh/rerun (not a background real-time process).
- **No database change:** Original task records remain unchanged; only derived view objects contain scores.

## Implementation

- `src/priority_service.py`: `urgency_from_hours` and `rank_tasks`.
- `app.py`: dashboard top recommendations, task-table priority columns, and dedicated `Priority Recommendations` view with explanations and factor breakdown.
- `tests/test_priority.py`: boundary, consistency, influence, ranking, and database-integration tests.
- `demo_priority.py`: reproducible synthetic ranking example.
- `benchmark_priority.py`: local synthetic performance measurements.

## Limitations and safeguards

- Weights and score thresholds are chosen for feasibility; user studies and expert expectations are needed to assess their appropriateness.
- Congestion counts nearby deadlines, not verified hours of work actually needed.
- The model cannot know the true difficulty or importance if users enter inaccurate values.
- Estimated duration has a small negative influence but does not model how early long tasks must start; the future scheduling module will consider duration explicitly.
- Overdue tasks are flagged in the Stage 1 dashboard and made urgent by the model, but users should still review the recommendation rather than treating it as a command.
- No classifier/regressor has been trained. We must not claim model accuracy against real student outcomes from Stage 2 unit tests.
- Scheduling blocks, predictive completion times, adaptive alerts, LLM chatbot, cross-device notifications and public multi-user access are **not implemented** in Stage 2.
