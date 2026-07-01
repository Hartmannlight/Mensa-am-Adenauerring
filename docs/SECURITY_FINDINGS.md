# Current container scan findings

Scan date: 2026-07-01  
Scanner: Trivy 0.72.0  
Image: local candidate built from the pinned Python 3.13 slim-bookworm digest

The scan reports 13 High/Critical occurrences representing 10 unique CVEs:

| CVE | Severity | Debian package | Vendor fix |
|---|---|---|---|
| CVE-2023-45853 | Critical | zlib1g | unavailable |
| CVE-2025-69720 | High | libtinfo6 | unavailable |
| CVE-2025-7458 | Critical | libsqlite3-0 | unavailable |
| CVE-2026-42496 | Critical | perl-base | unavailable |
| CVE-2026-42497 | High | perl-base | unavailable |
| CVE-2026-48962 | High | perl-base | unavailable |
| CVE-2026-54369 | High | libacl1 | unavailable |
| CVE-2026-54371 | High | libattr1 | unavailable |
| CVE-2026-8376 | Critical | perl-base | unavailable |
| CVE-2026-9538 | High | perl-base | unavailable |

Trivy reported zero currently fixable High/Critical findings in the separate
fixable gate. These entries are not accepted exceptions and are not suppressed:
the weekly candidate workflow retains the complete report. Renovate tracks the
Python base-image digest so an upstream Debian/Python image refresh is tested as
soon as it becomes available.

After the GitHub repository exists, create one tracking issue for this set and
link subsequent weekly reports. Reassess exploitability and runtime exposure
instead of assuming that “unfixed” means harmless.
