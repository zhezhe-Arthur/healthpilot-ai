from datetime import datetime
from math import inf, nan

import pytest
from pydantic import ValidationError

from app.schemas.health_profile import ActivityLevel, HealthProfileResponse as Profile
from tests.shared.profile_fixtures import profile_data


def test_java_fields_aliases_and_nullable_values():
    data = profile_data()
    profile = Profile.model_validate(data)
    assert profile.height_cm == 175.5
    assert profile.activity_level is ActivityLevel.MODERATE
    assert profile.updated_at == datetime(2026, 12, 16, 9, 0, 0, 124567)
    assert profile.model_dump(mode="json", by_alias=True) == data
    nullable = ["birthYear", "heightCm", "activityLevel", "sleepSchedule", "healthNotes"]
    result = Profile.model_validate(profile_data(**dict.fromkeys(nullable)))
    assert all(result.model_dump(by_alias=True)[name] is None for name in nullable)


@pytest.mark.parametrize("field,bad", [
    ("id", 0), ("id", True), ("id", 2**63), ("version", -1), ("version", 0.0),
    ("heightCm", 29), ("heightCm", 301), ("heightCm", nan), ("heightCm", inf),
    ("heightCm", "175.50"), ("birthYear", 1899), ("birthYear", 2101),
    ("activityLevel", "UNKNOWN"), ("healthNotes", "私" * 1001),
    ("sleepSchedule", "x" * 101), ("timezone", " \t"), ("timezone", "x" * 65),
    ("createdAt", "2026-02-30T12:00:00"), ("updatedAt", "2026-01-02"),
    ("createdAt", "2026-01-02T00:00:00Z"), ("updatedAt", 1), ("userId", 1),
])
def test_invalid_profile(field, bad):
    with pytest.raises(ValidationError) as error:
        Profile.model_validate(profile_data(**{field: bad}))
    assert "虚构备注" not in str(error.value)
    assert "私" * 8 not in str(error.value)


@pytest.mark.parametrize("field", profile_data())
def test_all_fields_must_be_present(field):
    data = profile_data()
    del data[field]
    with pytest.raises(ValidationError):
        Profile.model_validate(data)


def test_revalidate_instance_preserves_local_time_and_rejects_mutation():
    profile = Profile.model_validate(profile_data())
    assert Profile.model_validate(profile) == profile
    profile.version = -1
    with pytest.raises(ValidationError) as error:
        Profile.model_validate(profile)
    assert error.value.errors(include_input=False)[0]["loc"] == ("version",)
