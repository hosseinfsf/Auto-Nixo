"""Live trading ON by default + panel kill switch (Mota, 2026-12-23)."""
import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

from nixo_engine.db import NixoStore
from nixo_engine.execution import DryRunExecutionPlanner
from nixo_engine.mt5_protocol import Mt5Message
from nixo_engine.signal_processor import SignalProcessor

REPO_ROOT = Path(__file__).resolve().parents[2]
TOKEN = "test-token-0123456789abcdef"


class FakeLiveLink:
    def __init__(self, *, trade_mode="real", open_error=False, open_timeout=False):
        self.connections = {123: object()}
        self.trade_mode = trade_mode
        self.open_error = open_error
        self.open_timeout = open_timeout
        self.calls = []
        self.opens = []

    async def request(self, login, command, fields=None, timeout=5.0):
        self.calls.append(command)
        if command == "GET_ACCOUNT":
            return Mt5Message({"CMD": "ACCOUNT", "LOGIN": str(login),
                               "EQUITY": "10000", "BALANCE": "10000",
                               "TRADE_MODE": self.trade_mode,
                               "FREE_MARGIN": "9000"})
        if command == "GET_SYMBOL_INFO":
            return Mt5Message({"CMD": "SYMBOL_INFO", "SYMBOL": fields["SYMBOL"],
                               "BID": "2349.9", "ASK": "2350.1",
                               "MARKET_OPEN": "1", "TICK_AGE": "1",
                               "VOL_MIN": "0.01", "VOL_MAX": "100",
                               "VOL_STEP": "0.01", "DIGITS": "2"})
        if command == "GET_RISK_PER_LOT":
            return Mt5Message({"CMD": "OK", "RISK_PER_LOT": "100"})
        raise AssertionError(command)

    async def send_open(self, login, fields):
        self.opens.append((login, dict(fields)))
        if self.open_timeout:
            raise TimeoutError("no reply")
        if self.open_error:
            return Mt5Message({"CMD": "ERROR", "MSG": "trade_disabled"})
        return Mt5Message({"CMD": "OK", "TICKET": "555"})


class LiveTradingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = NixoStore(Path(self.tmp.name) / "engine.db")
        self.store.ensure_account("mt5-real", "Real Profile")
        self.store.ensure_channel(-100123, "Gold Signals", "mt5-real")
        self.parser = SignalProcessor(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def add_parsed(self, message=10):
        item = self.store.record_channel_signal(
            chat_id=-100123, message_id=message, edit_version=0,
            event_type="new", telegram_date_utc=None, validity_seconds=180,
            raw_text="BUY GOLD NOW SL 2340 TP1 2360")
        self.parser.process_one()
        return item["signal_id"]

    def intent(self, signal_id):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM execution_intents WHERE signal_id=?",
                (signal_id,)).fetchone()
            return dict(row) if row else None

    def test_default_enabled_on_fresh_and_existing_db(self):
        self.assertTrue(self.store.get_live_trading_enabled())
        reopened = NixoStore(Path(self.tmp.name) / "engine.db")
        self.assertTrue(reopened.get_live_trading_enabled())
        reopened.set_live_trading_enabled(False)
        self.assertFalse(NixoStore(
            Path(self.tmp.name) / "engine.db").get_live_trading_enabled())

    async def test_live_default_forwards_open_on_real_account(self):
        link = FakeLiveLink(trade_mode="real")
        planner = DryRunExecutionPlanner(self.store, link)
        signal_id = self.add_parsed()
        result = await planner.process_signal(signal_id)
        self.assertEqual(result["state"], "acknowledged")
        self.assertEqual(len(link.opens), 1)
        login, fields = link.opens[0]
        self.assertEqual(login, 123)
        self.assertEqual(fields["SYMBOL"], "XAUUSD")
        self.assertEqual(float(fields["LOTS"]), 0.5)
        record = self.intent(signal_id)
        self.assertEqual(record["state"], "acknowledged")
        plan = json.loads(record["plan_json"])
        self.assertTrue(plan["live_open_allowed"])
        self.assertFalse(plan["dry_run"])
        # Replay cannot double-send: signal no longer parsed/eligible.
        again = await planner.process_signal(signal_id)
        self.assertEqual(again["state"], "not_eligible")
        self.assertEqual(len(link.opens), 1)

    async def test_kill_switch_off_blocks_open_and_real_account(self):
        self.store.set_live_trading_enabled(False)
        link = FakeLiveLink(trade_mode="real")
        planner = DryRunExecutionPlanner(self.store, link)
        result = await planner.process_signal(self.add_parsed())
        self.assertEqual(result["state"], "manual_review")
        self.assertEqual(result["reason"],
                         "real_account_blocked_live_trading_off")
        self.assertEqual(link.opens, [])

    async def test_kill_switch_off_demo_is_dry_run_only(self):
        self.store.set_live_trading_enabled(False)
        link = FakeLiveLink(trade_mode="demo")
        planner = DryRunExecutionPlanner(self.store, link)
        result = await planner.process_signal(self.add_parsed())
        self.assertEqual(result["state"], "dry_run")
        self.assertEqual(link.opens, [])

    async def test_open_timeout_marks_uncertain_never_retried(self):
        link = FakeLiveLink(open_timeout=True)
        planner = DryRunExecutionPlanner(self.store, link)
        signal_id = self.add_parsed()
        result = await planner.process_signal(signal_id)
        self.assertEqual(result["state"], "uncertain")
        self.assertEqual(self.intent(signal_id)["state"], "uncertain")

    async def test_open_error_marks_rejected(self):
        link = FakeLiveLink(open_error=True)
        planner = DryRunExecutionPlanner(self.store, link)
        signal_id = self.add_parsed()
        result = await planner.process_signal(signal_id)
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(self.intent(signal_id)["state"], "rejected")


def _load_api():
    spec = importlib.util.spec_from_file_location(
        "listener_api_live", REPO_ROOT / "listener" / "api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PanelKillSwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine_db = str(Path(cls.tmp.name) / "engine.sqlite")
        store = NixoStore(cls.engine_db)
        store.ensure_account("mt5-real-1", "MT5 Real 1")
        cls.api = _load_api()
        cls.api.LISTENER_API_TOKEN = TOKEN
        cls.api.ENGINE_DB_PATH = cls.engine_db
        cls.api.DB_PATH = Path(cls.tmp.name) / "listener_queue.db"
        cls.server = HTTPServer(("127.0.0.1", 0), cls.api.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def _request(self, method, path, body=None, token=TOKEN):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode() or "{}")

    def test_execution_default_on_and_toggle_round_trip(self):
        status, data = self._request("GET", "/api/execution")
        self.assertEqual(status, 200)
        self.assertTrue(data["execution"]["live_trading_enabled"])
        self.assertEqual(data["execution"]["mode"], "live")

        status, data = self._request(
            "PUT", "/api/execution", {"live_trading_enabled": False})
        self.assertEqual(status, 200)
        self.assertFalse(data["execution"]["live_trading_enabled"])
        self.assertFalse(
            NixoStore(self.engine_db).get_live_trading_enabled())

        status, data = self._request(
            "PUT", "/api/execution", {"live_trading_enabled": True})
        self.assertEqual(status, 200)
        self.assertTrue(NixoStore(self.engine_db).get_live_trading_enabled())

    def test_execution_requires_auth_and_bool(self):
        status, _ = self._request("GET", "/api/execution", token=None)
        self.assertEqual(status, 401)
        status, _ = self._request(
            "PUT", "/api/execution", {"live_trading_enabled": "yes"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
