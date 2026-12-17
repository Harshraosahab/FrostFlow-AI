"""AI-powered relief request classification endpoints."""

from typing import Optional

from fastapi import APIRouter, Depends, Header, Response, status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.database import get_database
from app.schemas.ai_classification import (
    ClassificationResponse,
    ClassifyAndCreateRequest,
    ClassifyAndCreateResponse,
    ClassifyRequest,
)
from app.schemas.error import ErrorResponse
from app.services import ai_service

router = APIRouter(prefix="/ai", tags=["ai-classification"])


@router.post(
    "/classify",
    response_model=ClassificationResponse,
    status_code=status.HTTP_200_OK,
    responses={status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse}},
    summary="Classify an unstructured relief request",
    description=(
        "Analyze a natural-language relief message and extract category, items, "
        "quantities, location, priority, confidence scores, and human-review flags."
    ),
)
async def classify_relief_request(payload: ClassifyRequest) -> ClassificationResponse:
    return ai_service.classify_message(payload.message)


@router.post(
    "/classify-and-create",
    response_model=ClassifyAndCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {
            "model": ClassifyAndCreateResponse,
            "description": "Idempotent replay returned existing relief request.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
    },
    summary="Classify a relief request and save to MongoDB",
    description=(
        "Classify an unstructured relief message, validate required extracted fields "
        "(or reviewed overrides), and persist a relief request in MongoDB with optional idempotency key support."
    ),
)
async def classify_and_create_relief_request(
    payload: ClassifyAndCreateRequest,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: AsyncDatabase = Depends(get_database),
) -> ClassifyAndCreateResponse:
    result, is_replay = await ai_service.classify_and_create_request(
        db=db,
        payload=payload,
        header_idempotency_key=idempotency_key,
    )
    if is_replay:
        response.status_code = status.HTTP_200_OK
    return result
