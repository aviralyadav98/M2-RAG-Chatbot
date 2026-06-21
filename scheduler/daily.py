import logging
import os
from dotenv import load_dotenv
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

load_dotenv()
from ingestion.run import run_ingestion

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# 10:00 AM IST = 04:30 UTC  (IST is UTC+5:30)
HOUR   = int(os.getenv("INGESTION_HOUR_UTC",   "4"))
MINUTE = int(os.getenv("INGESTION_MINUTE_UTC", "30"))


def scheduled_job():
    logger.info("Scheduled ingestion triggered")
    try:
        summary = run_ingestion()
        logger.info(f"Ingestion done: {summary}")
    except Exception as e:
        logger.error(f"Ingestion failed: {e}", exc_info=True)


def start_scheduler():
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        scheduled_job,
        trigger=CronTrigger(hour=HOUR, minute=MINUTE),
        id="daily_ingestion",
        replace_existing=True,
    )
    logger.info(
        f"Scheduler ready — fires daily at {HOUR:02d}:{MINUTE:02d} UTC "
        f"(10:00 AM IST)"
    )
    scheduler.start()


if __name__ == "__main__":
    start_scheduler()
