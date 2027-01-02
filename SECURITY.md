# Security policy

## Reporting a problem

Please do not post details in a public issue.

1. Use **Report a vulnerability** on the repository's
   [Security tab](https://github.com/uday-reddy27/AirSense/security).
2. If that button is not there, open an issue that only asks for a private way
   to get in touch.

Say what you found, how to repeat it and what it affects. This is a one-person
project, so replies are best effort.

Please do not test with heavy traffic, or try to read or change other people's data.

## Supported version

Only the live site and the `main` branch.

## What is in place

- HTTPS with strict browser security headers, including a content security policy
- Request size and rate limits
- Push alerts accepted only for real browser push services
- API keys kept in the host's settings and hidden from error messages
- Query strings left out of server logs
- Automated tests on every change, and scheduled dependency updates

## Known limits

- Rate limits are held in memory and reset when the server restarts.
- There are no accounts: a browser's push address is what identifies its alerts.
- The alert list has a fixed size, so a determined abuser could fill it.
- No independent security audit has been done.
