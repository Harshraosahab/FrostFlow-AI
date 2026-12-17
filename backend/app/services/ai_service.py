"""Service layer bridging AI classification and MongoDB relief request creation."""

from typing import Optional

from fastapi import status
from pymongo.asynchronous.database import AsyncDatabase

from app.ai.classifier import classify_relief_message
from app.core.exceptions import AppException
from app.schemas.ai_classification import (
    ClassificationResponse,
    ClassifyAndCreateRequest,
    ClassifyAndCreateResponse,
)
from app.schemas.relief_request import ReliefRequestCreate
from app.services.relief_request_service import create_relief_request_idempotent


def classify_message(message: str) -> ClassificationResponse:
    """Classify an unstructured natural-language relief request."""
    return classify_relief_message(message)


def _resolve_quantity_and_unit(
    payload: ClassifyAndCreateRequest,
    classification: ClassificationResponse,
) -> tuple[Optional[int], str]:
    if payload.quantity is not None:
        return payload.quantity, payload.unit or "units"

    numeric_items = [item for item in classification.items if item.quantity is not None]
    if not numeric_items:
        return None, payload.unit or "units"

    if len(numeric_items) == 1:
        return numeric_items[0].quantity, payload.unit or numeric_items[0].unit

    total_qty = sum(item.quantity for item in numeric_items if item.quantity is not None)
    return total_qty, payload.unit or "units"


async def classify_and_create_request(
    db: AsyncDatabase,
    payload: ClassifyAndCreateRequest,
    header_idempotency_key: Optional[str] = None,
) -> tuple[ClassifyAndCreateResponse, bool]:
    """Classify a message, validate extracted fields, and persist to MongoDB idempotently."""
    classification = classify_relief_message(payload.message)

    effective_location = payload.location or classification.location
    if not effective_location or len(effective_location.strip()) < 2:
        raise AppException(
            detail=(
                "Location could not be extracted from the message. "
                "Please review and provide a location before creating the request."
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="insufficient_extracted_data",
        )

    effective_quantity, effective_unit = _resolve_quantity_and_unit(
        payload, classification
    )
    if effective_quantity is None or effective_quantity <= 0:
        raise AppException(
            detail=(
                "A numeric quantity could not be extracted from the message. "
                "Please review and provide a valid quantity before creating the request."
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="insufficient_extracted_data",
        )

    effective_category = payload.category or classification.primary_db_category
    effective_priority = payload.priority or classification.priority_level
    effective_description = payload.description or payload.message.strip()

    request_create = ReliefRequestCreate(
        requester_name=payload.requester_name,
        location=effective_location.strip(),
        category=effective_category,
        quantity=effective_quantity,
        unit=effective_unit,
        priority=effective_priority,
        description=effective_description,
    )

    idempotency_key = payload.idempotency_key or header_idempotency_key
    created_request, is_replay = await create_relief_request_idempotent(
        db=db,
        payload=request_create,
        idempotency_key=idempotency_key,
    )

    return (
        ClassifyAndCreateResponse(
            request=created_request,
            classification=classification,
            idempotent_replay=is_replay,
        ),
        is_replay,
    )
