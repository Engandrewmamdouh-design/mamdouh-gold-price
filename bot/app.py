"""السيرفر: يستقبل رسائل Meta، يرد على العملاء، ويكلم صاحب المحل على تليجرام."""
import asyncio
import hmac
import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Request, Response

from . import brain, channels, config, report, telegram
from .store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("bot")
DAY = 86400
FOREVER = 9e12

HELP = """أوامر البوت:
/report - تقرير آخر 24 ساعة
/stop 12 - البوت يسكت مع العميل رقم 12
/resume 12 - يرجع يرد عليه
/stopall - إيقاف الرد على كل العملاء
/resumeall - تشغيله تاني
أو اكتب أي سؤال عادي وهرد عليك."""


def ingest(store, events):
    for ev in events:
        if ev.kind == "send_failed":
            # إعادة إرسال نفس الإشعار ما تعملش تنبيه تاني
            if store.get("fail:" + ev.ext_id) == "":
                store.set("fail:" + ev.ext_id, 1)
                telegram.notify(f"⚠️ رد ما وصلش للعميل +{ev.user_id} على واتساب (كود {ev.text}).")
            continue
        chat = store.chat(ev.channel, ev.user_id, ev.name)
        if ev.kind == "staff":
            if store.add_message(chat["id"], "staff", ev.text, ev.ext_id, ev.at):
                store.human_took_over(chat["id"], ev.at + config.HUMAN_PAUSE_HOURS * 3600)
        elif ev.text:
            store.add_message(chat["id"], "user", ev.text, ev.ext_id, ev.at, pending=True)


def alert(chat, title, detail=""):
    telegram.notify(f"{title}\n👤 {report.who(chat)}\n{detail}\nلإيقاف البوت معاه: /stop {chat['id']}")


def paused(store, chat_id):
    return store.get("stopall") == "1" or store.get_chat(chat_id)["paused_until"] > time.time()


def reply_to(store, chat):
    """يرد على كل الرسائل المعلقة لعميل واحد برد واحد."""
    cid, last_id, now = chat["id"], chat["last_id"], time.time()
    if paused(store, cid):
        store.clear_pending(cid, last_id)
        return
    if now - chat["last_at"] > 23 * 3600:  # Meta بتقفل الرد العادي بعد 24 ساعة
        store.clear_pending(cid, last_id)
        alert(chat, "⚠️ رسالة قديمة ما اتردش عليها، تابعها بنفسك")
        return
    if store.replies_since(cid, now - DAY) >= config.DAILY_REPLY_LIMIT:
        store.human_took_over(cid, now + DAY)
        alert(chat, "⚠️ العميل عدّى الحد اليومي للردود والبوت سكت معاه 24 ساعة")
        return
    try:
        result = brain.answer_customer([m for m in store.history(cid) if m["id"] <= last_id])
        if paused(store, cid):  # حد من المحل رد أثناء ما البوت بيفكر
            store.clear_pending(cid, last_id)
            return
        ext_id = channels.send(chat["channel"], chat["user_id"], result["reply"])
    except Exception as e:
        attempts = store.failed(cid, now)
        log.error("reply failed chat=%s attempt=%s: %s", cid, attempts, type(e).__name__)
        if attempts >= 3:
            store.clear_pending(cid, last_id)
            store.reset_attempts(cid)
            detail = str(e) if isinstance(e, (channels.SendError, brain.BrainError)) else type(e).__name__
            alert(chat, "🚨 البوت ما عرفش يرد بعد 3 محاولات، رد بنفسك", detail)
        return
    store.clear_pending(cid, last_id)
    store.reset_attempts(cid)
    store.add_message(cid, "bot", result["reply"], ext_id)
    store.add_turn(cid, result)
    if result["needs_human"]:
        alert(chat, "🔔 عميل محتاجك", f"السؤال: {result['question_summary']}\nالسبب: {result['handoff_reason']}\n"
                                     f"رد البوت: {result['reply']}")


def maybe_report(store, now=None):
    now = now or datetime.now(config.CAIRO)
    today = now.strftime("%Y-%m-%d")
    if now.hour < config.REPORT_HOUR or store.get("report_day") == today:
        return
    end = now.timestamp()
    if end < float(store.get("report_retry", 0)):
        return
    if telegram.notify(report.build(store, float(store.get("report_until", end - DAY)), end)):
        store.set("report_day", today)
        store.set("report_until", end)
    else:
        store.set("report_retry", end + 600)


def owner_command(store, text):
    cmd, _, arg = text.strip().partition(" ")
    now = time.time()
    if cmd in ("/start", "/help"):
        return HELP
    if cmd == "/report":
        return report.build(store, now - DAY, now)
    if cmd in ("/stopall", "/resumeall"):
        store.set("stopall", int(cmd == "/stopall"))
        return "تم إيقاف الرد على كل العملاء." if cmd == "/stopall" else "البوت رجع يرد على العملاء."
    if cmd in ("/stop", "/resume"):
        chat = store.get_chat(int(arg)) if arg.strip().isdecimal() else None
        if not chat:
            return "اكتب رقم المحادثة الموجود في التنبيه، مثال: /stop 12"
        store.q("UPDATE chats SET paused_until=? WHERE id=?", FOREVER if cmd == "/stop" else 0, chat["id"])
        return f"{'البوت سكت مع' if cmd == '/stop' else 'البوت رجع يرد على'} {report.who(chat)}"
    if cmd.startswith("/"):
        return HELP
    return brain.answer_owner(text, report.transcript(store, now - DAY, now))


def handle_telegram(store, update):
    msg = update.get("message") or {}
    chat = msg.get("chat", {})
    if chat.get("type") != "private" or not msg.get("text"):
        return
    chat_id = str(chat["id"])
    if not config.OWNER_CHAT_ID:
        telegram.notify(f"رقم حسابك هو {chat_id}\nحطه في TELEGRAM_OWNER_CHAT_ID وشغّل البوت تاني.", chat_id)
        return
    if chat_id != config.OWNER_CHAT_ID:
        return
    try:
        answer = owner_command(store, msg["text"])
    except Exception as e:
        log.error("owner command failed: %s", type(e).__name__)
        answer = "حصلت مشكلة ومقدرتش أرد. جرّب تاني كمان شوية."
    telegram.notify(answer)


def customers_loop(store, stop):
    while not stop.wait(1):
        try:
            for chat in store.due_chats(time.time(), config.SETTLE_SECONDS):
                reply_to(store, chat)
        except Exception:
            log.exception("customers loop")


def report_loop(store, stop):
    while not stop.wait(30):
        try:
            maybe_report(store)
        except Exception:
            log.exception("report loop")


def telegram_loop(store, stop):
    offset = 0
    while not stop.is_set():
        updates = telegram.call("getUpdates", http_timeout=40, offset=offset, timeout=25,
                                allowed_updates=["message"])
        if updates is None:
            stop.wait(10)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            try:
                handle_telegram(store, u)
            except Exception:
                log.exception("telegram update")


def create_app(store=None, background=True):
    store = store or Store(config.DB_PATH)
    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(_):
        if background:
            loops = [customers_loop, report_loop] + ([telegram_loop] if config.TELEGRAM_TOKEN else [])
            for loop in loops:
                threading.Thread(target=loop, args=(store, stop), daemon=True).start()
        yield
        stop.set()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/webhook")
    def verify(request: Request):
        p = request.query_params
        token = p.get("hub.verify_token", "")
        if config.META_VERIFY_TOKEN and p.get("hub.mode") == "subscribe" and hmac.compare_digest(
                token.encode(), config.META_VERIFY_TOKEN.encode()):
            return Response(p.get("hub.challenge", ""), media_type="text/plain")
        return Response(status_code=403)

    @app.post("/webhook")
    async def receive(request: Request):
        body = await request.body()
        if not channels.valid_signature(body, request.headers.get("x-hub-signature-256")):
            return Response(status_code=403)
        try:
            events = channels.parse(json.loads(body))
        except (ValueError, KeyError, TypeError, AttributeError):
            log.exception("unreadable webhook")  # 200 عشان Meta ما تفضلش تعيده
            return {"ok": True}
        # بنحفظ الأول وبعدين نرد 200، فلو السيرفر وقع الرسالة ما تضيعش
        await asyncio.to_thread(ingest, store, events)
        return {"ok": True}

    return app
