"""واتساب وماسنجر: قراءة الـ webhook وإرسال الردود."""
import hashlib
import hmac
from collections import namedtuple

import requests

from . import config

# kind: user = رسالة عميل، staff = رد كتبه حد من المحل بنفسه، send_failed = فشل توصيل
Event = namedtuple("Event", "kind channel user_id name ext_id text at")
MEDIA = {"image": "صورة", "audio": "رسالة صوتية", "video": "فيديو", "document": "ملف", "file": "ملف",
         "sticker": "ملصق", "location": "موقع", "contacts": "جهة اتصال"}


class SendError(RuntimeError):
    pass


def valid_signature(body, header):
    if not config.META_APP_SECRET or not header:
        return False
    want = "sha256=" + hmac.new(config.META_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want.encode(), header.encode())


def _media(kind, caption=""):
    return f"[أرسل {MEDIA.get(kind, 'محتوى غير مدعوم')}]" + (f" {caption}" if caption else "")


def _wa_text(m):
    kind = m.get("type", "")
    if kind == "text":
        return m["text"]["body"]
    if kind == "button":
        return m["button"]["text"]
    if kind == "interactive":
        i = m["interactive"]
        return i.get(i.get("type"), {}).get("title") or _media(kind)
    return _media(kind, (m.get(kind) or {}).get("caption", "") if isinstance(m.get(kind), dict) else "")


def _whatsapp(entry):
    for change in entry.get("changes", []):
        v = change.get("value", {})
        if v.get("metadata", {}).get("phone_number_id") != config.WHATSAPP_PHONE_ID:
            continue
        names = {c.get("wa_id"): c.get("profile", {}).get("name", "") for c in v.get("contacts", [])}
        for m in v.get("messages", []):
            if m.get("type") in ("reaction", "system") or not m.get("from"):
                continue
            yield Event("user", "whatsapp", m["from"], names.get(m["from"], ""), m["id"], _wa_text(m),
                        float(m["timestamp"]))
        # ردود صاحب المحل من تطبيق واتساب بيزنس (في وضع Coexistence)
        for m in v.get("message_echoes", []):
            yield Event("staff", "whatsapp", m["to"], "", m["id"], _wa_text(m), float(m["timestamp"]))
        for s in v.get("statuses", []):
            if s.get("status") == "failed":
                codes = ",".join(str(e.get("code")) for e in s.get("errors", []))
                yield Event("send_failed", "whatsapp", s.get("recipient_id", ""), "", s["id"], codes,
                            float(s["timestamp"]))


def _messenger(entry):
    if str(entry.get("id")) != config.PAGE_ID:
        return
    for e in entry.get("messaging", []):
        at = e.get("timestamp", 0) / 1000
        if "postback" in e:
            p = e["postback"]
            yield Event("user", "messenger", e["sender"]["id"], "",
                        p.get("mid") or f"pb:{e['sender']['id']}:{at}", p.get("title", ""), at)
        m = e.get("message")
        if not m or m.get("is_deleted"):
            continue
        text = " ".join([m["text"]] if m.get("text") else
                        [_media(a.get("type")) for a in m.get("attachments", [])]) or _media("")
        if m.get("is_echo"):
            if str(m.get("app_id", "")) != config.META_APP_ID:  # مش رد البوت نفسه
                yield Event("staff", "messenger", e["recipient"]["id"], "", m["mid"], text, at)
        else:
            yield Event("user", "messenger", e["sender"]["id"], "", m["mid"], text, at)


def parse(payload):
    reader = {"whatsapp_business_account": _whatsapp, "page": _messenger}.get(payload.get("object"))
    return [ev for entry in payload.get("entry", []) for ev in reader(entry)] if reader else []


def send(channel, user_id, text):
    if channel == "whatsapp":
        url, token = f"{config.GRAPH_URL}/{config.WHATSAPP_PHONE_ID}/messages", config.WHATSAPP_TOKEN
        body = {"messaging_product": "whatsapp", "to": user_id, "type": "text", "text": {"body": text[:4096]}}
    else:
        url, token = f"{config.GRAPH_URL}/{config.PAGE_ID}/messages", config.PAGE_TOKEN
        body = {"recipient": {"id": user_id}, "messaging_type": "RESPONSE", "message": {"text": text[:2000]}}
    try:
        r = requests.post(url, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        raise SendError(type(e).__name__) from None
    if not r.ok:
        err = data.get("error", {})
        raise SendError(f"HTTP {r.status_code} code={err.get('code')} {err.get('message', '')}")
    return data["messages"][0]["id"] if channel == "whatsapp" else data.get("message_id")
