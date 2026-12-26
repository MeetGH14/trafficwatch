"""Focused API persistence tests using the configured local SQLAlchemy DB."""

import unittest
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Request, Response
from sqlalchemy import delete

# Keep tests isolated from a developer's Neon DATABASE_URL in backend/.env.
_test_database = Path(tempfile.gettempdir()) / "trafficwatch-api-tests.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_database.as_posix()}"

from app.database import SessionLocal, initialize_database
from app.database.models import AnonymousUser, Report, ReportVerification
from app.main import ReportCreate, VoteCreate, create_report, get_or_create_identity, report_json, session, token_digest, verify_report


def request_with_cookie(token: str | None = None) -> Request:
    headers = [] if token is None else [(b"cookie", f"trafficwatch_session={token}".encode())]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "query_string": b"", "server": ("test", 80), "scheme": "http", "client": ("127.0.0.1", 1)})


class ApiPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        initialize_database()

    def setUp(self):
        self.db = SessionLocal()
        # Remove prior test rows while respecting foreign keys.
        self.db.execute(delete(ReportVerification))
        self.db.execute(delete(Report))
        self.db.execute(delete(AnonymousUser))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_anonymous_session_token_is_hashed_and_returning_cookie_recognized(self):
        response = Response()
        created = session(request_with_cookie(), response, self.db)
        token = response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]
        self.assertTrue(created["anonymous"])
        stored = self.db.get(AnonymousUser, created["id"])
        self.assertEqual(stored.token_hash, token_digest(token))
        self.assertNotEqual(stored.token_hash, token)
        returning = session(request_with_cookie(token), Response(), self.db)
        self.assertEqual(returning["id"], created["id"])

    def test_invalid_cookie_creates_new_identity(self):
        response = Response()
        result = session(request_with_cookie("invalid-token"), response, self.db)
        self.assertTrue(result["anonymous"])
        self.assertIn("set-cookie", response.headers)

    def test_report_creation_and_own_report_vote_denied(self):
        response = Response()
        owner = get_or_create_identity(request_with_cookie(), response, self.db)
        report = create_report(ReportCreate(category="congestion", description="Heavy traffic near Dadar station", latitude=19.0178, longitude=72.8478), request_with_cookie(response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]), Response(), self.db)
        self.assertEqual(report["status"], "pending")
        self.assertGreater(report["expires_at"], datetime.now(timezone.utc).isoformat())
        with self.assertRaises(Exception) as caught:
            verify_report(report["id"], VoteCreate(vote="confirm"), request_with_cookie(response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]), Response(), self.db)
        self.assertEqual(getattr(caught.exception, "status_code", None), 403)
        self.assertIsNotNone(self.db.get(AnonymousUser, owner.id))

    def test_another_visitor_can_vote_only_once(self):
        owner_response = Response()
        owner = get_or_create_identity(request_with_cookie(), owner_response, self.db)
        owner_cookie = owner_response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]
        report = create_report(ReportCreate(category="hazard", description="Large pothole by the junction", latitude=19.0178, longitude=72.8478), request_with_cookie(owner_cookie), Response(), self.db)
        visitor_response = Response()
        visitor = get_or_create_identity(request_with_cookie(), visitor_response, self.db)
        visitor_cookie = visitor_response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]
        result = verify_report(report["id"], VoteCreate(vote="confirm"), request_with_cookie(visitor_cookie), Response(), self.db)
        self.assertEqual(result["confirms"], 1)
        with self.assertRaises(Exception) as caught:
            verify_report(report["id"], VoteCreate(vote="confirm"), request_with_cookie(visitor_cookie), Response(), self.db)
        self.assertEqual(getattr(caught.exception, "status_code", None), 409)
        self.assertIsNotNone(self.db.get(AnonymousUser, visitor.id))

    def test_enforcement_awareness_location_is_generalized(self):
        owner_response = Response()
        owner = get_or_create_identity(request_with_cookie(), owner_response, self.db)
        item = Report(user_id=owner.id, category="enforcement_awareness", description="Road safety activity", latitude=19.07654, longitude=72.87765, expires_at=datetime.now(timezone.utc) + timedelta(hours=12))
        self.db.add(item)
        self.db.commit()
        public = report_json(item)
        self.assertEqual(public["latitude"], 19.08)
        self.assertEqual(public["longitude"], 72.88)


if __name__ == "__main__":
    unittest.main()
