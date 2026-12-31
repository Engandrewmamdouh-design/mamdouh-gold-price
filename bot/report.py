"""تقرير أسئلة العملاء."""
import logging
from collections import Counter
from datetime import datetime

from . import brain, config

log = logging.getLogger("report")
CHANNEL = {"whatsapp": "واتساب", "messenger": "ماسنجر"}
CATEGORY = {"gold_price": "سعر الذهب", "product": "منتجات", "workmanship": "المصنعية", "sell_gold": "بيع ذهب للمحل",
            "location_hours": "العنوان والمواعيد", "order_or_reservation": "شراء أو حجز", "repair": "تصليح",
            "complaint": "شكاوى", "greeting": "سلام وتحية", "other": "أخرى"}


def who(row):
    contact = f"+{row['user_id']}" if row["channel"] == "whatsapp" else ""
    return f"{' '.join(x for x in (row['name'], contact) if x) or 'عميل'} ({CHANNEL[row['channel']]})"


def clock(ts):
    return datetime.fromtimestamp(ts, config.CAIRO).strftime("%d/%m %H:%M")


def transcript(store, start, end, limit=400):
    rows = store.q("SELECT m.*, c.name, c.channel, c.user_id FROM messages m JOIN chats c ON c.id=m.chat_id "
                   "WHERE m.at>? AND m.at<=? ORDER BY m.id DESC LIMIT ?", start, end, limit)[::-1]
    role = {"user": "العميل", "bot": "البوت", "staff": "المحل"}
    # أرقام التليفونات ما بتتبعتش للنموذج، رقم المحادثة كفاية
    return "\n".join(f"[{clock(r['at'])}] محادثة {r['chat_id']} {r['name']} - {role[r['role']]}: {r['text']}"
                     for r in rows)


def build(store, start, end):
    turns = store.turns_between(start, end)
    head = f"📊 تقرير مجوهرات ممدوح\nمن {clock(start)} إلى {clock(end)}\n"
    if not turns:
        return head + "\nمفيش أسئلة رد عليها البوت في الفترة دي."
    out = [head, f"👥 العملاء: {len({t['chat_id'] for t in turns})}   💬 الأسئلة: {len(turns)}"]
    out += [f"  {CHANNEL[c]}: {n}" for c, n in Counter(t["channel"] for t in turns).most_common()]
    out += ["", "📌 الناس سألت عن إيه:"]
    out += [f"  {CATEGORY.get(c, c)}: {n}" for c, n in Counter(t["category"] for t in turns).most_common()]
    try:
        out += ["", "🧠 الملخص:", brain.summarize_day(transcript(store, start, end))]
    except Exception as e:  # التقرير بالأرقام أهم من الملخص
        log.warning("summary failed: %s", type(e).__name__)
        out += ["", "🧠 الملخص مش متاح المرة دي."]
    if any(t["needs_human"] for t in turns):
        out += ["", "🔔 محتاجين متابعة منك:"]
        out += [f"• {who(t)}: {t['question']} ({t['reason']})" for t in turns if t["needs_human"]]
    missing = sorted({t["missing_info"] for t in turns if t["missing_info"]})
    if missing:
        out += ["", "❓ معلومات ناقصة ضيفها في shop_info.md:"] + [f"• {m}" for m in missing]
    out += ["", "📝 كل الأسئلة:"] + [f"• {clock(t['at'])} {who(t)}: {t['question']}" for t in turns]
    return "\n".join(out)
