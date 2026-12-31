"""قناة صاحب المحل الخاصة. الأخطاء بتتسجل من غير الرابط لأن فيه التوكن."""
import logging

import requests

from . import config

log = logging.getLogger("telegram")


def call(method, http_timeout=20, **params):
    if not config.TELEGRAM_TOKEN:
        return None
    try:
        r = requests.post(f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/{method}",
                          json=params, timeout=http_timeout)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        log.warning("%s failed: %s", method, type(e).__name__)
        return None
    if not data.get("ok"):
        log.warning("%s refused: %s", method, data.get("description"))
        return None
    return data["result"]


def chunks(text, size=3900):
    out = ""
    for line in text.split("\n"):
        while len(line) > size:
            if out:
                yield out
                out = ""
            yield line[:size]
            line = line[size:]
        if len(out) + len(line) + 1 > size:
            yield out
            out = ""
        out = f"{out}\n{line}" if out else line
    if out:
        yield out


def notify(text, chat_id=None):
    """بترجع True لو كل الأجزاء وصلت."""
    chat_id = chat_id or config.OWNER_CHAT_ID
    return bool(chat_id) and all([call("sendMessage", chat_id=chat_id, text=c) is not None for c in chunks(text)])
