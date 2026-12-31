"""الإعدادات كلها بتيجي من متغيرات البيئة. ممنوع كتابة أي مفتاح في الكود."""
import os
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).parent
CAIRO = ZoneInfo("Africa/Cairo")


def env(name, default=""):
    return os.environ.get(name, default).strip()


CLAUDE_MODEL = env("CLAUDE_MODEL", "claude-opus-5-6")

META_APP_ID = env("META_APP_ID")
META_APP_SECRET = env("META_APP_SECRET")
META_VERIFY_TOKEN = env("META_VERIFY_TOKEN")
GRAPH_URL = "https://graph.facebook.com/" + env("GRAPH_VERSION", "v26.0")
WHATSAPP_TOKEN = env("WHATSAPP_TOKEN")
WHATSAPP_PHONE_ID = env("WHATSAPP_PHONE_ID")
PAGE_ID = env("PAGE_ID")
PAGE_TOKEN = env("PAGE_TOKEN")

TELEGRAM_TOKEN = env("TELEGRAM_TOKEN")
OWNER_CHAT_ID = env("TELEGRAM_OWNER_CHAT_ID")

DB_PATH = env("DB_PATH", str(BASE / "data" / "bot.db"))
SHOP_INFO = Path(env("SHOP_INFO_PATH", str(BASE / "shop_info.md")))
PRICES_URL = env(
    "PRICES_URL",
    "https://raw.githubusercontent.com/engandrewmamdouh-design/mamdouh-gold-price/main/gold_prices.json",
)
PRICE_MAX_AGE_HOURS = float(env("PRICE_MAX_AGE_HOURS", "3"))

REPORT_HOUR = int(env("REPORT_HOUR", "22"))          # بتوقيت القاهرة
HUMAN_PAUSE_HOURS = float(env("HUMAN_PAUSE_HOURS", "3"))  # سكوت البوت بعد رد حد من المحل
DAILY_REPLY_LIMIT = int(env("DAILY_REPLY_LIMIT", "40"))   # لكل عميل
SETTLE_SECONDS = float(env("SETTLE_SECONDS", "4"))   # يستنى العميل يخلص كتابة
