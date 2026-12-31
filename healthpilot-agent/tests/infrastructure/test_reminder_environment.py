from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api import reminder_environment as endpoint
from app.config import settings
from app.infrastructure import replay_protection, service_auth
from app.main import create_app


PATH = "/internal/api/v1/environment/reminder"
LOCATION = {"regionKey": "test-ny", "name": "测试地点", "country": "测试国家",
            "countryCode": "US", "latitude": 40.7, "longitude": -74.0, "timezone": "America/New_York"}
NOW = datetime(2026, 11, 2, 3, tzinfo=timezone.utc)


@pytest.fixture
def api(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(service_auth, "load_public_key", key.public_key)
    seen = set()

    def consume(context):
        if context.jti in seen:
            raise replay_protection.ReplayAttackError("already used")
        seen.add(context.jti)

    monkeypatch.setattr(replay_protection, "consume_service_jwt", consume)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(endpoint, "datetime", FixedClock)
    app = create_app()
    service = Mock()
    app.state.environment_service = service

    def headers(purpose="scheduled_environment", *, expired=False, extra=None):
        issued = int(datetime.now(timezone.utc).timestamp()) - (60 if expired else 0)
        claims = {"iss": settings.service_jwt_issuer, "aud": settings.service_jwt_audience,
                  "sub": "71", "iat": issued, "exp": issued + 30, "jti": str(uuid4()), "token_type": "service"}
        if purpose is not None:
            claims["purpose"] = purpose
        claims.update(extra or {})
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    return TestClient(app), service, headers


def observations(*, age=10, alert_age=10, alerts=(), no_air=False):
    def source(minutes):
        return SimpleNamespace(updated_at=None, fetched_at=NOW - timedelta(minutes=minutes))

    return SimpleNamespace(
        current_weather=SimpleNamespace(source=source(age), condition="晴\n朗", temperature_c=21.5,
                                        humidity_percent=60),
        air_quality=None if no_air else SimpleNamespace(source=source(age), indexes=[
            SimpleNamespace(standard_code="us-aqi", aqi=35),
        ]),
        sunlight=[SimpleNamespace(local_date=NOW.date(), daylight_minutes=1),
                  SimpleNamespace(local_date=NOW.date() - timedelta(days=1), daylight_minutes=600)],
        weather_alerts=SimpleNamespace(source=source(alert_age), alerts=alerts),
    )


def test_collects_fresh_dynamic_fields_and_uses_local_day(api):
    http, service, headers = api
    service.collect.return_value = observations()
    response = http.post(PATH, json=LOCATION, headers=headers())
    assert response.status_code == 200
    assert response.json() == {"region_key": "test-ny", "status": "COMPLETE", "weather_condition": "晴 朗",
                               "temperature_c": 21.5, "humidity_percent": 60.0, "aqi": 35.0,
                               "aqi_standard": "us-aqi", "daylight_minutes": 600, "alert_present": False}
    args, kwargs = service.collect.call_args
    assert args[0].timezone == "America/New_York"
    assert kwargs == {"fields": {"current_weather", "air_quality", "sunlight", "weather_alerts"},
                      "refresh_dynamic": True}


def test_degrades_stale_data_and_distinguishes_failed_alert_lookup(api):
    http, service, headers = api
    service.collect.return_value = observations(age=121, alert_age=121, no_air=True)
    payload = http.post(PATH, json=LOCATION, headers=headers()).json()
    assert payload["status"] == "PARTIAL"
    assert payload["temperature_c"] is payload["aqi"] is payload["alert_present"] is None
    service.collect.return_value.sunlight = []
    assert http.post(PATH, json=LOCATION, headers=headers()).json()["status"] == "UNAVAILABLE"


def test_reports_a_current_alert_and_ignores_expired_alerts(api):
    http, service, headers = api
    expired = SimpleNamespace(message_type="alert", expires_at=NOW)
    active = SimpleNamespace(message_type="alert", expires_at=NOW + timedelta(hours=1))
    cancelled = SimpleNamespace(message_type="cancel", expires_at=None)
    service.collect.return_value = observations(alerts=[expired, cancelled])
    assert http.post(PATH, json=LOCATION, headers=headers()).json()["alert_present"] is False
    service.collect.return_value = observations(alerts=[expired, active])
    assert http.post(PATH, json=LOCATION, headers=headers()).json()["alert_present"] is True


def test_requires_scheduled_token_and_rejects_replay(api):
    http, service, headers = api
    assert http.post(PATH, json=LOCATION, headers=headers(None)).status_code == 403
    assert http.post(PATH, json=LOCATION, headers=headers(expired=True)).status_code == 401
    assert http.post(PATH, json=LOCATION, headers=headers("other")).status_code == 401
    service.collect.assert_not_called()
    service.collect.return_value = observations()
    bearer = headers()
    assert http.post(PATH, json=LOCATION, headers=bearer).status_code == 200
    assert http.post(PATH, json=LOCATION, headers=bearer).status_code == 401
    service.collect.assert_called_once()


def test_background_token_cannot_enter_chat_resume_or_ack(api):
    http, service, headers = api
    thread, proposal = str(uuid4()), str(uuid4())
    resume = {"threadId": thread, "proposalId": proposal, "decisionId": "1", "decisionVersion": 0}
    assert http.post("/api/v1/agent/chat", json={"message": "test"}, headers=headers()).status_code == 403
    assert http.post("/api/v1/agent/resume/ack", json=resume, headers=headers()).status_code == 403
    assert http.post("/api/v1/agent/resume", json={
        **resume, "decisionType": "MEMORY_CHANGE", "status": "REJECTED", "resultReference": None,
        "resolvedAt": "2026-11-02T03:00:00Z",
    }, headers=headers()).status_code == 403
    service.collect.assert_not_called()
