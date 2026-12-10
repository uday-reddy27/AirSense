import contextlib
from email.message import Message
import io
import unittest
import httpx
from public_smoke import check_anonymous_cookies
from environment_cloud_smoke import report_http_error


def headers(*values):
    h = Message()
    for value in values:
        h['Set-Cookie'] = value
    return h


class CookieTests(unittest.TestCase):
    def test_no_cookies(self):
        check_anonymous_cookies(headers())
        check_anonymous_cookies(headers(), True)

    def test_catalyst_multiple_headers(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            check_anonymous_cookies(headers('zalb_4e1fade73c=secret; Secure; HttpOnly', 'ZD_CSRF_TOKEN=secret; Path=/'), True)
        self.assertNotIn('secret', out.getvalue())

    def test_session_after_infrastructure(self):
        with self.assertRaisesRegex(RuntimeError, 'AirSense session'):
            check_anonymous_cookies(headers('zalb_4e1fade73c=x', 'airsense_session=secret; HttpOnly'), True)

    def test_combined_header_rejected(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('zalb_4e1fade73c=x; Secure, airsense_session=secret'), True)

    def test_session_deletion_rejected(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('airsense_session=; Max-Age=0'), True)

    def test_local_strict(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('ZD_CSRF_TOKEN=x'))

    def test_unknown_cookie_rejected(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('other_session=x'), True)

    def test_malformed_cookie_rejected(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('bad header'), True)

    def test_imitation_rejected(self):
        with self.assertRaises(RuntimeError):
            check_anonymous_cookies(headers('zalb_fake=x'), True)


class DiagnosticTests(unittest.TestCase):
    def output(self, response):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            report_http_error(response)
        return out.getvalue()

    def test_known_detail_and_retry(self):
        result = self.output(httpx.Response(503, json={'detail':'OpenAQ quota reached; retry later'}, headers={'Retry-After':'300'}))
        self.assertIn('OpenAQ quota reached', result)
        self.assertIn('300 seconds', result)

    def test_unknown_detail_not_printed(self):
        self.assertEqual(self.output(httpx.Response(503, json={'detail':'secret key'})), '')

    def test_non_json(self):
        self.assertEqual(self.output(httpx.Response(503, text='private proxy error')), '')

    def test_untrusted_retry_header(self):
        self.assertEqual(self.output(httpx.Response(503, headers={'Retry-After':'secret'})), '')

    def test_nonstring_detail(self):
        self.assertEqual(self.output(httpx.Response(503, json={'detail':['secret']})), '')


if __name__ == '__main__':
    unittest.main()
