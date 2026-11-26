from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ProviderCatalogItem(BaseModel):
    provider_id: str
    display_name: str
    mode: Literal["file_import", "sandbox"]
    available: bool
    bank_connection: bool
    description: str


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


class ProviderSyncResponse(BaseModel):
    connection: ProviderConnectionResponse
    imported_count: int
    duplicate_count: int
