import unittest
import httpx
from app.cpcb_diagnose import diagnose


class DiagnosticTests(unittest.TestCase):
    def run_case(self, handler, **options):
        messages = []
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            code = diagnose(client, 'private-test-key', emit=messages.append, **options)
        output = '\n'.join(messages)
        self.assertNotIn('private-test-key', output)
        return code, output

    def test_filtered_minimal(self):
        def handler(request):
            self.assertEqual(request.url.params['limit'], '1')
            self.assertEqual(request.url.params['filters[city]'], 'Hyderabad')
            return httpx.Response(200, json={'status': 'ok', 'records': [{'secret': 'private-test-key'}]})
        code, output = self.run_case(handler)
        self.assertEqual(code, 0)
        self.assertIn('Records returned: 1', output)

    def test_unfiltered(self):
        def handler(request):
            self.assertNotIn('filters[city]', request.url.params)
            return httpx.Response(200, json={'status': 'ok', 'records': [{}]})
        self.assertEqual(self.run_case(handler, unfiltered=True)[0], 0)

    def test_timeout_redacted(self):
        def handler(request):
            raise httpx.ReadTimeout(str(request.url), request=request)
        code, output = self.run_case(handler)
        self.assertEqual(code, 1)
        self.assertIn('response timed out', output)

    def test_http_error(self):
        code, output = self.run_case(lambda r: httpx.Response(429, text='private-test-key'))
        self.assertEqual(code, 1)
        self.assertIn('HTTP 429', output)

    def test_invalid_json(self):
        code, output = self.run_case(lambda r: httpx.Response(200, text='private-test-key'))
        self.assertEqual(code, 1)
        self.assertIn('not valid JSON', output)

    def test_empty_or_api_error(self):
        for payload in ({'status': 'ok', 'records': []}, {'status': 'private-test-key', 'records': [{}]}):
            self.assertEqual(self.run_case(lambda r: httpx.Response(200, json=payload))[0], 1)

    def test_large_body(self):
        code, output = self.run_case(lambda r: httpx.Response(200, content=b'x'*2_000_001))
        self.assertEqual(code, 1)
        self.assertIn('size limit', output)
