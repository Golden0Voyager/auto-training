from boxgrid.garmin_source import GarminSource


class StubClient:
    def get_user_profile(self):
        return {"id": 12345}

    def get_gear(self, user_profile_number):
        assert user_profile_number == "12345"
        return [
            {
                "uuid": "u-active",
                "customMakeModel": "在役跑鞋",
                "gearTypeName": "Shoes",
                "gearStatusName": "active",
                "maximumMeters": 643000.0,
            },
            {
                "uuid": "u-retired-status",
                "customMakeModel": "Garmin 停用跑鞋",
                "gearTypeName": "Shoes",
                "gearStatusName": "retired",
                "dateEnd": "2026-02-25T00:49:29.0",
                "maximumMeters": 643000.0,
            },
            {
                "uuid": "u-retired-bool",
                "customMakeModel": "布尔退役跑鞋",
                "gearTypeName": "Shoes",
                "retired": True,
            },
        ]

    def get_gear_stats(self, uuid):
        return {"totalDistance": 565485.94, "totalActivities": 62}


def test_fetch_gear_maps_garmin_status_name_to_retired_and_stats_km():
    items = GarminSource(StubClient()).fetch_gear()
    by_uuid = {item["uuid"]: item for item in items}

    assert by_uuid["u-active"]["retired"] is False
    assert by_uuid["u-retired-status"]["retired"] is True
    assert by_uuid["u-retired-bool"]["retired"] is True
    assert by_uuid["u-active"]["distance_km"] == 565.5
    assert by_uuid["u-active"]["max_distance_km"] == 643.0


def test_fetch_gear_returns_none_distance_when_stats_fails():
    class FailingStatsClient(StubClient):
        def get_gear_stats(self, uuid):
            raise RuntimeError("stats temporarily unavailable")

    items = GarminSource(FailingStatsClient()).fetch_gear()
    assert all(item["distance_km"] is None for item in items)


def test_fetch_gear_returns_none_distance_when_stats_missing_total():
    class EmptyStatsClient(StubClient):
        def get_gear_stats(self, uuid):
            return {}

    items = GarminSource(EmptyStatsClient()).fetch_gear()
    assert all(item["distance_km"] is None for item in items)
