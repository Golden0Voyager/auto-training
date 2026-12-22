import json
import pathlib


FIX = pathlib.Path(__file__).parent / "fixtures"


class FakeGarminSource:
    def fetch_activities(self, start_date, end_date):
        return json.loads((FIX / "garmin_activities.json").read_text())

    def fetch_activity_detail(self, activity_id):
        return json.loads((FIX / "garmin_activity_detail.json").read_text())

    def fetch_activity_gear(self, activity_id):
        return [{"uuid": "shoe-uuid-1", "name": "飞影 PB 4.0", "gearType": "Shoes", "primary": True}]

    def fetch_gear(self):
        raw = json.loads((FIX / "garmin_gear.json").read_text())
        return [
            {
                "uuid": item["uuid"],
                "name": item["customMakeModel"],
                "type": item["gearTypeName"],
                "distance_km": round(item["totalDistance"] / 1000, 1),
                "max_distance_km": round(item["maximumMeters"] / 1000, 1),
                "retired": item["retired"],
                "default": item["defaultGear"],
                "raw": item,
            }
            for item in raw
        ]
