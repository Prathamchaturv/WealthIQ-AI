CATEGORY_TYPES: dict[str, str] = {
    "Food & Dining": "expense",
    "Groceries": "expense",
    "Shopping": "expense",
    "Transportation": "expense",
    "Housing": "expense",
    "Utilities": "expense",
    "Healthcare": "expense",
    "Education": "expense",
    "Entertainment": "expense",
    "Travel": "expense",
    "Subscriptions": "expense",
    "Salary": "income",
    "Freelance Income": "income",
    "Investments": "both",
    "Transfers": "both",
    "Friends & Family": "both",
    "Other": "both",
}

CATEGORY_COLORS: dict[str, str] = {
    "Food & Dining": "#dd796d",
    "Groceries": "#6e9d82",
    "Shopping": "#e5a56a",
    "Transportation": "#7088a3",
    "Housing": "#546579",
    "Utilities": "#d99b59",
    "Healthcare": "#b4778e",
    "Education": "#638d78",
    "Entertainment": "#8f7cab",
    "Travel": "#5c9eac",
    "Subscriptions": "#c67d67",
    "Salary": "#16845b",
    "Freelance Income": "#589477",
    "Investments": "#597e9b",
    "Transfers": "#8b938d",
    "Friends & Family": "#b0779f",
    "Other": "#9ba39d",
}

FRIENDS_AND_FAMILY = "Friends & Family"


def category_type_allowed(name: str, direction: str) -> bool:
    return CATEGORY_TYPES.get(name, "both") in (direction, "both")
