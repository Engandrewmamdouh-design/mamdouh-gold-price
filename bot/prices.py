"""أسعار الذهب من آي صاغة مباشرة، و gold_prices.json احتياطي. السعر القديم ما بيتقالش للعميل.

مش معتمدين على gold_prices.json لوحده لأن جدولة GitHub بتتأخر ساعات عن الـ 30 دقيقة المكتوبة.
"""
import logging
import time
from datetime import datetime, timedelta, timezone

import requests

import gold_price_scraper as scraper

from . import config

log = logging.getLogger("prices")
# gold_price_scraper.py بيكتب الوقت على UTC+2 ثابت صيف وشتا، فلازم نقراه بنفس الطريقة
SCRAPER_TZ = timezone(timedelta(hours=2))
UNAVAILABLE = ("أسعار الذهب المحدثة غير متاحة الآن. لا تذكر أي سعر، حتى لو ظهر سعر سابقًا في المحادثة. "
               "اعتذر للعميل وقل إن المحل سيؤكد له السعر، واجعل needs_human = true.")
_cache = {"at": 0.0, "data": None}


def describe(data, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        updated = datetime.strptime(data["updated_at"], "%Y-%m-%d %H:%M").replace(tzinfo=SCRAPER_TZ)
        if now - updated > timedelta(hours=config.PRICE_MAX_AGE_HOURS):
            return UNAVAILABLE
        lines = [f"- {k}: العميل يشتري بـ {v['sell']} | العميل يبيع بـ {v['buy'] or 'غير متاح'}"
                 for k, v in data["prices"].items() if v["sell"]]
    except (KeyError, TypeError, ValueError):
        return UNAVAILABLE
    if not lines:
        return UNAVAILABLE
    stamp = updated.astimezone(config.CAIRO).strftime("%Y-%m-%d %H:%M")
    return ("أسعار السوق الاسترشادية (الأعيرة للجرام، بدون مصنعية)، آخر تحديث "
            f"{stamp} بتوقيت القاهرة:\n" + "\n".join(lines))


def _scrape():
    found = scraper.fetch_gold_prices()
    if not found.get("عيار 21", {}).get("sell"):
        raise ValueError("no 21k price")
    return {"updated_at": datetime.now(SCRAPER_TZ).strftime("%Y-%m-%d %H:%M"), "prices": found}


def _published():
    r = requests.get(config.PRICES_URL, timeout=10)
    r.raise_for_status()
    return r.json()


def current():
    if time.time() - _cache["at"] > 600:
        _cache["at"] = time.time()
        for source in (_scrape, _published):
            try:
                data = source()
            except Exception as e:  # أي عطل في الموقع ما يوقفش الرد على العميل
                log.warning("prices %s failed: %s", source.__name__, type(e).__name__)
                continue
            # الاحتياطي ما يمسحش سعر أحدث منه
            if not _cache["data"] or data.get("updated_at", "") > _cache["data"]["updated_at"]:
                _cache["data"] = data
            break
    return describe(_cache["data"])
