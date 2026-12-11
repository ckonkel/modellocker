# Security policy

## Reporting a vulnerability

Please report security problems privately through
[GitHub's private vulnerability reporting](https://github.com/spoisseroux/modellocker/security/advisories/new),
not in a public issue. Include the version (shown at `/healthz`), how you run it, and the steps to reproduce.

You should get a reply within a week. Fixes are released as a new version and noted in the
[changelog](CHANGELOG.md).

## Supported versions

Only the latest release gets security fixes. Upgrading is `docker compose pull && docker compose up -d`.

## Scope

Modellocker is built to run on a private network. Exposing it to the internet without a password and a reverse
proxy with TLS is not a supported setup. How it is hardened, and what it trusts, is described in
[docs/security.md](docs/security.md).
