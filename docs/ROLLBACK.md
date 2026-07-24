# Container rollback

## Select the previous known-good image

1. Open the last successful `Container Beta` workflow summary.
2. Select its immutable `sha-<commit>` image and resolve the registry digest.
3. Download the matching CycloneDX SBOM and Trivy report artifacts.
4. Confirm that the workflow's quality gate, exact-image smoke test, and
   vulnerability gate passed.

Registry-associated provenance attestation is not implemented for beta images
yet. Do not claim or infer provenance beyond the source commit label and
workflow evidence. Do not infer a rollback target from the moving `beta` tag;
inspect the deployment history and previous successful workflow.

## Roll back Compose without deleting tags

Set an immutable reference in the deployment override:

```yaml
services:
  bot:
    image: ghcr.io/hartmannlight/mensa-am-adenauerring@sha256:DIGEST
```

Then let an operator perform the environment-specific pull and recreation:

```bash
docker compose pull bot
docker compose up -d --no-deps bot
docker compose ps
docker compose logs --since 10m bot
```

Verify `/health/ready`, Discord connectivity, scheduler freshness, and the
public-post metrics. Rolling the image back does not automatically roll the
database back. Alembic downgrade requires a separate reviewed migration plan
and backup.

Never delete or rewrite immutable registry tags during rollback. Preserve the
failed digest for incident analysis.

## Stop a bad floating-tag rollout

1. Stop any host automation that automatically pulls `beta`.
2. Pin affected deployments to the last known-good digest.
3. Disable the `Container Beta` workflow if it might move tags again.
4. Open an incident issue with the bad digest and source commit.
5. Publish a corrected immutable image; do not overwrite the bad full release
   tag.

## Pause Renovate safely

Disable automerge in `renovate.json` or pause the Renovate GitHub App for this
repository. Do not weaken required checks or set `ignoreTests`. Existing update
PRs can remain open while the failure is investigated.

After correction, rerun CI on the repaired commit. A failed immutable semantic
release tag is not reused; create a corrected version or explicit rebuild tag.

## Record a temporary security exception

An exception must be narrow and contain:

- exact CVE;
- affected package/image;
- reason and compensating control;
- accountable GitHub owner;
- tracking issue;
- expiry date.

Add it only in the scanner-supported exception format and confirm locally that
the scanner accepts the file. Broad ignores and indefinite exceptions are
prohibited.
