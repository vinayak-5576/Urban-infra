import asyncio
import logging
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from backend.app.core.deps import require_roles
from backend.app.core.rate_limit import rate_limiter
from backend.app.db.models import User
from backend.app.schemas.live_lab import (
    LiveLabConfigIn,
    LiveLabManualReportIn,
    LiveLabNetworkInfoOut,
    LiveLabProcessingEntryOut,
    LiveLabStateOut,
    LiveLabStepOut,
    LiveLabStreamStartIn,
)
from backend.app.services.live_lab import live_lab_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/live-lab", tags=["Live Lab (Stage S8)"])

_ALLOWED_ROLES = ["zone_head", "admin"]


def _actor_key(request: Request, user: User) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{user.id}:{ip}"


@router.get("/state", response_model=LiveLabStateOut)
def read_live_lab_state(
    request: Request,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_state", _actor_key(request, current_user), limit=120, window_seconds=60.0)
    return live_lab_manager.get_state()


@router.get("/network-info", response_model=LiveLabNetworkInfoOut)
def read_live_lab_network_info(
    request: Request,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_state", _actor_key(request, current_user), limit=120, window_seconds=60.0)
    return live_lab_manager.get_network_info()


@router.get("/events")
async def stream_live_lab_events(
    request: Request,
    tab_id: Optional[str] = Query(default=None, max_length=64),
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    actor = _actor_key(request, current_user)
    rate_limiter.check_and_record("live_lab_stream_connect", actor, limit=25, window_seconds=60.0)
    rate_limiter.acquire_stream_slot(actor, max_concurrent=5)

    sub_id = tab_id or str(uuid.uuid4())
    queue = live_lab_manager.subscribe(sub_id)

    async def event_generator():
        try:
            yield f"event: stream_status\ndata: {live_lab_manager.get_state().model_dump_json(include={'running', 'speed', 'traffic_exposure_enabled', 'events_emitted', 'event_cap', 'active_subscribers'})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            await live_lab_manager.unsubscribe(sub_id)
            rate_limiter.release_stream_slot(actor)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/stream/start")
async def start_live_lab_stream(
    request: Request,
    payload: LiveLabStreamStartIn = LiveLabStreamStartIn(),
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_stream", _actor_key(request, current_user), limit=30, window_seconds=60.0)
    try:
        return await live_lab_manager.start_stream(seed=payload.seed, speed=payload.speed, actor_user_id=current_user.id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Live Lab start_stream error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Live Lab pipeline error ({type(exc).__name__}): {exc}",
        ) from exc


@router.post("/stream/pause")
async def pause_live_lab_stream(
    request: Request,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_stream", _actor_key(request, current_user), limit=30, window_seconds=60.0)
    return await live_lab_manager.pause_stream()


@router.post("/stream/tab-closed")
async def notify_tab_closed(
    tab_id: str = Query(..., max_length=64),
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    remaining = await live_lab_manager.unsubscribe(tab_id)
    return {"unsubscribed": True, "active_subscribers": remaining}


@router.post("/stream/step", response_model=LiveLabStepOut)
async def step_live_lab_pipeline(
    request: Request,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_stream", _actor_key(request, current_user), limit=60, window_seconds=60.0)
    try:
        return await live_lab_manager.step_once(actor_user_id=current_user.id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Live Lab step_once error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Live Lab pipeline error ({type(exc).__name__}): {exc}",
        ) from exc


@router.post("/stream/config")
async def configure_live_lab_stream(
    request: Request,
    payload: LiveLabConfigIn,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_stream", _actor_key(request, current_user), limit=30, window_seconds=60.0)
    return await live_lab_manager.update_config(
        speed=payload.speed,
        traffic_exposure_enabled=payload.traffic_exposure_enabled,
    )


@router.post("/reports", response_model=LiveLabProcessingEntryOut)
async def submit_live_lab_manual_report(
    request: Request,
    payload: LiveLabManualReportIn,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_input", _actor_key(request, current_user), limit=15, window_seconds=60.0)
    try:
        return await live_lab_manager.process_manual_report(
            description=payload.description,
            category_id=payload.category_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            actor_user_id=current_user.id,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Live Lab submit_manual_report error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Live Lab pipeline error ({type(exc).__name__}): {exc}",
        ) from exc


@router.post("/reset")
async def reset_live_lab(
    request: Request,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    rate_limiter.check_and_record("live_lab_stream", _actor_key(request, current_user), limit=15, window_seconds=60.0)
    try:
        return await live_lab_manager.reset()
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Live Lab reset error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Live Lab pipeline error ({type(exc).__name__}): {exc}",
        ) from exc
