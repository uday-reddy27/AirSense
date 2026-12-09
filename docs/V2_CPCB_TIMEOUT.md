# V2.5.2 — CPCB timeout diagnostics
Apply to V2.5.1. No database or model changes. The diagnostic performs one read-only request, prints only safe status information and does not store records. It does not retry automatically.

From `C:\air-quality-system\backend` in the activated environment:

1. `python -m unittest discover -s tests -p test_cpcb_diagnose.py -v`
2. `python -m app.cpcb_diagnose --city Hyderabad`
3. If the filtered one-record request times out, `python -m app.cpcb_diagnose --unfiltered` once. If both time out, check TCP connectivity, proxy/network settings, and retry later or on a different trusted network. A timeout does not confirm credential validity or a provider-wide outage.
4. If the one-record filtered test works, `python -m app.cpcb_diagnose --city Hyderabad --limit 100`.
5. If it works, `python -m app.cpcb_collect --probe --city Hyderabad`. If a slow provider needs additional read time, explicitly use `--read-timeout 90` once. This is a per-read inactivity timeout, not an overall run deadline; pagination remains bounded by the original collector.
6. Only after the full probe succeeds, resume existing migration and collection instructions.

Do not disable TLS verification, reveal the API key, or run repeated probes after HTTP 429. Do not commit secrets. Existing collection logic, page size, and default timeout remain unchanged.
