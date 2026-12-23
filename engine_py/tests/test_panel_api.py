"""Phase 3: panel settings API persists to the engine DB (single source).

Spins the real listener HTTP handler on an ephemeral localhost port and
exercises GET/PUT /api/channels/<id>/settings plus panel page serving.
"""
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

REPO_ROOT = Path(__file__).resolve().parents[2]
TOKEN = "test-token-phase3"


def _load_api():
    spec = importlib.util.spec_from_file_location(
        "listener_api", REPO_ROOT / "listener" / "api.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PanelApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine_db = str(Path(cls.tmp.name) / "engine.sqlite")
        store = NixoStore(cls.engine_db)
        store.ensure_account("mt5-demo-1", "MT5 Demo 1")
        store.ensure_channel(-100111, "Gold Signals", "mt5-demo-1")
        cls.api = _load_api()
        cls.api.LISTENER_API_TOKEN = TOKEN
        cls.api.ENGINE_DB_PATH = cls.engine_db
        cls.api.DB_PATH = Path(cls.tmp.name) / "listener_queue.db"
        cls.server = HTTPServer(("127.0.0.1", 0), cls.api.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def _request(self, method, path, body=None, token=TOKEN):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {token}"} if token else {}),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_panel_page_served_rtl_with_live_banner(self):
        status, html = self._request("GET", "/", token=None)
        self.assertEqual(status, 200)
        self.assertIn('dir="rtl"', html)
        self.assertIn("معاملات واقعی فعال است", html)
        self.assertIn("live_trading", html)
        self.assertIn("risk_reward_ratio", html)
        self.assertNotIn("http://cdn", html)
        self.assertNotIn("https://cdn", html)

    def test_settings_require_auth(self):
        status, _ = self._request("GET", "/api/channels", token=None)
        self.assertEqual(status, 401)
        status, _ = self._request("GET", "/api/channels", token="wrong")
        self.assertEqual(status, 401)

    def test_get_defaults_include_phase1_fields_and_live_default_on(self):
        status, body = self._request("GET", "/api/channels/-100111/settings")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["settings"]["base_risk_pct"], 0.5)
        self.assertEqual(data["settings"]["risk_reward_ratio"], 3.0)
        self.assertEqual(data["settings"]["commission_per_lot"], 0.0)
        self.assertTrue(data["execution"]["live_trading_enabled"])
        self.assertFalse(data["execution"]["live_gated"])

    def test_put_round_trip_persists_to_engine_db(self):
        payload = {"settings": {
            "enabled": True, "model": "combined", "base_risk_pct": 0.5,
            "risk_reward_ratio": 2.0, "commission_per_lot": 7.0,
            "slippage_per_lot": 1.5, "unknown_future_key": 123,
        }}
        status, body = self._request(
            "PUT", "/api/channels/-100111/settings", payload)
        self.assertEqual(status, 200, body)
        settings = json.loads(body)["settings"]
        self.assertEqual(settings["risk_reward_ratio"], 2.0)
        self.assertNotIn("unknown_future_key", settings)
        # Same store the engine reads: a fresh NixoStore sees the values.
        stored = NixoStore(self.engine_db).get_channel_settings(-100111)
        self.assertEqual(stored["settings"]["model"], "combined")
        self.assertEqual(stored["settings"]["commission_per_lot"], 7.0)
        row = NixoStore(self.engine_db).get_channel(-100111)
        self.assertEqual(row["roulette_model"], "combined")
        self.assertEqual(json.loads(row["roulette_config_json"])
                         ["slippage_per_lot"], 1.5)

    def test_put_invalid_values_rejected_and_not_persisted(self):
        for bad in ({"risk_reward_ratio": 0}, {"base_risk_pct": -1},
                    {"commission_per_lot": -5}, {"model": "martingale"},
                    {"max_steps": 1.5}, {"enabled": "yes"}):
            status, body = self._request(
                "PUT", "/api/channels/-100111/settings", {"settings": bad})
            self.assertEqual(status, 400, (bad, body))
            self.assertIn("error", json.loads(body))
        stored = NixoStore(self.engine_db).get_channel_settings(-100111)
        self.assertNotEqual(stored["settings"]["risk_reward_ratio"], 0)

    def test_unknown_channel_404_and_channel_list(self):
        status, _ = self._request("GET", "/api/channels/-999/settings")
        self.assertEqual(status, 404)
        status, body = self._request("GET", "/api/channels")
        self.assertEqual(status, 200)
        channels = json.loads(body)["channels"]
        self.assertEqual([c["chat_id"] for c in channels], [-100111])


class StoreSettingsTests(unittest.TestCase):
    def test_partial_update_merges_and_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = NixoStore(Path(tmp) / "db.sqlite")
            store.ensure_account("a", "A")
            store.ensure_channel(-1, "Ch", "a",
                                 {"base_risk_pct": 1.0, "risk_reward_ratio": 2.5})
            updated = store.update_channel_settings(
                -1, {"commission_per_lot": 3.0})
            self.assertEqual(updated["settings"]["base_risk_pct"], 1.0)
            self.assertEqual(updated["settings"]["risk_reward_ratio"], 2.5)
            self.assertEqual(updated["settings"]["commission_per_lot"], 3.0)
            with self.assertRaises(ValueError):
                store.update_channel_settings(-1, {"risk_reward_ratio": -2})


if __name__ == "__main__":
    unittest.main()
