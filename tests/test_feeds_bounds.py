import json
import unittest
from fractions import Fraction

from bharpai import bounds, feeds
from tests.helpers import at, feed_bytes, raw_incident


class FeedTest(unittest.TestCase):
    def test_parses_and_orders_updates(self):
        incident = feeds.parse_incident("v", raw_incident())
        self.assertEqual([u.status for u in incident.updates],
                         ["investigating", "identified", "monitoring", "resolved"])
        self.assertTrue(incident.has_timeline)

    def test_one_broken_item_never_stops_the_feed(self):
        # Each of these once ended the whole run, for every vendor, for as long as it stayed on the feed.
        for change in ({"name": "a\ud800b"}, {"id": "\ud800"}, {"created_at": "0001-01-01T00:00:00+05:00"},
                       {"created_at": "9999-12-31T23:59:59-05:00"}, {"resolved_at": "9999-12-31T23:59:59Z"},
                       {"incident_updates": [None]}, {"incident_updates": 5}):
            with self.subTest(change=change):
                body = json.dumps({"page": {"name": "p\ud800"}, "incidents": [
                    {**raw_incident(), "started_at": None, **change}, {**raw_incident(), "id": "good1"}]}).encode()
                result = feeds.parse_feed("v", body)
                self.assertEqual([incident.id for incident in result.incidents], ["good1"])
                self.assertEqual(len(result.skipped), 1)
                json.dumps([result.page_name, result.skipped], ensure_ascii=False).encode("utf-8")

    def test_unknown_values_are_rejected_not_guessed(self):
        for change in ({"impact": "catastrophic"}, {"id": "../../etc"}, {"created_at": "yesterday"}):
            raw = raw_incident()
            raw.update(change)
            raw["started_at"] = raw["created_at"]
            with self.assertRaises(feeds.FeedError):
                feeds.parse_incident("v", raw)
        raw = raw_incident()
        raw["incident_updates"][0]["affected_components"][0]["new_status"] = "on_fire"
        with self.assertRaises(feeds.FeedError):
            feeds.parse_incident("v", raw)

    def test_bad_incident_is_skipped_and_reported(self):
        bad = raw_incident(incident_id="bad1")
        bad["impact"] = "???"
        result = feeds.parse_feed("v", feed_bytes(raw_incident(), bad))
        self.assertEqual(len(result.incidents), 1)
        self.assertEqual(result.skipped[0][0], "bad1")

    def test_not_json_raises(self):
        with self.assertRaises(feeds.FeedError):
            feeds.parse_feed("v", b"<html>Server Error</html>")

    def test_vendor_edit_changes_the_hash(self):
        before = feeds.parse_incident("v", raw_incident())
        edited = raw_incident()
        edited["incident_updates"][0]["body"] = "Resolved. Root cause: a config change."
        after = feeds.parse_incident("v", edited)
        self.assertNotEqual(before.content_hash, after.content_hash)

    def test_record_round_trip_keeps_the_hash(self):
        incident = feeds.parse_incident("v", raw_incident())
        self.assertEqual(feeds.incident_from_record(incident.to_record()).content_hash,
                         incident.content_hash)

    def test_backfilled_incident_uses_the_earlier_time(self):
        raw = raw_incident(created="2026-12-17T16:00:00Z", resolved="2026-12-17T16:00:00Z", updates=[
            ("2026-12-17T16:00:00Z", "resolved", "Between 15:10 and 15:40 UTC requests failed.", [])])
        raw["started_at"] = "2026-12-17T17:10:45Z"   # when it was posted, not when it happened
        incident = feeds.parse_incident("v", raw)
        self.assertEqual(incident.created_at, at("2026-12-17T16:00:00Z"))

    def test_record_resolved_before_it_was_posted_is_kept_with_zero_span(self):
        raw = raw_incident(created="2026-12-27T10:06:00Z", resolved="2026-12-27T06:59:00Z", components=(),
                           updates=[("2026-12-27T10:06:00Z", "resolved", "From 06:59 UTC to 07:23 UTC.", [])])
        incident = feeds.parse_incident("v", raw)
        self.assertEqual(incident.created_at, incident.resolved_at)
        self.assertFalse(incident.has_timeline)

    def test_grouped_component_name_maps_to_the_plain_one(self):
        raw = raw_incident(components=("SIN1 - Singapore",), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "x",
             [("CDN - SIN1 - Singapore", "operational", "partial_outage")]),
            ("2026-12-10T11:00:00Z", "resolved", "y",
             [("CDN - SIN1 - Singapore", "partial_outage", "operational")])],
            resolved="2026-12-10T11:00:00Z")
        incident = feeds.parse_incident("v", raw)
        self.assertEqual(bounds.component_names(incident), ("SIN1 - Singapore",))


class BoundsTest(unittest.TestCase):
    def setUp(self):
        self.incident = feeds.parse_incident("v", raw_incident())
        self.now = at("2026-12-30T00:00:00Z")

    def test_strict_is_major_outage_only(self):
        windows = bounds.windows_for(self.incident, "Functions", self.now)
        self.assertEqual(bounds.total_seconds(list(windows.strict)), 3600)
        self.assertEqual(bounds.total_seconds(list(windows.broad)), 7200)
        self.assertLessEqual(bounds.total_seconds(list(windows.strict)),
                             bounds.total_seconds(list(windows.broad)))

    def test_component_without_timeline_gets_whole_span_as_upper_bound_only(self):
        raw = raw_incident(components=("Functions", "Data Cache"))
        windows = bounds.windows_for(feeds.parse_incident("v", raw), "Data Cache", self.now)
        self.assertEqual(windows.strict, ())
        self.assertEqual(bounds.total_seconds(list(windows.broad)), 7200)
        self.assertFalse(windows.has_timeline)

    def test_unrelated_component_gets_nothing(self):
        windows = bounds.windows_for(self.incident, "Dashboard", self.now)
        self.assertEqual((windows.strict, windows.broad), ((), ()))

    def test_open_incident_runs_to_now_and_is_flagged(self):
        raw = raw_incident(resolved=None, updates=[
            ("2026-12-29T22:00:00Z", "investigating", "x", [("Functions", "operational", "major_outage")])],
            created="2026-12-29T22:00:00Z")
        windows = bounds.windows_for(feeds.parse_incident("v", raw), "Functions", self.now)
        self.assertTrue(windows.open_ended)
        self.assertEqual(bounds.total_seconds(list(windows.strict)), 7200)

    def test_maintenance_status_is_not_downtime(self):
        raw = raw_incident(updates=[
            ("2026-12-10T10:00:00Z", "investigating", "x", [("Functions", "operational", "under_maintenance")]),
            ("2026-12-10T12:00:00Z", "resolved", "y", [("Functions", "under_maintenance", "operational")])])
        windows = bounds.windows_for(feeds.parse_incident("v", raw), "Functions", self.now)
        self.assertEqual(windows.broad, ())

    def test_incident_with_no_components_is_filed_as_unattributed(self):
        raw = raw_incident(components=(), updates=[
            ("2026-12-10T10:00:00Z", "investigating", "Some users cannot log in.", []),
            ("2026-12-10T12:00:00Z", "resolved", "Fixed.", [])])
        incident = feeds.parse_incident("v", raw)
        self.assertEqual(bounds.component_names(incident), (bounds.UNATTRIBUTED,))
        windows = bounds.windows_for(incident, bounds.UNATTRIBUTED, self.now)
        self.assertEqual((windows.strict, bounds.total_seconds(list(windows.broad))), ((), 7200))
        # An incident that does name components never also lands in the unattributed bucket.
        self.assertEqual(bounds.windows_for(self.incident, bounds.UNATTRIBUTED, self.now).broad, ())

    def test_merge_joins_overlaps_and_drops_empty(self):
        a, b, c, d = (at(f"2026-12-10T1{n}:00:00Z") for n in range(4))
        self.assertEqual(bounds.merge([(b, c), (a, b), (b, b), (a, c)]), [(a, c)])
        self.assertEqual(bounds.total_seconds([(a, c), (b, d)]), 3 * 3600)
        self.assertEqual(bounds.clip([(a, d)], b, c), [(b, c)])

    def test_crossing_time_is_when_the_allowance_runs_out(self):
        a, b, c, d = (at(f"2026-12-10T1{n}:00:00Z") for n in range(4))
        self.assertEqual(bounds.crossing_time([(a, b), (c, d)], Fraction(5400)), at("2026-12-10T12:30:00Z"))
        self.assertIsNone(bounds.crossing_time([(a, b)], Fraction(3600)))
        self.assertEqual(bounds.crossing_time([(a, b)], Fraction(0)), a)


if __name__ == "__main__":
    unittest.main()
