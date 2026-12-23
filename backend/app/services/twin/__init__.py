"""WealthIQ Twin: a Monte Carlo digital twin of the user's cash flow."""

from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.twin.history import TwinHistory, choose_currency, load_history, simulation_seed
from app.services.twin.simulation import PATHS, Simulation, run_simulation


def build_twin(
    db: Session,
    *,
    user_id: UUID,
    currency: str | None = None,
    months: int = 12,
    paths: int = PATHS,
    seed: int | None = None,
    today: date | None = None,
) -> tuple[TwinHistory, Simulation | None, list[str]]:
    """Load the user's history and simulate it. The simulation is None when history is too thin."""
    today = today or datetime.now(timezone.utc).date()
    selected, currencies = choose_currency(db, user_id=user_id, currency=currency)
    history = load_history(db, user_id=user_id, currency=selected, today=today)
    if history.quality in ("none", "too_little"):
        return history, None, currencies
    simulation = run_simulation(
        history,
        months=months,
        paths=paths,
        seed=simulation_seed(user_id, today, selected) if seed is None else seed,
    )
    return history, simulation, currencies
