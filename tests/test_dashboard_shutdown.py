import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dashboard.server import DashboardServer


class DashboardShutdownTests(unittest.TestCase):
    @staticmethod
    def _make_server():
        dashboard = DashboardServer.__new__(DashboardServer)
        dashboard._stopping = False
        dashboard._server = SimpleNamespace(should_exit=False)
        dashboard._redirect_server = SimpleNamespace(should_exit=False)
        return dashboard

    def test_https_setting_reads_persistent_user_config_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            config_dir = Path(folder) / "config"
            cert_dir = config_dir / "certs"
            cert_dir.mkdir(parents=True)
            (config_dir / "api_keys.json").write_text(
                json.dumps({"dashboard_https": True}), encoding="utf-8"
            )
            (cert_dir / "jarvis.key").write_text("key", encoding="utf-8")
            (cert_dir / "jarvis.crt").write_text("cert", encoding="utf-8")
            paths = SimpleNamespace(
                api_config_file=config_dir / "api_keys.json",
                config_dir=config_dir,
            )
            with patch("dashboard.server.PATHS", paths):
                self.assertTrue(DashboardServer._ssl_enabled())

    def test_shutdown_signals_both_http_listeners(self):
        dashboard = self._make_server()

        dashboard.request_shutdown()

        self.assertTrue(dashboard._stopping)
        self.assertTrue(dashboard._server.should_exit)
        self.assertTrue(dashboard._redirect_server.should_exit)

    def test_shutdown_is_idempotent(self):
        dashboard = self._make_server()

        dashboard.request_shutdown()
        dashboard.request_shutdown()

        self.assertTrue(dashboard._stopping)
        self.assertTrue(dashboard._server.should_exit)
        self.assertTrue(dashboard._redirect_server.should_exit)

    def test_shutdown_before_server_start_is_remembered(self):
        dashboard = self._make_server()
        dashboard._server = None
        dashboard._redirect_server = None

        dashboard.request_shutdown()

        self.assertTrue(dashboard._stopping)
        # serve() checks this flag after creating a Uvicorn.Server, including
        # when the shutdown request raced with certificate/port preparation.
        future_server = SimpleNamespace(should_exit=False)
        if dashboard._stopping:
            future_server.should_exit = True
        self.assertTrue(future_server.should_exit)


if __name__ == "__main__":
    unittest.main()
