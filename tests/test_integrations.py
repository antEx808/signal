import json
from src.bot.telegram_bot import TelegramBot
from src.web.server import Limits, api_answer

MINT = "3VXLwVcx21w2RBHgRoCCTbtGEQgSwgrYrGySWGTapump"


class Ok:
    def __init__(self): self.n = 0
    def check(self, m, lang="en"): self.n += 1; return "\U0001F50E X...pump\nCreated 5 min ago.\nCreator: new."
    def facts(self, m): self.n += 1; return {"mint": m, "age_min": 5, "n_other": 0}


def mk(checker, now):
    sent = []
    bot = TelegramBot("T", checker, http=lambda url, p, *a: sent.append((url.rsplit("/", 1)[1], p)) or {"ok": True},
                      clock=lambda: now["t"], log=lambda m: None)
    return bot, sent


def test_group_silent_without_address_and_replies_with_check():
    now = {"t": 1000}; c = Ok(); bot, sent = mk(c, now)
    g = {"id": -100, "type": "supergroup"}
    bot.handle({"message": {"chat": g, "message_id": 7, "text": "gm everyone", "from": {"language_code": "en"}}})
    assert sent == []
    bot.handle({"message": {"chat": g, "message_id": 8, "text": "/check@signal_check_sol_bot", "from": {}}})
    assert "/check <address>" in sent[-1][1]["text"]
    bot.handle({"message": {"chat": g, "message_id": 9, "text": "/check@signal_check_sol_bot " + MINT, "from": {}}})
    assert sent[-1][1]["reply_parameters"]["message_id"] == 9 and "Created" in sent[-1][1]["text"]


def test_private_chat_unchanged():
    now = {"t": 0}; bot, sent = mk(Ok(), now)
    bot.handle({"message": {"chat": {"id": 1, "type": "private"}, "message_id": 1, "text": "hello", "from": {}}})
    assert "No token address found" in sent[-1][1]["text"] and "reply_parameters" not in sent[-1][1]


def test_inline_query_answers_card_and_caches():
    now = {"t": 100}; c = Ok(); bot, sent = mk(c, now)
    bot.handle({"inline_query": {"id": "q1", "query": "  " + MINT, "from": {"id": 5, "language_code": "en"}}})
    name, p = sent[-1]
    assert name == "answerInlineQuery" and p["results"][0]["input_message_content"]["message_text"].startswith("\U0001F50E")
    bot.handle({"inline_query": {"id": "q2", "query": MINT, "from": {"id": 5, "language_code": "en"}}})
    assert c.n == 1 and sent[-1][1]["results"]                  # served from cache, no second RPC check
    bot.handle({"inline_query": {"id": "q3", "query": "abc", "from": {"id": 5}}})
    assert sent[-1][1]["results"] == []


def test_api_answer():
    c = Ok(); lim = Limits(clock=lambda: 1000)
    st, obj = api_answer("mint=" + MINT, "1.2.3.4", c, lim)
    assert st == 200 and obj["facts"]["mint"] == MINT and "card" in obj and json.dumps(obj, default=str)
    assert api_answer("mint=nope", "1.2.3.4", c, lim)[0] == 400
    assert api_answer("mint=" + MINT, "5.6.7.8", c, lim)[0] == 200 and c.n == 1   # cached


def test_ignores_inline_cards():
    now = {"t": 1000}; bot, sent = mk(Ok(), now)
    bot.handle({"message": {"chat": {"id": 1, "type": "private"}, "message_id": 3, "text": "🔎 3VXLwV…pump", "via_bot": {"id": 42}, "from": {}}})
    assert sent == []
