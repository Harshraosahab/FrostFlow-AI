"""Shared schema utilities and common response models."""

from typing import Optional

from pydantic import BaseModel


def strip_text(value: Optional[str]) -> Optional[str]:
    """Normalize leading/trailing whitespace on optional string fields."""
    if value is None:
        return None
    return value.strip()


class DeleteResponse(BaseModel):
    """Confirmation payload returned after deleting a resource."""

    deleted: bool
    id: str
