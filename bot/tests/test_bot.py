import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from bot import app, brain, channels, config, prices, report, telegram
from bot.store import Store


@pytest.fixture
def env(monkeypatch):
    for k, v in dict(META_APP_SECRET="s", META_APP_ID="77", META_VERIFY_TOKEN="v", WHATSAPP_PHONE_ID="P",
                     PAGE_ID="G", OWNER_CHAT_ID="1", SETTLE_SECONDS=0).items():
        monkeypatch.setattr(config, k, v)
    e = type("Env", (), {})()
    e.store, e.sent, e.told = Store(":memory:"), [], []
    e.result = dict(reply="أهلا", category="gold_price", question_summary="سعر 21", needs_human=False,
                    handoff_reason="", missing_info="")
    monkeypatch.setattr(channels, "send", lambda *a: e.sent.append(a) or f"out{len(e.sent)}")
    monkeypatch.setattr(telegram, "notify", lambda t, c=None: e.told.append((t, c)) or True)
    monkeypatch.setattr(brain, "answer_customer", lambda h: e.result)
    monkeypatch.setattr(brain, "summarize_day", lambda t: "ملخص")
    e.http = TestClient(app.create_app(e.store, background=False))

    def post(payload, secret="s"):
        body = json.dumps(payload).encode()
        sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return e.http.post("/webhook", content=body, headers={"x-hub-signature-256": sig}).status_code
    e.post = post

    def run():
        for c in e.store.due_chats(time.time() + 1, 0):
            app.reply_to(e.store, c)
    e.run = run
    return e


def wa(mid="m1", text="سعر عيار 21؟", at=None, **value):
    value = value or {"contacts": [{"wa_id": "201", "profile": {"name": "منى"}}], "messages": [
        {"from": "201", "id": mid, "timestamp": str(int(at or time.time())), "type": "text", "text": {"body": text}}]}
    return {"object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"metadata": {"phone_number_id": "P"}, **value}}]}]}


def page(**message):
    s, r = ("G", "U") if message.get("is_echo") else ("U", "G")
    return {"object": "page", "entry": [{"id": "G", "messaging": [
        {"sender": {"id": s}, "recipient": {"id": r}, "timestamp": time.time() * 1000, "message": message}]}]}


def test_signature_and_verify(env):
    assert env.post(wa(), secret="bad") == 403
    assert env.http.post("/webhook", content=b"{}").status_code == 403
    q = {"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "42"}
    assert env.http.get("/webhook", params=q).text == "42"
    assert env.http.get("/webhook", params={**q, "hub.verify_token": "x"}).status_code == 403


def test_one_reply_for_burst_and_redelivery(env):
    env.post(wa("m1")); env.post(wa("m1")); env.post(wa("m2", "وعيار 18؟"))
    env.run(); env.run()
    assert env.sent == [("whatsapp", "201", "أهلا")]
    assert len(env.store.history(1)) == 3


def test_handoff_alert(env):
    env.result["needs_human"] = True
    env.post(page(mid="a", text="عاوز احجز")); env.run()
    assert env.sent[0][:2] == ("messenger", "U") and "محتاجك" in env.told[0][0]


def test_staff_reply_silences_bot_but_own_echo_does_not(env):
    env.post(page(mid="a", text="hi")); env.post(page(mid="b", text="أنا ممدوح", is_echo=True)); env.run()
    assert env.sent == []
    env.store.q("UPDATE chats SET paused_until=0")
    env.post(page(mid="c", text="x", is_echo=True, app_id=77)); env.post(page(mid="d", text="hi")); env.run()
    assert len(env.sent) == 1


def test_whatsapp_app_echo_silences_bot(env):
    env.post(wa())
    env.post(wa(message_echoes=[{"to": "201", "id": "e", "timestamp": str(int(time.time())), "type": "text",
                                 "text": {"body": "معاك ممدوح"}}]))
    env.run()
    assert env.sent == []


def test_staff_reply_while_thinking(env, monkeypatch):
    def slow(_):
        env.post(page(mid="z", text="معاك", is_echo=True))
        return env.result
    monkeypatch.setattr(brain, "answer_customer", slow)
    env.post(page(mid="a", text="hi")); env.run()
    assert env.sent == []


def test_failures_retry_then_alert(env, monkeypatch):
    def boom(_):
        raise brain.BrainError("stop_reason=refusal")
    monkeypatch.setattr(brain, "answer_customer", boom)
    env.post(wa())
    for _ in range(3):
        env.run(); env.store.q("UPDATE chats SET next_try=0")
    assert len(env.told) == 1 and "3 محاولات" in env.told[0][0]
    assert not env.store.due_chats(time.time() + 1, 0)


def test_old_message_and_media(env):
    env.post(wa(at=time.time() - 90000)); env.run()
    assert env.sent == [] and "قديمة" in env.told[0][0]
    ev = channels.parse(wa(messages=[{"from": "1", "id": "i", "timestamp": "1", "type": "image",
                                      "image": {"caption": "بكام؟"}}]))[0]
    assert ev.text == "[أرسل صورة] بكام؟"


def test_prices_fresh_stale_broken():
    now = datetime.now(timezone.utc)
    stamp = lambda h: (now - timedelta(hours=h)).astimezone(prices.SCRAPER_TZ).strftime("%Y-%m-%d %H:%M")
    p = {"عيار 21": {"sell": "5570ج.م", "buy": "5520ج.م"}}
    assert "5570" in prices.describe({"updated_at": stamp(1), "prices": p}, now)
    for bad in ({"updated_at": stamp(5), "prices": p}, {"updated_at": stamp(0), "prices": {}}, None):
        assert prices.describe(bad, now) == prices.UNAVAILABLE


def test_price_sources(monkeypatch):
    p = {"عيار 21": {"sell": "5570ج.م", "buy": "5520ج.م"}}
    old = {"updated_at": "2020-01-01 00:00", "prices": p}
    monkeypatch.setattr(prices, "_cache", {"at": 0.0, "data": None})
    monkeypatch.setattr(prices, "_published", lambda: old)
    monkeypatch.setattr(prices.scraper, "fetch_gold_prices", lambda: p)
    assert "5570" in prices.current()

    def down():
        raise ValueError
    monkeypatch.setattr(prices.scraper, "fetch_gold_prices", down)
    prices._cache["at"] = 0
    assert "5570" in prices.current()  # آخر سعر حديث لسه صالح
    prices._cache.update(at=0, data=None)
    assert prices.current() == prices.UNAVAILABLE


def test_report_once_daily(env):
    env.result.update(needs_human=True, handoff_reason="حجز", missing_info="مواعيد العمل")
    env.post(wa()); env.run(); env.told.clear()
    now = datetime.now(config.CAIRO)
    app.maybe_report(env.store, now.replace(hour=21))
    assert not env.told
    late = now.replace(hour=23, minute=59) if now.hour < 22 else now
    app.maybe_report(env.store, late); app.maybe_report(env.store, late)
    assert len(env.told) == 1
    for s in ("منى", "+201", "سعر الذهب: 1", "مواعيد العمل", "ملخص"):
        assert s in env.told[0][0]
    assert "201" not in report.transcript(env.store, 0, time.time() + 1)


def test_owner_only_and_commands(env):
    msg = lambda cid, t: {"message": {"chat": {"id": cid, "type": "private"}, "text": t}}
    app.handle_telegram(env.store, msg(999, "/report"))
    assert not env.told
    env.post(wa())
    app.handle_telegram(env.store, msg(1, "/stop 1")); env.run()
    assert env.sent == []
    app.handle_telegram(env.store, msg(1, "/resume 1")); env.post(wa("m9")); env.run()
    assert len(env.sent) == 1
    app.handle_telegram(env.store, msg(1, "/stopall")); env.post(wa("m10")); env.run()
    assert len(env.sent) == 1


def test_chunks():
    text = "س" * 9000 + "\n" + "\n".join(["سطر"] * 3000)
    parts = list(telegram.chunks(text))
    assert all(0 < len(p) <= 3900 for p in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")


def test_claude_request_shape(monkeypatch):
    """يعدّي الطلب في الـ SDK الحقيقي على سيرفر وهمي."""
    import anthropic
    import httpx2
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        out = dict(reply="r", category="other", question_summary="q", needs_human=False, handoff_reason="",
                   missing_info="")
        return httpx2.Response(200, json={"id": "x", "type": "message", "role": "assistant", "model": "m",
            "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
            "content": [{"type": "text", "text": json.dumps(out)}]})
    monkeypatch.setattr(brain, "_client", anthropic.Anthropic(
        api_key="k", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))))
    monkeypatch.setattr(prices, "current", lambda: "أسعار")
    assert brain.answer_customer([{"role": "user", "text": "hi"}])["reply"] == "r"
    assert [m["role"] for m in seen["messages"]] == ["user", "system"]
    assert seen["fallbacks"] == "default" and seen["output_config"]["format"]["type"] == "json_schema"
    assert "مجوهرات ممدوح" in seen["system"][0]["text"]
