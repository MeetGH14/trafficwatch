"""HTTP integration tests for the SQLite test database and public API."""

import hashlib
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete

_test_db = Path(tempfile.gettempdir()) / f"trafficwatch-api-tests-{os.getpid()}.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db.as_posix()}"
os.environ["ADMIN_API_TOKEN"] = "test-only-secret-token-for-automated-tests-0123456789"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"

from app.database import SessionLocal
from app.database.connection import engine
from app.database.models import AnonymousUser, ModerationLog, OfficialAdvisory, Report, ReportFlag, ReportMedia, ReportVerification
from app.main import app


class TrafficWatchApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        command.upgrade(config, "head")
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        engine.dispose()
        _test_db.unlink(missing_ok=True)

    def setUp(self):
        self.client.cookies.clear()
        with SessionLocal() as db:
            for model in (ReportVerification, ReportFlag, ReportMedia, ModerationLog, OfficialAdvisory, Report, AnonymousUser):
                db.execute(delete(model))
            db.commit()

    def create_report(self, *, category="congestion", description="Heavy traffic building near Dadar station", latitude=19.0178, longitude=72.8478):
        response = self.client.post("/api/v1/reports", json={"category": category, "description": description, "latitude": latitude, "longitude": longitude})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_health_and_openapi(self):
        self.assertEqual(self.client.get("/api/v1/health").json()["status"], "healthy")
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/api/v1/reports/nearby", schema["paths"])
        self.assertIn("/api/v1/admin/stats", schema["paths"])

    def test_write_rate_limit_and_untrusted_origin_guard(self):
        blocked_origin = self.client.post("/api/v1/reports", headers={"Origin": "https://attacker.example"}, json={"category": "hazard", "description": "A long enough report description", "latitude": 19.0, "longitude": 72.9})
        self.assertEqual(blocked_origin.status_code, 403)
        isolated = TestClient(app, client=("203.0.113.77", 1234))
        self.addCleanup(isolated.close)
        for _ in range(60):
            response = isolated.post("/api/v1/no-such-write-route")
            self.assertEqual(response.status_code, 404)
        limited = isolated.post("/api/v1/no-such-write-route")
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.headers.get("retry-after"), "60")

    def test_session_is_hashed_and_persists_in_cookie(self):
        first = self.client.get("/api/v1/session").json()
        token = self.client.cookies.get("trafficwatch_session")
        self.assertTrue(first["anonymous"])
        self.assertTrue(token)
        with SessionLocal() as db:
            stored = db.get(AnonymousUser, UUID(first["id"]))
            self.assertEqual(stored.token_hash, hashlib.sha256(token.encode()).hexdigest())
            self.assertNotEqual(stored.token_hash, token)
        self.assertEqual(self.client.get("/api/v1/session").json()["id"], first["id"])

    def test_invalid_session_cookie_rotates_to_a_new_identity(self):
        self.client.cookies.set("trafficwatch_session", "not-a-real-token")
        response = self.client.get("/api/v1/session")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.cookies.get("trafficwatch_session"), "not-a-real-token")

    def test_expired_rotation_window_rotates_token_without_losing_identity(self):
        session = self.client.get("/api/v1/session").json()
        old_token = self.client.cookies.get("trafficwatch_session", domain="testserver.local", path="/")
        with SessionLocal() as db:
            user = db.get(AnonymousUser, UUID(session["id"]))
            user.token_rotated_at = datetime.now(timezone.utc) - timedelta(days=31)
            db.commit()
        response = self.client.get("/api/v1/session")
        new_token = response.cookies.get("trafficwatch_session")
        self.assertEqual(response.json()["id"], session["id"])
        self.assertNotEqual(new_token, old_token)

    def test_report_validation_deduplication_and_nearby_filter(self):
        self.assertEqual(self.client.post("/api/v1/reports", json={"category": "unknown", "description": "This category does not exist", "latitude": 19.0, "longitude": 72.9}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/reports", json={"category": "hazard", "description": "Outside Mumbai", "latitude": 20.1, "longitude": 72.9}).status_code, 422)
        report = self.create_report()
        other = TestClient(app)
        self.addCleanup(other.close)
        duplicate = other.post("/api/v1/reports", json={"category": "congestion", "description": "Similar report in the same location", "latitude": 19.0179, "longitude": 72.8479})
        self.assertEqual(duplicate.status_code, 409)
        nearby = self.client.get("/api/v1/reports/nearby", params={"latitude": 19.02, "longitude": 72.85, "radius_km": 3})
        self.assertIn(report["id"], [item["id"] for item in nearby.json()["items"]])
        far = self.client.get("/api/v1/reports/nearby", params={"latitude": 19.4, "longitude": 73.1, "radius_km": 3})
        self.assertFalse(far.json()["items"])

    def test_report_verification_duplicates_and_own_vote(self):
        report = self.create_report()
        self.assertEqual(self.client.post(f"/api/v1/reports/{report['id']}/verify", json={"vote": "confirm"}).status_code, 403)
        voter = TestClient(app)
        self.addCleanup(voter.close)
        result = voter.post(f"/api/v1/reports/{report['id']}/verify", json={"vote": "confirm"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["confirms"], 1)
        self.assertEqual(voter.post(f"/api/v1/reports/{report['id']}/verify", json={"vote": "confirm"}).status_code, 409)

    def test_flags_are_persisted_unique_and_visible_to_admin(self):
        report = self.create_report()
        voter = TestClient(app)
        self.addCleanup(voter.close)
        flagged = voter.post(f"/api/v1/reports/{report['id']}/flag", json={"reason": "misleading", "details": "This seems inaccurate"})
        self.assertEqual(flagged.status_code, 201)
        self.assertEqual(voter.post(f"/api/v1/reports/{report['id']}/flag", json={"reason": "misleading"}).status_code, 409)
        headers = {"Authorization": f"Bearer {os.environ['ADMIN_API_TOKEN']}"}
        flags = self.client.get("/api/v1/admin/flags", headers=headers).json()["items"]
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["report"]["id"], report["id"])
        resolved = self.client.patch(f"/api/v1/admin/flags/{flags[0]['id']}", headers=headers, json={"action": "keep"})
        self.assertEqual(resolved.status_code, 200)
        self.assertFalse(self.client.get("/api/v1/admin/flags", headers=headers).json()["items"])
        self.assertEqual(len(self.client.get("/api/v1/admin/flags?resolved=true", headers=headers).json()["items"]), 1)

    def test_admin_auth_moderation_advisories_and_logs(self):
        report = self.create_report()
        self.assertEqual(self.client.get("/api/v1/admin/stats").status_code, 401)
        headers = {"Authorization": f"Bearer {os.environ['ADMIN_API_TOKEN']}"}
        self.assertEqual(self.client.get("/api/v1/admin/stats", headers=headers).status_code, 200)
        approved = self.client.patch(f"/api/v1/admin/reports/{report['id']}", headers=headers, json={"action": "approve", "note": "Reviewed"})
        self.assertEqual(approved.json()["status"], "verified")
        advisory = self.client.post("/api/v1/admin/advisories", headers=headers, json={"title": "Weekend road closure", "description": "Publicly announced road closure for a scheduled event.", "area": "Fort", "source_url": "https://trafficpolicemumbai.maharashtra.gov.in/en/", "published_at": datetime.now(timezone.utc).isoformat()})
        self.assertEqual(advisory.status_code, 201, advisory.text)
        public_advisory = self.client.get("/api/v1/advisories").json()["items"]
        self.assertEqual(public_advisory[0]["source"], "official")
        self.assertEqual(len(self.client.get("/api/v1/admin/advisories", headers=headers).json()["items"]), 1)
        self.assertEqual(self.client.get("/api/v1/admin/moderation", headers=headers).status_code, 200)
        identity = self.client.get("/api/v1/session").json()["id"]
        users = self.client.get("/api/v1/admin/users", headers=headers).json()["items"]
        self.assertTrue(any(item["id"] == identity for item in users))
        suspended = self.client.post(f"/api/v1/admin/users/{identity}/suspend", headers=headers, json={"note": "Test suspension"})
        self.assertEqual(suspended.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/session").status_code, 403)

    def test_enforcement_reports_are_coarsened_and_delayed(self):
        report = self.create_report(category="enforcement_awareness", description="General road safety activity to note", latitude=19.07654, longitude=72.87765)
        self.assertEqual((report["latitude"], report["longitude"]), (19.08, 72.88))
        self.assertNotIn(report["id"], [row["id"] for row in self.client.get("/api/v1/reports").json()["items"]])
        self.assertEqual(self.client.get(f"/api/v1/reports/{report['id']}").status_code, 404)
        with SessionLocal() as db:
            row = db.get(Report, UUID(report["id"]))
            row.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
            db.commit()
        headers = {"Authorization": f"Bearer {os.environ['ADMIN_API_TOKEN']}"}
        self.client.patch(f"/api/v1/admin/reports/{report['id']}", headers=headers, json={"action": "approve"})
        published = self.client.get("/api/v1/reports").json()["items"]
        self.assertIn(report["id"], [row["id"] for row in published])

    def test_expired_report_is_hidden_and_returns_gone(self):
        report = self.create_report()
        with SessionLocal() as db:
            row = db.get(Report, UUID(report["id"]))
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        self.assertEqual(self.client.get(f"/api/v1/reports/{report['id']}").status_code, 410)
        self.assertNotIn(report["id"], [row["id"] for row in self.client.get("/api/v1/reports").json()["items"]])

    def test_image_validation_and_upload(self):
        report = self.create_report()
        invalid = self.client.post(f"/api/v1/reports/{report['id']}/media", files={"file": ("test.txt", b"not an image", "text/plain")})
        self.assertEqual(invalid.status_code, 415)
        image_bytes = io.BytesIO()
        Image.new("RGB", (2, 2), "green").save(image_bytes, format="JPEG")
        valid = self.client.post(f"/api/v1/reports/{report['id']}/media", files={"file": ("small.jpg", image_bytes.getvalue(), "image/jpeg")})
        self.assertEqual(valid.status_code, 201, valid.text)
        image = self.client.get(valid.json()["url"])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.headers["content-type"], "image/jpeg")

    def test_contributions_include_reports_and_votes(self):
        report = self.create_report()
        voter = TestClient(app)
        self.addCleanup(voter.close)
        voter.post(f"/api/v1/reports/{report['id']}/verify", json={"vote": "confirm"})
        history = voter.get("/api/v1/me/contributions").json()
        self.assertEqual(history["stats"]["verifications"], 1)


if __name__ == "__main__":
    unittest.main()
