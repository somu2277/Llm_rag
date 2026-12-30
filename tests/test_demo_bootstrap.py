"""Short password opt-in is restricted to the initial, disposable Render demo admin."""
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.auth import hash_password


class DemoBootstrapTests(unittest.TestCase):
    short = "demo-test9"
    host = "https://test-demo.onrender.com"

    def env(self, enabled=False):
        return {"RENDER": "true", "RENDER_EXTERNAL_HOSTNAME": "test-demo.onrender.com",
                "VAULTSEARCH_ADMIN_PASSWORD": self.short,
                "VAULTSEARCH_DEMO_SHORT_ADMIN_PASSWORD": "1" if enabled else "0"}

    def test_default_rejects_short_password(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, self.env()):
            with self.assertRaisesRegex(RuntimeError, "16-128"):
                create_app(root, start_worker=False)
        with self.assertRaises(ValueError):
            hash_password(self.short)

    def test_demo_login_and_normal_account_policy(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, self.env(True)):
            app = create_app(root, start_worker=False)
            with TestClient(app, base_url=self.host, headers={"Origin":self.host}) as client:
                login = client.post("/api/v1/auth/login", json={"username":"admin","password":self.short})
                self.assertEqual(login.status_code, 200)
                csrf = {"X-CSRF-Token":login.json()["csrf"]}
                self.assertEqual(client.post("/api/v1/admin/accounts", headers=csrf,
                        json={"username":"employee1","password":self.short,"role":"employee","groups":["employee"]}).status_code,422)
                self.assertEqual(client.post("/api/v1/admin/accounts/1/reset", headers=csrf,
                        json={"password":self.short}).status_code,422)
            # Subsequent startup must not overwrite the existing account.
            with patch.dict(os.environ, {"VAULTSEARCH_ADMIN_PASSWORD":"another-long-password",
                                         "VAULTSEARCH_DEMO_SHORT_ADMIN_PASSWORD":"0"}):
                with TestClient(create_app(root,start_worker=False),base_url=self.host,headers={"Origin":self.host}) as client:
                    self.assertEqual(client.post("/api/v1/auth/login",json={"username":"admin","password":self.short}).status_code,200)


if __name__ == "__main__":
    unittest.main()
