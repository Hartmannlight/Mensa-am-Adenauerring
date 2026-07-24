# Manual GitHub and registry setup

The repository is connected to
`https://github.com/Hartmannlight/Mensa-am-Adenauerring`. The legacy
application remains on `master`; the replacement is developed on `beta`.

## 1. Connect and initialize the repository

1. Keep `master` unchanged until the replacement passes its test-guild
   acceptance run.
2. Use pull requests targeting `beta` for replacement-bot changes.
3. Confirm package visibility for
   `ghcr.io/hartmannlight/mensa-am-adenauerring`.
4. During the final cutover, make the replacement branch the default before
   enabling scheduled workflows and archiving the legacy branch.

## 2. Install Renovate

1. Open the Renovate GitHub App installation page.
2. Grant access only to the intended repository.
3. Keep Dependency Graph and Dependabot Alerts enabled.
4. Disable Dependabot version-update and security-update PRs for Python and
   Docker; Renovate owns those PRs.
5. Confirm Renovate can access GitHub vulnerability alerts.
6. Merge the onboarding PR only after validating `renovate.json`.

No Renovate token or repository secret is required when using the GitHub App.

## 3. Protect `beta`

In **Settings → Rules → Rulesets**, create an active branch ruleset targeting
`beta`:

- require a pull request;
- require status checks;
- require branches to be up to date;
- block force pushes;
- block deletion;
- avoid casual administrator bypass.

After each workflow has run successfully once, require:

- `CI / quality / quality-and-container-gate`
- `CI / quality / python-3.12-compatibility`
- `Dependency Review / dependency-review`

Do not require CodeQL until it has a stable run history. Enable repository
auto-merge. Human approval need not be mandatory for Renovate PRs if the listed
checks are enforced.

Create a temporary PR containing a deliberately failing test and verify GitHub
refuses to merge it. Remove that branch afterward.

## 4. Configure Actions security

In **Settings → Actions → General**:

- set default `GITHUB_TOKEN` permissions to read-only;
- do not allow workflows to create/approve PRs unless later required;
- allow only GitHub-owned, Docker-owned, Astral-owned, and explicitly reviewed
  actions used by this repository;
- keep fork PRs read-only and without secrets;
- do not expose a privileged self-hosted runner to pull requests.

No production Discord token, database password, or deployment credential is
needed by CI or the intended release workflow.

## 5. Enable code security

In **Settings → Code security** enable, where the repository plan supports it:

- Dependency Graph;
- Dependabot Alerts;
- Secret scanning;
- Push protection;
- CodeQL/code scanning;
- Dependency Review.

Dependency Review is available to public repositories and organization-owned
private repositories with the applicable GitHub security feature. If it is not
available, leave its check non-required and document the repository-plan
limitation before enabling any automerge.

Enable GitHub private vulnerability reporting. The disclosure link should be:
`https://github.com/OWNER/REPOSITORY/security/advisories/new`.

## 6. Verify GHCR publication

The beta workflow publishes to
`ghcr.io/hartmannlight/mensa-am-adenauerring` after all gates pass:

1. use `GITHUB_TOKEN`, not a PAT;
2. choose public/private package visibility intentionally;
3. retain the immutable `sha-<commit>` tags needed for rollback;
4. test pulling an immutable digest as the intended consumer;
5. download and inspect the CycloneDX SBOM artifact;
6. confirm a failing candidate never creates or moves `beta`.

Provenance attestation is still pending and is required before stable or
semantic release tags are introduced.

## 7. Host maintenance

On every deployment host:

- enable monitored unattended security updates;
- monitor required reboots and failed upgrades;
- patch Docker/containerd;
- back up PostgreSQL and test restores;
- document pull/recreate and rollback commands;
- deploy by digest when reproducibility matters;
- monitor the Prometheus alerts supplied by this project.

Image publication does not patch the host or restart the running bot.
