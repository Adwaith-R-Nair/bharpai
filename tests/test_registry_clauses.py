import unittest

from bharpai import clauses, registry

GOOD = '''
schema = 1
[[vendor]]
id = "acme"
name = "Acme"
status_host = "status.acme.example"
sla_url = "https://acme.example/sla"
plan = "Enterprise"
period = "month"
commitment = "99.9"
credit_model = "tiers"
deadline_rule = "days_after_period_end"
deadline_days = 30
customer_logs_required = false
  [[vendor.tier]]
  hi = "99.9"
  hi_inclusive = false
  credit_pct = 10
  quote = "tier"
  [[vendor.quote]]
  key = "commitment"
  text = "at least 99.9% of the time"
  must_contain = ["99.9"]
  [[vendor.quote]]
  key = "deadline"
  text = "within 30 days"
  must_contain = ["30"]
  [[vendor.quote]]
  key = "tier"
  text = "below 99.9%: 10% credit"
  must_contain = ["10%"]
  [[vendor.scope]]
  name = "API"
  covered = true
  components = ["API"]
  patterns = ["Edge - *"]
'''


class RegistryTest(unittest.TestCase):
    def test_shipped_registry_loads_and_every_number_sits_in_its_quote(self):
        vendors = registry.load()
        self.assertGreaterEqual(len(vendors), 2)
        for vendor in vendors:
            if vendor.unpinned:
                continue
            self.assertIn(vendor.commitment, vendor.quote("commitment").text)
            for quote in vendor.quotes:
                for needle in quote.must_contain:
                    self.assertIn(needle, quote.text)

    def test_allow_list_is_exactly_the_registry_hosts(self):
        vendors = registry.parse(GOOD)
        self.assertEqual(registry.allowed_hosts(vendors),
                         frozenset({"status.acme.example", "acme.example"}))

    def test_scope_matching(self):
        vendor = registry.parse(GOOD)[0]
        self.assertEqual(vendor.scope_of("API").name, "API")
        self.assertEqual(vendor.scope_of("Edge - Mumbai").name, "API")
        self.assertIsNone(vendor.scope_of("Billing"))

    def test_a_number_that_is_not_in_its_quote_is_refused(self):
        with self.assertRaisesRegex(registry.RegistryError, "commitment 99.95 is not in its quote"):
            registry.parse(GOOD.replace('commitment = "99.9"', 'commitment = "99.95"'))

    def test_pinned_vendor_needs_its_quotes(self):
        broken = GOOD.replace('key = "deadline"', 'key = "something"')
        with self.assertRaisesRegex(registry.RegistryError, "needs a 'deadline' quote"):
            registry.parse(broken)

    def test_bad_values_are_refused(self):
        for old, new in (('period = "month"', 'period = "week"'),
                         ('sla_url = "https://acme.example/sla"', 'sla_url = "http://acme.example/sla"'),
                         ('deadline_days = 30', 'deadline_days = "30"'),
                         ('quote = "tier"', 'quote = "nope"'),
                         ('must_contain = ["30"]', 'must_contain = ["45"]'),
                         ('credit_pct = 10', 'credit_pct = 25'),
                         ('schema = 1', 'schema = 2')):
            with self.assertRaises(registry.RegistryError, msg=new):
                registry.parse(GOOD.replace(old, new))


class ClauseTest(unittest.TestCase):
    def setUp(self):
        self.vendor = registry.parse(GOOD)[0]

    def page(self, body):
        return f"<html><head><style>p{{}}</style><script>var x='99.9';</script></head><body>{body}</body></html>".encode()

    def test_all_quotes_present(self):
        body = "<p>We are up at least&nbsp;99.9% of the\n time.</p><p>Claim within <b>30</b> days.</p><td>below 99.9%: 10% credit</td>"
        # The deadline sentence is split by a tag, which collapses to "within 30 days".
        check = clauses.check(self.vendor, self.page(body), "abc")
        self.assertTrue(check.ok, check)
        self.assertEqual(check.reason, "OK")

    def test_changed_number_quarantines_the_vendor(self):
        body = "<p>We are up at least 99.5% of the time.</p><p>within 30 days</p><p>below 99.9%: 10% credit</p>"
        check = clauses.check(self.vendor, self.page(body), "abc")
        self.assertFalse(check.ok)
        self.assertEqual((check.reason, check.missing), ("QUOTE_MISSING", ("commitment",)))

    def test_text_inside_script_does_not_count(self):
        check = clauses.check(self.vendor, b"<script>at least 99.9% of the time within 30 days below 99.9%: 10% credit</script>", "abc")
        self.assertFalse(check.ok)

    def test_unreadable_page_and_unpinned_vendor_fail_closed(self):
        self.assertEqual(clauses.check(self.vendor, None, None, "HTTP 500").reason, "FETCH_FAILED")
        unpinned = registry.parse(GOOD + "\n[[vendor]]\n" + "\n".join([
            'id = "beta"', 'name = "Beta"', 'status_host = "status.beta.example"',
            'sla_url = "https://beta.example/sla"', 'plan = "Team"', 'period = "quarter"',
            'commitment = "99.9"', 'credit_model = "tiers"', 'deadline_rule = "days_after_period_end"',
            'deadline_days = 30', 'customer_logs_required = false', 'unpinned = true']))[1]
        check = clauses.check(unpinned, b"anything", "abc")
        self.assertEqual((check.ok, check.reason), (False, "UNPINNED"))


if __name__ == "__main__":
    unittest.main()
