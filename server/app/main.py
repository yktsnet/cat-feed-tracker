import logging
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo
from fastapi import FastAPI
from apscheduler.schedulers.background import BackgroundScheduler
from app.api import events, webhook
from app.line.notify import send_scheduled_notify, send_alert_if_needed
from app.config import NOTIFY_SLOTS, TZ_NAME

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

scheduler = BackgroundScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Scheduled notifications (register the local times of NOTIFY_SLOTS, interpreted in TIMEZONE)
    tz = ZoneInfo(TZ_NAME)
    for idx, (hour, minute) in enumerate(NOTIFY_SLOTS):
        scheduler.add_job(
            send_scheduled_notify, "cron",
            hour=hour, minute=minute,
            timezone=tz,
            args=[idx],
        )
    # Check the limit alert (every 5 minutes)
    scheduler.add_job(send_alert_if_needed, "interval", minutes=5)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="cat-feed-tracker", version="0.2.0", lifespan=lifespan)

app.include_router(events.router,  prefix="/api")
app.include_router(webhook.router, prefix="/api")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
