# Security and container release policy

Owner: repository maintainers  
Last reviewed: 2026-07-01  
Next review: 2026-10-01

## Scope and supported train

This policy covers Python dependencies, GitHub Actions, Docker base images,
candidate container builds, vulnerability checks, and intended container
publication. It does not deploy the bot or run database migrations in
production.

The application is currently pre-1.0 (`0.2.x`) and supports Python 3.12 and
3.13. CI validates both interpreters. Container validation currently covers
Linux amd64 only; multi-architecture publication is not approved.

## Dependency ownership

Renovate is the only bot that may open dependency or vulnerability-fix pull
requests. Dependabot Alerts remains enabled as a vulnerability data source.
Dependabot version updates and Dependabot security-update pull requests must
remain disabled to avoid duplicate updates.

`uv.lock` is committed. CI uses uv 0.11.21 and rejects stale lock metadata with
`uv lock --check`; installation uses `uv sync --locked`. Runtime container
builds install only the locked main dependencies.

## Automerge matrix

All automerge requires GitHub platform auto-merge and every required check.
Renovate must never bypass branch protection.

| Update | Policy |
|---|---|
| Vulnerability fix with an available fixed version | Automerge after required checks |
| Python runtime patch | Automerge after required checks and 14 days |
| Python runtime minor | Manual review while integration coverage is limited |
| Any dependency currently in `0.x` | Manual review |
| Development tool patch/minor | Automerge after required checks and 14 days |
| Docker digest | Automerge after required checks |
| GitHub Action SHA | Automerge after required checks |
| Lock maintenance | Separate PR, manual review |
| Major or pre-release | Manual review |
| New direct dependency | Human-authored change only |

## Required checks

After the workflows have completed successfully at least once, protect `beta` and `master`
with these exact checks:

- `CI / quality / quality-and-container-gate`
- `CI / quality / python-3.12-compatibility`
- `Dependency Review / dependency-review`

CodeQL is initially advisory until it has a reliable run history. It runs on
relevant pull requests and pushes to `beta` and `master`. Its scheduled run becomes active
after merge into master.

The quality gate validates the lock, formatting, linting, typing, tests,
coverage, Compose, repository misconfiguration/secrets, a production image
build, Alembic migrations against ephemeral PostgreSQL, non-root execution, and
the real readiness HTTP implementation.

## Vulnerability and exception policy

Trivy 0.72.0 is referenced by immutable image digest. The release gate must:

1. retain a report of all High/Critical OS and language findings;
2. fail on fixable High/Critical findings;
3. scan repository secrets and Docker/Compose misconfiguration;
4. generate a CycloneDX SBOM.

Unfixed findings remain visible in the report. They are not silently discarded.
There are currently no accepted exceptions. Any future exception must identify
the CVE, technical reason, owner, tracking issue, and expiry date. Expired
exceptions fail review and must not be renewed without new evidence.
The current unsuppressed scanner backlog is recorded in
[`SECURITY_FINDINGS.md`](SECURITY_FINDINGS.md).

## Container policy

Python, uv, PostgreSQL, and scanner images use readable tags plus immutable
digests. Renovate updates those digests through tested pull requests. The
runtime image is multi-stage, non-root, read-only under Compose, drops all
capabilities, uses `no-new-privileges`, and writes only to the declared `/tmp`
tmpfs. No OS packages are currently installed.

A weekly clean candidate rebuild is intended for Monday at 03:23 UTC. GitHub
only schedules workflows from the default branch, so this schedule becomes
active during the controlled cutover when `beta` merges into `master`. Until then, maintainers run the candidate workflow manually. A rebuild
is not a substitute for Renovate digest updates.

## Registry and tag semantics

The approved registry is
`ghcr.io/hartmannlight/mensa-am-adenauerring`.

- `sha-<40-character-commit>` is published for both branches. Use the digest for immutable deployments.
- `beta` moves only after the quality gate, runtime smoke test, and fixable
  High/Critical vulnerability gate pass;
- `latest`, `stable`, and release compatibility tags are not published by the
  beta workflow.

Operators needing reproducibility must deploy by digest. Publishing an image
does not deploy it.

## SBOM, provenance, and notifications

Every beta build produces a CycloneDX SBOM and full High/Critical report as
30-day workflow artifacts before publishing. Registry-associated provenance
attestation is not implemented yet and must not be claimed in release notes.
It is required before introducing stable or semantic release tags. Failed
quality, smoke, or vulnerability gates never publish or move `beta`.

Failures remain visible through GitHub Actions and normal GitHub notifications.
No webhook secret is required by default. Optional failure webhooks should only
notify failed scheduled rebuilds, failed publication, security-update failures,
or new Critical findings.

## Limits of this policy

This process does not guarantee that an image is secure. It cannot detect
unknown vulnerabilities, create unavailable fixes, patch the host kernel,
secure a misconfigured Discord server, or update running containers. Host OS,
Docker, backups, secrets, deployment, migrations, and rollback remain operator
responsibilities.
