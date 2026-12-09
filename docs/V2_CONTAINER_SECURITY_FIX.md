# AirSense V2.8.3 — Debian package epoch validation correction

Supersedes V2.8.2. All 16 apt upgrades succeeded in the supplied Docker log;
its validation failed after libblkid1 because V2.8.2 used the bsdutils epoch
for all util-linux binary packages. Debian versions without an epoch have
implicit epoch zero. Do not strip epochs globally or bypass validation.

The corrected Dockerfile retains the same apt upgrades and all unrelated
configuration. Minimum versions for the ten reported package findings:

| Package | Minimum version |
| --- | --- |
| bsdutils | 1:2.38.1-5+deb12u4 |
| libblkid1, libmount1, libsmartcols1, libuuid1, mount, util-linux, util-linux-extra | 2.38.1-5+deb12u4 |
| libc-bin, libc6 | 2.36-9+deb12u15 |

Versions were taken from the actual successful apt downloads and installation
log provided by the developer. Trivy remains unchanged; passing this gate
is not proof that the image has no other vulnerabilities.

## Windows CMD, from repository root

```
git diff --check
docker compose build --pull backend
docker compose run --rm --no-deps -T --entrypoint dpkg-query backend -W bsdutils libblkid1 libmount1 libsmartcols1 libuuid1 mount util-linux util-linux-extra libc-bin libc6
docker compose build --pull frontend
```

A normal build can reuse unchanged dependency layers. Use --no-cache if a
fresh full rebuild is necessary. No database migration or model retraining
is required. Verify the unified cloud image with the existing GitHub release
validation workflow after pushing the corrected Dockerfile and documentation.
Do not disable the Trivy scan or rerun an old commit expecting this fix.

## Validation performed

Shell syntax validation and 14 simulated installed-package checks with real
Debian dpkg --compare-versions and mocked dpkg-query: actual patched versions
from the supplied log, newer versions, rejection of each of the ten older
versions individually, rejection of a missing package, rejection of a package
not in installed state. Docker is unavailable in the authoring environment;
actual container build and Trivy scan must be verified locally/in CI.
