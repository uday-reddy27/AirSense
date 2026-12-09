# V2.5.1 CPCB connectivity and response compatibility

Apply only on top of V2.5. This changes the complete collector and provider modules and adds independent mocked tests. No schema or model changes. SSL verification remains enabled. The timeout is now 15 seconds to connect and 45 seconds for read/write/pool operations; this is not a total request deadline. The code never prints request URLs, response bodies or exception messages containing the API key. Both documented measurement field naming schemes are accepted, but conflicting aliases are treated as missing. Units and averaging periods are not inferred.

From backend with the existing venv active:

    python -m unittest discover -s tests -p test_cpcb_connectivity.py -v
    python -m unittest discover -s tests -p test_cpcb.py -v
    python -m app.cpcb_collect --probe --city Hyderabad

The probe is read-only and does not access PostgreSQL. If still unsuccessful, report only the new safe diagnostic line. No API key, URLs containing keys or raw tracebacks. If TLS fails, check Windows clock and trusted CA configuration; never disable certificate verification. The actual API response and credentials were not verified during packaging. All 12 new mock tests passed.
