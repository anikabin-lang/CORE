"""Model runs and predictions: /api/v1/orgs/{org_id}/model-runs…, /predictions…
(API_CONTRACTS.md §3.2-3.4, D-027).

Only the labelled mock adapter exists: every run and prediction has
``source = "mock"``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response, status

from app.api.deps import Db, RequestId, get_settings, require
from app.core.config import Settings
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit, Page, decode_cursor
from app.core.storage import ObjectStorage
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.inference.schemas import (
    ModelRunCreate,
    ModelRunInputOut,
    ModelRunOut,
    PredictionOut,
    PredictionType,
)
from app.modules.inference.service import ModelRunService

router = APIRouter(prefix="/orgs/{org_id}", tags=["model-runs"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanRun = Annotated[TenantContext, Depends(require(Permission.INSPECTION_WRITE))]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def model_run_service(
    request: Request, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> ModelRunService:
    storage: ObjectStorage | None = getattr(request.app.state, "storage", None)
    return ModelRunService(db, settings, storage)


Runs = Annotated[ModelRunService, Depends(model_run_service)]


@router.post(
    "/model-runs",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a (mock) model run over an open inspection's media (Idempotency-Key required)",
)
async def create_model_run(
    request: Request,
    body: ModelRunCreate,
    ctx: CanRun,
    svc: Runs,
    rid: RequestId,
    idempotency_key: IdempotencyKey = None,
) -> ModelRunOut:
    return await svc.create(
        ctx, body, idempotency_key=idempotency_key, path=request.url.path, rid=rid
    )


@router.get("/model-runs", summary="List model runs, newest first")
async def list_model_runs(
    ctx: CanRead,
    svc: Runs,
    inspection_id: uuid.UUID | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ModelRunOut]:
    return await svc.list_runs(
        ctx, inspection_id=inspection_id, cursor=decode_cursor(cursor), limit=limit
    )


@router.get("/model-runs/{run_id}", summary="Get a model run's status and progress")
async def get_model_run(run_id: uuid.UUID, ctx: CanRead, svc: Runs) -> ModelRunOut:
    return await svc.get(ctx, run_id)


@router.get("/model-runs/{run_id}/inputs", summary="List a run's inputs and their outcomes")
async def list_model_run_inputs(
    run_id: uuid.UUID,
    ctx: CanRead,
    svc: Runs,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[ModelRunInputOut]:
    return await svc.inputs(ctx, run_id, cursor=decode_cursor(cursor), limit=limit)


@router.get("/model-runs/{run_id}/predictions", summary="List a run's predictions")
async def list_model_run_predictions(
    run_id: uuid.UUID,
    ctx: CanRead,
    svc: Runs,
    media_asset_id: uuid.UUID | None = None,
    type: PredictionType | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[PredictionOut]:
    return await svc.predictions(
        ctx,
        run_id,
        media_id=media_asset_id,
        type_=type,
        cursor=decode_cursor(cursor),
        limit=limit,
    )


@router.post("/model-runs/{run_id}/cancel", summary="Request cancellation of a model run")
async def cancel_model_run(
    run_id: uuid.UUID, ctx: CanRun, svc: Runs, rid: RequestId
) -> ModelRunOut:
    return await svc.cancel(ctx, run_id, rid)


@router.post(
    "/model-runs/{run_id}/reconcile",
    summary="Repair a run whose job ended without updating its chunk (reads never write)",
)
async def reconcile_model_run(run_id: uuid.UUID, ctx: CanRun, svc: Runs) -> ModelRunOut:
    return await svc.reconcile(ctx, run_id)


@router.post(
    "/model-runs/{run_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a new run over this run's failed or cancelled media (Idempotency-Key required)",
)
async def retry_model_run(
    request: Request,
    run_id: uuid.UUID,
    ctx: CanRun,
    svc: Runs,
    rid: RequestId,
    idempotency_key: IdempotencyKey = None,
) -> ModelRunOut:
    return await svc.retry(
        ctx, run_id, idempotency_key=idempotency_key, path=request.url.path, rid=rid
    )


@router.get("/predictions/{prediction_id}", summary="Get one prediction and its current review")
async def get_prediction(prediction_id: uuid.UUID, ctx: CanRead, svc: Runs) -> PredictionOut:
    return await svc.prediction(ctx, prediction_id)


@router.get(
    "/predictions/{prediction_id}/mask",
    summary="Download a prediction's segmentation mask PNG",
    responses={200: {"content": {"image/png": {}}}},
)
async def get_prediction_mask(prediction_id: uuid.UUID, ctx: CanRead, svc: Runs) -> Response:
    png = await svc.prediction_mask(ctx, prediction_id)
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )
