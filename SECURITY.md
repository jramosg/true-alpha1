# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Report it privately through GitHub:
[Security → Report a vulnerability](../../security/advisories/new).

Include what you found, how to reproduce it and what you think the impact is.
You will get an answer within 7 days. Fixes for confirmed issues are released
as soon as they are ready, and you will be credited unless you prefer not to be.

## Supported versions

Only the latest release and the `main` branch receive security fixes.

## Scope

This project handles heart-rate and training data, which is health data.
Anything that exposes, corrupts or lets a third party read another person's
data is in scope and treated as high severity.

## Repository safeguards

- Dependabot alerts and security updates, with a cooldown before new releases are adopted.
- Secret scanning with push protection, plus a gitleaks scan of the full history on every push.
- Workflows pin every action to a commit SHA and run with read-only tokens.
