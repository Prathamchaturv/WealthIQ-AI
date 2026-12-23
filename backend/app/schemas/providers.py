from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProviderCatalogItem(BaseModel):
    provider_id: str
    display_name: str
    mode: Literal["file_import", "sandbox"]
    available: bool
    bank_connection: bool
    description: str
    data_label: str | None = None
    missing_settings: list[str] = []


class ProviderCatalogResponse(BaseModel):
    providers: list[ProviderCatalogItem]
    real_provider_available: bool
    real_provider_note: str


class ProviderConnectionResponse(BaseModel):
    id: UUID
    provider_id: str
    display_name: str
    connection_mode: Literal["sandbox", "live"]
    status: Literal["pending", "active", "disconnected"]
    created_at: datetime
    last_synced_at: datetime | None
    disconnected_at: datetime | None
    account_count: int
    external_status: str | None = None
    consent_url: str | None = None
    data_label: str | None = None


class ProviderSyncResponse(BaseModel):
    connection: ProviderConnectionResponse
    imported_count: int
    duplicate_count: int


class SetuConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A 10-digit mobile number, optionally with an AA handle, e.g. 9999999999@onemoney.
    vua: str = Field(pattern=r"^[0-9]{10}(@[a-z0-9]{2,30})?$")
    months: int = Field(default=6, ge=1, le=24)
