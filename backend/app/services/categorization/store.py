from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import UserCategory
from app.services.categorization.categories import CATEGORY_COLORS, CATEGORY_TYPES


def ensure_default_categories(db: Session, *, user_id: UUID) -> list[UserCategory]:
    existing = {
        category.name.casefold(): category
        for category in db.scalars(select(UserCategory).where(UserCategory.user_id == user_id))
    }
    created = False
    for name, category_type in CATEGORY_TYPES.items():
        if name.casefold() in existing:
            continue
        category = UserCategory(
            user_id=user_id,
            name=name,
            category_type=category_type,
            color=CATEGORY_COLORS[name],
        )
        db.add(category)
        existing[name.casefold()] = category
        created = True
    if created:
        db.commit()
        for category in existing.values():
            db.refresh(category)
    return list(existing.values())


def get_or_create_category(
    db: Session,
    *,
    user_id: UUID,
    name: str,
    direction: str,
) -> UserCategory:
    category = db.scalar(
        select(UserCategory).where(
            UserCategory.user_id == user_id,
            UserCategory.name.ilike(name),
        )
    )
    if category is not None:
        if category.category_type not in (direction, "both"):
            raise ValueError(f"Category '{name}' is not valid for {direction} transactions.")
        return category
    category = UserCategory(
        user_id=user_id,
        name=name,
        category_type=CATEGORY_TYPES.get(name, direction),
        color=CATEGORY_COLORS.get(name),
    )
    db.add(category)
    db.flush()
    return category
