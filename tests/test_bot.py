from src.adapters.helius_rpc import HeliusRpcClient
from src.bot.telegram_bot import Checker, TelegramBot, classify_creator, curve_state, find_mint
from src.catalog.build_catalog import DEFAULT_MIGRATION_ACCOUNT
from src.schemas import Trade

MINT = "Mint1111111111111111111111111111111111pump"
DEV, CURVE = "Dev11111111111111111111111111111111111111", "Curve1111111111111111111111111111111111111"

def ctx(mint, creator, ts):
    return {"blockTime": ts, "transaction": {"signatures": ["c" + mint], "message": {"accountKeys": [{"pubkey": creator, "signer": True}]}},
            "meta": {"logMessages": ["Program 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P invoke [1]", "Program log: Instruction: CreateV2"], "postTokenBalances": [{"mint": mint, "owner": creator, "uiTokenAmount": {"uiAmount": 1.0}}]}}

def trade_tx(ts, real_left, buyer="B"):
    return {"blockTime": ts, "transaction": {"message": {"accountKeys": [{"pubkey": buyer, "signer": True}]}},
            "meta": {"preTokenBalances": [{"mint": MINT, "owner": CURVE, "uiTokenAmount": {"uiAmount": real_left + 1e6}},
                                          {"mint": MINT, "owner": buyer, "uiTokenAmount": {"uiAmount": 0.0}}],
                     "postTokenBalances": [{"mint": MINT, "owner": CURVE, "uiTokenAmount": {"uiAmount": real_left}},
                                           {"mint": MINT, "owner": buyer, "uiTokenAmount": {"uiAmount": 1e6}}]}}

class FakeH(HeliusRpcClient):
    def __init__(self, data, trades):
        super().__init__(rpc_url="x", use_gtfa=True); self.data, self.trades = data, trades
    def _gtfa_pages(self, address, since=None, until=None, sort="asc", limit=1000, full=True):
        txs = [t for t in self.data.get(address, []) if (since is None or t["blockTime"] >= since) and (until is None or t["blockTime"] <= until)]
        return sorted(txs, key=lambda t: t["blockTime"], reverse=(sort == "desc"))[:limit]
    def get_pool_early_trades(self, pool, max_tx, max_win): return self.trades

def test_find_mint_and_classify():
    assert find_mint("look " + MINT + " pls") == MINT and find_mint("hello") is None
    assert [classify_creator(*x) for x in [(0, 0), (5, 1), (4, 0), (2, 0)]] == ["new", "proven", "serial_fail", "other"]

def test_curve_state_progress():
    h = FakeH({}, [])
    sol, prog = curve_state(h, [trade_tx(10, 1000e6 - 396.55e6)], MINT, v2=True)   # half way: 1000M -> 206.9M
    assert abs(prog - 0.5) < 0.01 and 0 < sol < 85
    assert curve_state(h, [trade_tx(10, 206.9e6)], MINT)[1] > 0.99

def test_card_serial_creator_and_snipers():
    now = 100_000
    old = [ctx(f"Old{i}pump", DEV, now - 3600 * (i + 1)) for i in range(5)]
    data = {MINT: [ctx(MINT, DEV, now - 600), trade_tx(now - 300, 600e6)], DEV: old + [ctx(MINT, DEV, now - 600)],
            DEFAULT_MIGRATION_ACCOUNT: []}
    trades = [Trade("a", DEV, MINT, now - 600, "buy", -1.5, 5e7), Trade("b", "S1", MINT, now - 600, "buy", -0.5, 1e7),
              Trade("c", "X", MINT, now - 500, "buy", -0.2, 1e6)]
    c = Checker(FakeH(data, trades), {}, clock=lambda: now, log=lambda m: None)
    c.refresh_grads()
    card = c.check(MINT, "ru")
    assert "ещё 5 токенов, ни один не вышел" in card and "~0,9%" not in card   # no unverified stat on the card
    assert "создатель купил на старте 1.50 SOL" in card and "1 кошелёк купил в первую секунду" in card
    assert "3 покупателя" in card
    assert "Создан 10 мин назад" in card and "путь до биржи" in card and "не совет" in card
    en = c.check(MINT)
    assert "5 other tokens in 48 h, none graduated" in en and "3 buyers" in en and "1 wallet bought in the first second" in en
    assert "Information, not advice" in en and "Создан" not in en

def test_card_proven_and_graduated():
    now = 100_000
    from tests.test_archive_creator import migrate_tx
    data = {MINT: [ctx(MINT, DEV, now - 600)], DEV: [ctx("Old0pump", DEV, now - 7200), ctx(MINT, DEV, now - 600)],
            DEFAULT_MIGRATION_ACCOUNT: [migrate_tx("Old0pump", now - 7000, "m0"), migrate_tx(MINT, now - 120, "m1")]}
    c = Checker(FakeH(data, []), {}, clock=lambda: now, log=lambda m: None)
    c.refresh_grads()
    card = c.check(MINT, "ru")
    assert "ещё 1 токен, на биржу вышли 1" in card and "Уже вышел на биржу (2 мин назад)" in card
    assert "⚡" not in card                                          # 480 s after creation: not instant

def test_instant_graduation_and_creator_sold_flags():
    now = 100_000
    from tests.test_archive_creator import migrate_tx
    data = {MINT: [ctx(MINT, DEV, now - 600)], DEV: [ctx(MINT, DEV, now - 600)],
            DEFAULT_MIGRATION_ACCOUNT: [migrate_tx(MINT, now - 590, "m1")]}
    trades = [Trade("a", DEV, MINT, now - 600, "buy", -86.0, 7e8), Trade("s", DEV, MINT, now - 400, "sell", 2.5, -1e7)]
    c = Checker(FakeH(data, trades), {}, clock=lambda: now, log=lambda m: None, disclaimer=False)
    c.refresh_grads()
    card = c.check(MINT, "ru")
    assert "через 10 с после создания" in card and "продал" in card and "не совет" not in card
    en = c.check(MINT)
    assert "Graduated 10 s after creation: the whole curve was bought within 10 s" in en and "Creator's wallet sold tokens in the first 10 min" in en

def test_same_second_and_serial_self_buyouts():
    from src.bot.telegram_bot import render_card
    f = {"mint": MINT, "age_min": 27, "creator_kind": "proven", "n_other": 12, "g_other": 12, "truncated": True,
         "instant_other": 12, "grad_min": 27, "grad_secs": 0, "n_buyers": 7, "dev_buy": 86.07, "snipers": 6, "dev_sold": 0}
    en = render_card(f, "en", disclaimer=False)
    assert "same second it was created" in en and "12 of those 12 graduated within a minute" in en
    assert "creator bought 86.07 SOL at launch, 6 wallets bought in the first second" in en
    ru = render_card(f, "ru", disclaimer=False)
    assert "в ту же секунду" in ru and "вышли на биржу в первую минуту после создания" in ru
    # facts with numbers and time only: no guesses about who bought or why (audit 15.12)
    for text in (en, ru):
        for word in ("self-buyout", "never had a chance", "linked wallets", "snipers", "серийные выкупы",
                     "связанные кошельки", "не успевал", "снайперы"):
            assert word not in text

def test_plural():
    from src.bot.telegram_bot import plural
    assert [plural(n, "токен", "токена", "токенов") for n in (1, 2, 5, 11, 12, 21, 22, 25, 111)] == \
        ["1 токен", "2 токена", "5 токенов", "11 токенов", "12 токенов", "21 токен", "22 токена", "25 токенов", "111 токенов"]

def test_bot_handles_help_ratelimit_and_hides_errors():
    sent, t = [], {"now": 1000.0}
    class Boom:
        def check(self, m): raise RuntimeError("https://rpc.shyft.to?api_key=SECRET failed")
    bot = TelegramBot("TOKEN", Boom(), http=lambda url, p, *a: sent.append((url, p)) or {"ok": True}, clock=lambda: t["now"], log=lambda m: None)
    bot.handle({"message": {"chat": {"id": 1}, "text": "/start"}})
    bot.handle({"message": {"chat": {"id": 1}, "text": MINT}})
    bot.handle({"message": {"chat": {"id": 1}, "text": MINT}})
    texts = [p["text"] for _, p in sent]
    assert "token address" in texts[0] and "Couldn't check" in texts[1] and "wait a few seconds" in texts[2]
    assert all("SECRET" not in x for x in texts)
    updates = {"result": [{"update_id": 7, "message": {"chat": {"id": 2}, "text": "hi"}}]}
    bot2 = TelegramBot("T", Boom(), http=lambda url, p, *a: updates if url.endswith("getUpdates") else sent.append((url, p)) or {}, clock=lambda: 0, log=lambda m: None)
    bot2.poll_once(); assert bot2.offset == 8


def test_ago():
    from src.bot.telegram_bot import ago
    assert ago(5) == "5 min" and ago(523) == "8 h 43 min" and ago(120) == "2 h"
    assert ago(523, "ru") == "8 ч 43 мин" and ago(2000, "ru") == "1 д 9 ч" and ago(1440) == "1 d"


def test_other_launchpad_create_is_not_pump():
    from src.bot.telegram_bot import _is_create
    other = {"meta": {"logMessages": ["Program SomeOtherLaunchpad111 invoke [1]", "Program log: Instruction: Create"]}}
    assert not _is_create(other)
