from contextlib import asynccontextmanager
import os
import re
from typing import List, Optional
from fastapi import FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

try:
    from .models import (
        LotteryTypeInfo,
        DrawDetail,
        TicketCheckRequest,
        TicketCheckResponse,
    )
    from .storage import (
        LOTTERY_TYPES,
        get_all_draws,
        get_draw_by_id,
        get_latest_draw,
        get_storage_mode,
        init_storage,
    )
    from .checker import verify_ticket, normalize_ticket
    from .scraper import sync_official_draws
except ImportError:
    from models import (
        LotteryTypeInfo,
        DrawDetail,
        TicketCheckRequest,
        TicketCheckResponse,
    )
    from storage import (
        LOTTERY_TYPES,
        get_all_draws,
        get_draw_by_id,
        get_latest_draw,
        get_storage_mode,
        init_storage,
    )
    from checker import verify_ticket, normalize_ticket
    from scraper import sync_official_draws


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_storage()
    yield


app = FastAPI(
    title="Kerala Lottery Checker API",
    description="API for checking Kerala lottery tickets, draw results, and live OCR/Barcode scanning integration",
    version="1.1.0",
    lifespan=lifespan,
)

# Enable CORS for frontend Vite dev server and deployed web clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
@app.get("/api")
def read_root():
    return {
        "service": "Kerala Lottery Checker API",
        "status": "online",
        "storage": get_storage_mode(),
        "endpoints": [
            "/api/lotteries",
            "/api/draws",
            "/api/draws/latest",
            "/api/draws/{draw_id}",
            "/api/check-ticket",
            "/api/sync-results",
            "/api/cron/sync-results",
        ],
    }


@app.get("/api/lotteries", response_model=List[LotteryTypeInfo])
def list_lotteries():
    """Returns list of weekly lottery types, bumper lotteries, schedules and ticket prices."""
    return LOTTERY_TYPES


@app.get("/api/draws", response_model=List[DrawDetail])
def list_draws(limit: int = Query(20, ge=1, le=100)):
    """Lists recent lottery draws."""
    draws = get_all_draws()
    return draws[:limit]


@app.get("/api/draws/latest", response_model=DrawDetail)
def latest_draw():
    """Returns the most recent lottery draw results."""
    draw = get_latest_draw()
    if not draw:
        raise HTTPException(status_code=404, detail="No lottery draws found.")
    return draw


@app.get("/api/draws/{draw_id}", response_model=DrawDetail)
def draw_by_id(draw_id: str):
    """Fetches details and winning numbers for a specific draw code (e.g. SK-81, SS-549)."""
    draw = get_draw_by_id(draw_id)
    if not draw:
        raise HTTPException(status_code=404, detail=f"Draw '{draw_id}' not found.")
    return draw


@app.post("/api/check-ticket", response_model=TicketCheckResponse)
def check_ticket(req: TicketCheckRequest):
    """
    Checks a ticket series (e.g. 'MG') and 6-digit number (e.g. '555248')
    against the requested draw (or defaults to the latest draw when none is specified).
    """
    draw: Optional[DrawDetail] = None

    if req.draw_id:
        draw = get_draw_by_id(req.draw_id)
        if not draw:
            raise HTTPException(status_code=404, detail=f"Draw '{req.draw_id}' not found.")
    elif req.lottery_name:
        all_draws = get_all_draws()
        for d in all_draws:
            if req.lottery_name.strip().lower() in d.lottery_name.lower():
                draw = d
                break
        if not draw:
            raise HTTPException(
                status_code=404,
                detail=f"No draw found for lottery '{req.lottery_name}'.",
            )
    else:
        draw = get_latest_draw()

    if not draw:
        raise HTTPException(status_code=404, detail="No matching lottery draw found to check against.")

    raw_series = req.series.strip().upper()
    raw_digits = re.sub(r"\s+", "", req.number.strip())
    if not re.fullmatch(r"[A-Z]{2}", raw_series):
        raise HTTPException(status_code=400, detail="Series code must be exactly 2 letters (e.g. MG).")
    if not re.fullmatch(r"\d{6}", raw_digits):
        raise HTTPException(status_code=400, detail="Ticket number must contain exactly 6 numeric digits.")

    norm_series, norm_num = normalize_ticket(raw_series, raw_digits)
    return verify_ticket(draw, norm_series, norm_num)


@app.post("/api/sync-results")
def sync_results(max_draws: int = Query(7, ge=1, le=20), force: bool = Query(False)):
    """Trigger scraper to fetch fresh official results from statelottery.kerala.gov.in."""
    return sync_official_draws(max_detailed=max_draws, force_refresh=force)


@app.get("/api/cron/sync-results")
def cron_sync_results(authorization: Optional[str] = Header(None)):
    """
    Daily scheduled sync endpoint triggered by Vercel Schedules.
    Requires CRON_SECRET Authorization Bearer header.
    """
    cron_secret = os.getenv("CRON_SECRET", "").strip()
    if not cron_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CRON_SECRET is not configured on the server.",
        )
    if authorization != f"Bearer {cron_secret}":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized cron request.",
        )

    result = sync_official_draws(max_detailed=7, force_refresh=False)
    result["storage"] = get_storage_mode()
    return result


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
