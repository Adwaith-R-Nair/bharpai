import unittest
from unittest import mock

from bharpai import netpolicy

POLICY = netpolicy.Policy(frozenset({"status.example.com", "example.com"}))


class PolicyTest(unittest.TestCase):
    def denied(self, url, code, method="GET"):
        with self.assertRaises(netpolicy.Denied) as caught:
            POLICY.check(url, method)
        self.assertEqual(caught.exception.code, code)

    def test_listed_host_is_allowed(self):
        self.assertEqual(POLICY.check("https://status.example.com/api/v2/incidents.json"), "status.example.com")

    def test_everything_else_is_denied(self):
        self.denied("https://evil.example.net/", "HOST_NOT_ALLOWED")
        self.denied("https://sub.status.example.com/", "HOST_NOT_ALLOWED")
        self.denied("https://status.example.com.evil.net/", "HOST_NOT_ALLOWED")
        self.denied("http://status.example.com/", "SCHEME_NOT_ALLOWED")
        self.denied("file:///etc/passwd", "SCHEME_NOT_ALLOWED")
        self.denied("https://status.example.com:8443/", "PORT_NOT_ALLOWED")
        self.denied("https://user:pw@status.example.com/", "USERINFO_NOT_ALLOWED")
        self.denied("https://status.example.com/a b", "URL_MALFORMED")
        self.denied("https://169.254.169.254/latest/meta-data", "HOST_NOT_ALLOWED")
        self.denied("https://status.example.com/", "METHOD_NOT_ALLOWED", method="POST")

    def test_userinfo_trick_does_not_reach_another_host(self):
        self.denied("https://status.example.com@evil.example.net/", "USERINFO_NOT_ALLOWED")


class FetchTest(unittest.TestCase):
    def fetch(self, replies, url="https://example.com/a", **kwargs):
        calls = []

        def fake(current, timeout):
            calls.append(current)
            return replies.pop(0)

        with mock.patch.object(netpolicy, "_once", fake):
            result = netpolicy.fetch(POLICY, url, sleep=lambda _s: None, **kwargs)
        return result, calls

    def test_plain_success(self):
        result, calls = self.fetch([(200, "text/html", b"hello", None)])
        self.assertEqual(result.body, b"hello")
        self.assertEqual(len(result.sha256), 64)
        self.assertEqual(calls, ["https://example.com/a"])

    def test_redirect_to_unlisted_host_is_denied(self):
        with self.assertRaises(netpolicy.Denied):
            self.fetch([(302, "", b"", "https://evil.example.net/steal")])

    def test_redirect_to_listed_host_is_followed(self):
        result, calls = self.fetch([(301, "", b"", "https://status.example.com/b"),
                                    (200, "text/html", b"ok", None)])
        self.assertEqual(result.final_url, "https://status.example.com/b")
        self.assertEqual(len(calls), 2)

    def test_server_error_is_retried_then_succeeds(self):
        result, calls = self.fetch([(503, "", b"", None), (200, "", b"ok", None)])
        self.assertEqual(result.attempts, 2)

    def test_error_page_body_is_never_returned(self):
        with self.assertRaises(netpolicy.FetchFailed):
            self.fetch([(500, "text/html", b"<h1>Server Error</h1>", None)] * 3)
        with self.assertRaises(netpolicy.FetchFailed):
            self.fetch([(404, "text/html", b"missing", None)])

    def test_oversized_reply_is_refused(self):
        with self.assertRaises(netpolicy.FetchFailed):
            self.fetch([(200, "", b"x" * (netpolicy.MAX_BYTES + 1), None)])

    def test_redirect_loop_ends(self):
        with self.assertRaises(netpolicy.FetchFailed):
            self.fetch([(302, "", b"", "https://example.com/a")] * 10)


if __name__ == "__main__":
    unittest.main()
