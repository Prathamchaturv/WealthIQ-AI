from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.forecasting import CashFlowForecastResponse, ForecastHorizon
from app.services.forecasting import cash_flow_forecast

router = APIRouter(tags=["forecasts"])


@router.get(
    "/api/forecasts/cash-flow",
    response_model=CashFlowForecastResponse,
)
def get_cash_flow_forecast(
    horizon: Annotated[
        ForecastHorizon,
        Query(description="Forecast period: 30 days, 3 months, 6 months, or 12 months."),
    ] = "30d",
    currency: Annotated[
        str | None,
        Query(pattern="^[A-Z]{3}$"),
    ] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CashFlowForecastResponse:
    forecast = cash_flow_forecast(
        db,
        user_id=current_user.id,
        horizon=horizon,
        currency=currency,
    )
    if currency is not None and currency not in forecast.available_currencies:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The requested currency is not present in your financial data.",
        )
    return forecast
