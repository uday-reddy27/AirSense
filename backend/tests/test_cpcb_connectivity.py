import unittest
from datetime import datetime, timezone
import ssl
import socket
import httpx
from app import cpcb

NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
SECRET = 'test-secret-do-not-print'


def row(**changes):
    return dict(country='India', state='Telangana', city='Hyderabad', station='Test station',
                last_update='08-12-2026 17:00:00', pollutant_id='PM2.5',
                avg_value='42', min_value='40', max_value='45') | changes


class ConnectivityTests(unittest.TestCase):
    def fail_with(self, handler, expected):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(cpcb.ProviderError) as err:
                cpcb.fetch_city(client, SECRET, 'Hyderabad', NOW)
        self.assertIn(expected, str(err.exception))
        self.assertNotIn(SECRET, str(err.exception))
        self.assertIsNone(err.exception.__cause__)

    def test_read_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout(SECRET, request=request)
        self.fail_with(handler, 'response timed out')

    def test_connect_timeout(self):
        def handler(request):
            raise httpx.ConnectTimeout(SECRET, request=request)
        self.fail_with(handler, 'connection timed out')

    def test_tls(self):
        def handler(request):
            try:
                raise ssl.SSLCertVerificationError(SECRET)
            except ssl.SSLError as exc:
                raise httpx.ConnectError(SECRET, request=request) from exc
        self.fail_with(handler, 'TLS certificate')

    def test_dns(self):
        def handler(request):
            try:
                raise socket.gaierror(SECRET)
            except socket.gaierror as exc:
                raise httpx.ConnectError(SECRET, request=request) from exc
        self.fail_with(handler, 'DNS resolution failed')

    def test_http_status(self):
        for code in (401, 403, 429, 503):
            with self.subTest(code=code):
                self.fail_with(lambda _: httpx.Response(code, text=SECRET), f'HTTP {code}')

    def test_invalid_json(self):
        self.fail_with(lambda _: httpx.Response(200, text='<html>'+SECRET+'</html>'), 'not valid JSON')

    def test_status_error(self):
        self.fail_with(lambda _: httpx.Response(200, json={'status':'error','message':SECRET}), 'API status is not ok')

    def test_missing_total(self):
        self.fail_with(lambda _: httpx.Response(200, json={'status':'ok','records':[row()]}), 'total field is missing or invalid')

    def test_zero_records(self):
        self.fail_with(lambda _: httpx.Response(200, json={'status':'ok','total':0,'records':[]}), 'zero records')

    def test_new_fields(self):
        with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'status':'ok','total':'1','records':[row()]}))) as client:
            result = cpcb.fetch_city(client, SECRET, 'Hyderabad', NOW)['records'][0]
        self.assertEqual((result['average'], result['minimum'], result['maximum']), (42,40,45))
        self.assertEqual(result['quality'], 'unit-unverified')

    def test_old_fields(self):
        legacy = row(); legacy.pop('avg_value'); legacy.pop('min_value'); legacy.pop('max_value')
        result = cpcb.normalize(legacy | {'pollutant_avg':'42','pollutant_min':'40','pollutant_max':'45'}, 'Hyderabad', NOW)
        self.assertEqual((result['average'],result['minimum'],result['maximum']), (42,40,45))

    def test_conflicting_aliases(self):
        result = cpcb.normalize(row(pollutant_avg='43'), 'Hyderabad', NOW)
        self.assertIsNone(result['average'])


if __name__ == '__main__':
    unittest.main()
