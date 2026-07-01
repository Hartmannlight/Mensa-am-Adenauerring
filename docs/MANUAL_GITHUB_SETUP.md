# Manual GitHub and registry setup

The repository currently has no Git remote or initial commit. Complete these
steps after creating the GitHub repository.

## 1. Connect and initialize the repository

1. Create the intended GitHub repository.
2. Add it as `origin` and push `main`.
3. Confirm the repository URL is the intended GHCR namespace.
4. Review package visibility before enabling container publication.

## 2. Install Renovate

1. Open the Renovate GitHub App installation page.
2. Grant access only to the intended repository.
3. Keep Dependency Graph and Dependabot Alerts enabled.
4. Disable Dependabot version-update and security-update PRs for Python and
   Docker; Renovate owns those PRs.
5. Confirm Renovate can access GitHub vulnerability alerts.
6. Merge the onboarding PR only after validating `renovate.json`.

No Renovate token or repository secret is required when using the GitHub App.

## 3. Protect `main`

In **Settings → Rules → Rulesets**, create an active branch ruleset targeting
`main`:

- require a pull request;
- require status checks;
- require branches to be up to date;
- block force pushes;
- block deletion;
- avoid casual administrator bypass.

After each workflow has run successfully once, require:

- `CI / quality-and-container-gate`
- `CI / python-3.12-compatibility`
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

## 6. Confirm GHCR before publication

Container publication remains disabled until the owner explicitly confirms
`ghcr.io/OWNER/REPOSITORY` as the destination.

After enabling it:

1. use `GITHUB_TOKEN`, not a PAT;
2. choose public/private package visibility intentionally;
3. retain all semantic release tags and enough immutable rebuild tags for
   rollback;
4. test pulling an immutable digest as the intended consumer;
5. verify SBOM and provenance with `gh attestation verify`;
6. confirm a failing candidate never creates/moves `latest`.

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
