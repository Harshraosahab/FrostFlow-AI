"""Pydantic schemas and stock validation for inventory records.

Stock accounting convention:
- `available_quantity`: Total physical stock currently on hand at the location.
- `reserved_quantity`: Subset of `available_quantity` earmarked for pending allocations
  (must satisfy `0 <= reserved_quantity <= available_quantity`).
- `unreserved_quantity`: Derived as `available_quantity - reserved_quantity` so reserved
  stock is never double-counted.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import strip_text
from app.schemas.relief_request import ReliefCategory


class StockStatus(str, Enum):
    """Derived stock health indicator based on unreserved quantity."""

    IN_STOCK = "in_stock"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"


def compute_unreserved_quantity(available_quantity: int, reserved_quantity: int) -> int:
    """Return remaining unreserved stock without double-counting reserved units."""
    return max(0, available_quantity - reserved_quantity)


def derive_stock_status(available_quantity: int, reserved_quantity: int) -> StockStatus:
    """Derive stock status consistently from unreserved physical stock."""
    unreserved = compute_unreserved_quantity(available_quantity, reserved_quantity)
    if unreserved == 0:
        return StockStatus.OUT_OF_STOCK
    if unreserved <= 100:
        return StockStatus.LOW_STOCK
    return StockStatus.IN_STOCK


class InventoryCreate(BaseModel):
    """Payload to create an inventory item."""

    item_name: str = Field(..., min_length=2, max_length=140)
    category: ReliefCategory
    available_quantity: int = Field(..., ge=0, le=10_000_000)
    reserved_quantity: int = Field(default=0, ge=0, le=10_000_000)
    unit: str = Field(default="units", min_length=1, max_length=40)
    location: str = Field(..., min_length=2, max_length=160)

    @field_validator("item_name", "unit", "location", mode="before")
    @classmethod
    def _clean_strings(cls, value: str) -> str:
        if isinstance(value, str):
            return strip_text(value) or ""
        return value

    @model_validator(mode="after")
    def _validate_reserved_bounds(self) -> "InventoryCreate":
        if self.reserved_quantity > self.available_quantity:
            raise ValueError("reserved_quantity cannot exceed available_quantity.")
        return self


class InventoryUpdate(BaseModel):
    """Payload to partially update an existing inventory item."""

    item_name: Optional[str] = Field(default=None, min_length=2, max_length=140)
    category: Optional[ReliefCategory] = None
    available_quantity: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    reserved_quantity: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    location: Optional[str] = Field(default=None, min_length=2, max_length=160)

    @field_validator("item_name", "unit", "location", mode="before")
    @classmethod
    def _clean_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        return strip_text(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _require_any_field_and_check_inline_bounds(self) -> "InventoryUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        if (
            self.available_quantity is not None
            and self.reserved_quantity is not None
            and self.reserved_quantity > self.available_quantity
        ):
            raise ValueError("reserved_quantity cannot exceed available_quantity.")
        return self


class InventoryResponse(BaseModel):
    """Public inventory item representation."""

    id: str
    item_name: str
    category: ReliefCategory
    available_quantity: int
    reserved_quantity: int
    unreserved_quantity: int
    stock_status: StockStatus
    unit: str
    location: str
    created_at: datetime
    updated_at: datetime


class InventoryListResponse(BaseModel):
    """Paginated list of inventory items."""

    items: list[InventoryResponse]
    total: int
    limit: int
    offset: int
