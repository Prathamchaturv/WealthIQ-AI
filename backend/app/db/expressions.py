from decimal import Decimal

from sqlalchemy import ColumnElement, Numeric, func, literal


def zero_money() -> ColumnElement[Decimal]:
    """A NUMERIC(14, 2) zero, so empty sums keep two decimal places on every database."""
    return literal(Decimal("0.00"), Numeric(14, 2))


def money_sum(expression: ColumnElement[Decimal]) -> ColumnElement[Decimal]:
    """SUM of a money expression that returns 0.00, not NULL or 0, when there are no rows."""
    return func.coalesce(func.sum(expression), zero_money())
