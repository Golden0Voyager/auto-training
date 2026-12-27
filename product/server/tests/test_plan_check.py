import json
from datetime import date

from boxgrid.plan_check import CheckResult, check_today, check_week

PROFILE = {"timezone": "Asia/Shanghai"}
TODAY = date(2026, 12, 26)


def _session(day, type_, km, **kw):
    session = {
        "week_index": 1,
        "day_of_week": day,
        "session_type": type_,
        "distance_km": km,
        "intensity": "easy",
    }
    session.update(kw)
    return session


def _activity(day, km, load, **kw):
    activity = {
        "started_at": f"2026-12-{day:02d}T07:00:00",
        "distance_m": None if km is None else km * 1000,
        "training_load": load,
        "avg_pace_s_per_km": 360,
    }
    activity.update(kw)
    return activity


def _four_weeks(total=160.0, max_km=50.0):
    remaining = (total - max_km) / 3.0
    return [
        _activity(4, max_km, 40),
        _activity(11, remaining, 40),
        _activity(18, remaining, 40),
        _activity(25, remaining, 40),
    ]


def _four_weeks_longest_18():
    return [
        _activity(25, 18, 40),
        _activity(24, 11, 40),
        _activity(23, 11, 40),
        _activity(18, 14, 40),
        _activity(17, 13, 40),
        _activity(16, 13, 40),
        _activity(11, 14, 40),
        _activity(10, 13, 40),
        _activity(9, 13, 40),
        _activity(4, 14, 40),
        _activity(3, 13, 40),
        _activity(2, 13, 40),
    ]


def _reasons_text(result):
    return " ".join(result.reasons)


def test_week_volume_jump_is_adjust():
    sessions = [_session(1, "easy", 60)]
    recent = [_activity(1, 40, 40), _activity(8, 42, 40), _activity(15, 38, 40)]
    result = check_week(
        sessions, recent, {}, {"timezone": "Asia/Shanghai"}, date(2026, 12, 26)
    )
    assert result.status == "adjust"
    assert any("周量" in r for r in result.reasons)


def test_insufficient_data():
    result = check_week([_session(1, "easy", 60)], [], {}, {}, date(2026, 12, 26))
    assert result.status == "insufficient_data"


def test_today_after_hard_is_adjust():
    result = check_today(
        {"session_type": "interval"},
        [_activity(25, 20, 120)],
        {},
        {"timezone": "Asia/Shanghai"},
        date(2026, 12, 26),
    )
    assert result.status == "adjust"


def test_week_volume_under_threshold_is_on_track():
    result = check_week(
        [_session(1, "easy", 44)], _four_weeks(), {}, PROFILE, TODAY
    )
    assert result.status == "on_track"
    assert any("周量" in line or "按计划" in line for line in result.reasons)


def test_week_volume_at_15_percent_is_adjust():
    result = check_week(
        [_session(1, "easy", 46)], _four_weeks(), {}, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("周量" in reason for reason in result.reasons)


def test_week_volume_at_25_percent_uses_stronger_reason():
    result = check_week(
        [_session(1, "easy", 50)], _four_weeks(), {}, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any(
        "降量" in reason or "增加休息" in reason for reason in result.reasons
    )


def test_week_volume_single_week_is_insufficient():
    sessions = [
        _session(1, "easy", 10),
        _session(3, "easy", 10),
        _session(5, "easy", 10),
        _session(6, "easy", 10),
    ]
    recent = [_activity(22, 20, 40), _activity(24, 20, 40)]
    result = check_week(sessions, recent, {}, PROFILE, TODAY)
    assert result.status == "insufficient_data"
    assert "数据不足" in _reasons_text(result)


def test_week_long_jump_is_adjust():
    sessions = [_session(3, "easy", 6), _session(6, "long", 24)]
    result = check_week(
        sessions, _four_weeks_longest_18(), {}, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("长距离" in reason for reason in result.reasons)


def test_week_long_jump_at_10_percent_is_on_track():
    sessions = [_session(3, "easy", 6), _session(6, "long", 19.8)]
    result = check_week(
        sessions, _four_weeks_longest_18(), {}, PROFILE, TODAY
    )
    assert result.status == "on_track"


def test_week_consecutive_hard_days_is_adjust():
    sessions = [
        _session(2, "interval", 10),
        _session(3, "tempo", 10),
        _session(5, "easy", 5),
    ]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "adjust"
    assert any("连续" in reason for reason in result.reasons)


def test_week_no_easy_or_rest_is_adjust():
    sessions = [
        _session(1, "interval", 10),
        _session(3, "tempo", 10),
        _session(5, "long", 10),
    ]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "adjust"
    assert any("轻松" in reason for reason in result.reasons)


def test_week_strength_adjacent_to_hard_is_adjust():
    sessions = [
        _session(1, "strength", None),
        _session(2, "interval", 10),
        _session(3, "strength", None),
        _session(5, "easy", 5),
    ]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "adjust"
    assert any("力量" in reason for reason in result.reasons)


def test_week_single_strength_adjacent_is_adjust():
    sessions = [
        _session(1, "strength", None),
        _session(2, "interval", 10),
        _session(5, "easy", 5),
    ]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "adjust"
    assert any("力量" in reason for reason in result.reasons)


def test_week_single_strength_not_adjacent_is_on_track():
    sessions = [
        _session(1, "strength", None),
        _session(3, "interval", 10),
        _session(5, "easy", 5),
    ]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "on_track"
    assert not any("力量" in reason for reason in result.reasons)


def test_week_race_taper_not_reduced_is_adjust():
    profile = {
        **PROFILE,
        "goal": {"type": "race", "race_date": "2027-01-05"},
    }
    result = check_week(
        [_session(1, "easy", 40)], _four_weeks(), {}, profile, TODAY
    )
    assert result.status == "adjust"
    assert any("减量" in reason for reason in result.reasons)


def test_week_race_taper_reduced_is_on_track():
    profile = {
        **PROFILE,
        "goal": {"type": "race", "race_date": "2027-01-05"},
    }
    sessions = [
        _session(1, "easy", 7.5),
        _session(3, "easy", 7.5),
        _session(5, "easy", 7.5),
        _session(6, "easy", 7.5),
    ]
    result = check_week(sessions, _four_weeks(), {}, profile, TODAY)
    assert result.status == "on_track"


def test_week_plan_race_date_triggers_taper():
    result = check_week(
        [_session(1, "easy", 40)],
        _four_weeks(),
        {},
        PROFILE,
        TODAY,
        plan_race_date="2027-01-05",
    )
    assert result.status == "adjust"
    assert any("减量" in reason for reason in result.reasons)
    assert result.metrics["days_to_race"] == 10


def test_week_missing_distance_is_insufficient():
    result = check_week(
        [_session(1, "easy", None)], _four_weeks(), {}, PROFILE, TODAY
    )
    assert result.status == "insufficient_data"
    assert "数据不足" in _reasons_text(result)


def test_week_partial_missing_distance_is_insufficient():
    sessions = [_session(1, "easy", 30), _session(3, "easy", None)]
    result = check_week(sessions, _four_weeks(), {}, PROFILE, TODAY)
    assert result.status == "insufficient_data"


def test_week_missing_profile_is_insufficient():
    result = check_week([_session(1, "easy", 60)], _four_weeks(), {}, {}, TODAY)
    assert result.status == "insufficient_data"


def test_week_bad_activity_data_does_not_raise():
    recent = [
        {"started_at": "not-a-date", "distance_m": "oops", "training_load": "x"},
        {"started_at": None, "distance_m": -5, "training_load": None},
    ]
    result = check_week([_session(1, "easy", 10)], recent, {}, PROFILE, TODAY)
    assert isinstance(result, CheckResult)
    assert result.status in {"adjust", "on_track", "rest", "insufficient_data"}


def test_week_result_serializes():
    result = check_week(
        [_session(1, "easy", 60)], _four_weeks(), {}, PROFILE, TODAY
    )
    payload = result.to_dict()
    assert set(payload) == {"status", "reasons", "evidence", "metrics"}
    assert payload["status"] == result.status
    assert "planned_week_km" in payload["metrics"]
    json.dumps(payload)


def test_today_easy_after_long_is_on_track():
    result = check_today(
        {"session_type": "easy"}, [_activity(25, 20, 40)], {}, PROFILE, TODAY
    )
    assert result.status == "on_track"


def test_today_easy_after_easy_is_on_track():
    result = check_today(
        {"session_type": "interval"}, [_activity(25, 8, 40)], {}, PROFILE, TODAY
    )
    assert result.status == "on_track"


def test_today_load_spike_is_adjust():
    recent = [
        _activity(20, 8, 80),
        _activity(22, 8, 80),
        _activity(24, 8, 80),
        _activity(5, 8, 40),
        _activity(10, 8, 40),
        _activity(15, 8, 40),
    ]
    result = check_today(
        {"session_type": "easy"}, recent, {}, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("负荷" in reason or "7 天" in reason for reason in result.reasons)


def test_today_no_activities_is_insufficient():
    result = check_today({"session_type": "easy"}, [], {}, PROFILE, TODAY)
    assert result.status == "insufficient_data"


def test_today_missing_session_type_is_insufficient():
    result = check_today({}, [_activity(25, 8, 40)], {}, PROFILE, TODAY)
    assert result.status == "insufficient_data"


def test_today_uses_str_key_classification():
    recent = [
        _activity(25, 8, 40, id=42),
    ]
    classifications = {
        "42": {"run_type": "hard", "intensity": "hard"},
    }
    result = check_today(
        {"session_type": "tempo"}, recent, classifications, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("昨天" in reason or "轻松" in reason for reason in result.reasons)


def test_today_missing_classification_does_not_use_absolute_load():
    result = check_today(
        {"session_type": "interval"},
        [_activity(25, 10, 120)],
        {},
        PROFILE,
        TODAY,
    )
    assert result.status == "on_track"
    assert result.metrics["yesterday_run_types"] == ["easy"]
    assert not any("昨天" in reason for reason in result.reasons)


def test_today_intensity_only_classification_is_hard():
    recent = [
        _activity(25, 8, 40, id=42),
    ]
    classifications = {
        "42": {"intensity": "hard"},
    }
    result = check_today(
        {"session_type": "interval"}, recent, classifications, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("昨天" in reason for reason in result.reasons)


def test_today_unclassified_falls_back_to_distance():
    recent = [
        _activity(25, 20, 40, id=42),
    ]
    classifications = {
        "42": {"run_type": "unclassified", "intensity": "easy"},
    }
    result = check_today(
        {"session_type": "interval"}, recent, classifications, PROFILE, TODAY
    )
    assert result.status == "adjust"


def test_today_consecutive_prior_hard_days_is_adjust():
    recent = [
        _activity(24, 8, 80, id=1),
        _activity(25, 8, 80, id=2),
    ]
    classifications = {
        1: {"run_type": "hard", "intensity": "hard"},
        2: {"run_type": "hard", "intensity": "hard"},
    }
    result = check_today(
        {"session_type": "interval"}, recent, classifications, PROFILE, TODAY
    )
    assert result.status == "adjust"
    assert any("连续" in reason for reason in result.reasons)


def test_today_pace_without_threshold_is_insufficient():
    recent = [
        {
            "started_at": "2026-12-25T07:00:00",
            "distance_m": None,
            "training_load": None,
            "avg_pace_s_per_km": 300,
            "duration_s": 3600,
        }
    ]
    result = check_today({"session_type": "interval"}, recent, {}, PROFILE, TODAY)
    assert result.status == "insufficient_data"


def test_today_corrupt_activity_does_not_raise():
    recent = [
        {"started_at": "bad", "distance_m": "x", "training_load": None},
    ]
    result = check_today({"session_type": "interval"}, recent, {}, PROFILE, TODAY)
    assert isinstance(result, CheckResult)
    assert result.status == "insufficient_data"


def test_today_rest_session_is_on_track():
    result = check_today(
        {"session_type": "rest"}, [_activity(25, 20, 120)], {}, PROFILE, TODAY
    )
    assert result.status == "on_track"


def test_today_rest_without_activities_is_on_track():
    result = check_today({"session_type": "rest"}, [], {}, PROFILE, TODAY)
    assert result.status == "on_track"
