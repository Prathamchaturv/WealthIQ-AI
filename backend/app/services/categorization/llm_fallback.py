"""Optional LLM lookup for brand names the dictionary and model do not know.

Off unless LLM_CATEGORIZATION_ENABLED=true. Only a cleaned merchant name is sent: never
amounts, dates, account or card numbers, VPAs, or names that look like individuals.
Any failure (no SDK, no credentials, network, refusal) returns None and the transaction
goes to the Review queue instead.
"""

import json
import logging
import re
from collections.abc import Sequence
from typing import Any

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You categorize merchant names taken from Indian bank and UPI statements for a "
    "personal finance app. Reply with the single best category for the business. "
    "Use 'Unknown' when you do not recognise the business or it could be several things; "
    "a wrong guess is worse than 'Unknown'."
)
_MAX_NAME_LENGTH = 60


def sanitize_merchant_name(name: str) -> str:
    """Strip digits and anything that is not a plain word, so no identifiers leave the app."""
    words = re.sub(r"[^A-Za-z&' ]+", " ", name).split()
    return " ".join(words)[:_MAX_NAME_LENGTH].strip()


class LLMCategoryLookup:
    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        max_calls: int,
        client: Any | None = None,
    ):
        self.model = model
        self._api_key = api_key
        self._client = client
        self._remaining_calls = max_calls
        self._disabled = False

    def _get_client(self) -> Any | None:
        if self._client is not None:
            return self._client
        try:
            import anthropic
        except ImportError:
            logger.warning("LLM categorization is enabled but the anthropic package is not installed")
            self._disabled = True
            return None
        try:
            kwargs: dict[str, Any] = {"timeout": 10.0, "max_retries": 1}
            if self._api_key:
                kwargs["api_key"] = self._api_key
            self._client = anthropic.Anthropic(**kwargs)
        except Exception:  # the SDK raises different errors for missing credentials
            logger.warning("LLM categorization is enabled but no Anthropic credentials were found")
            self._disabled = True
            return None
        return self._client

    def lookup(self, merchant_name: str, direction: str, categories: Sequence[str]) -> str | None:
        """Return one of `categories`, or None if the model does not know or the call fails."""
        name = sanitize_merchant_name(merchant_name)
        if self._disabled or self._remaining_calls <= 0 or len(name) < 3:
            return None
        client = self._get_client()
        if client is None:
            return None
        self._remaining_calls -= 1
        schema = {
            "type": "object",
            "properties": {"category": {"type": "string", "enum": [*categories, "Unknown"]}},
            "required": ["category"],
            "additionalProperties": False,
        }
        try:
            import anthropic

            response = client.beta.messages.create(
                model=self.model,
                max_tokens=2048,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=_SYSTEM_PROMPT,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
                messages=[
                    {
                        "role": "user",
                        "content": f"Merchant name: {name}\nMoney direction: {direction}",
                    }
                ],
            )
        except anthropic.RateLimitError:
            logger.warning("LLM categorization rate limited; skipping")
            return None
        except anthropic.APIStatusError as error:
            logger.warning("LLM categorization failed with status %s", error.status_code)
            return None
        except anthropic.APIConnectionError:
            logger.warning("LLM categorization could not reach the API")
            return None
        if getattr(response, "stop_reason", None) == "refusal":
            return None
        text = next(
            (block.text for block in response.content if getattr(block, "type", None) == "text"),
            None,
        )
        if not text:
            return None
        try:
            category = json.loads(text).get("category")
        except (ValueError, AttributeError):
            return None
        return category if category in categories else None
