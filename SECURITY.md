# Security notes

This repository is an early-stage demonstration. The HTTP API in the sample SAM template is unauthenticated. Do not use it for real balances, secrets, personal data, or production workloads.

Before production:
- Add a supported API authorizer and bind minting to trusted workload identity.
- Restrict who can mint and transfer; enforce per-wallet authorization.
- Add idempotency keys for client retries and stronger transaction conflict retry handling.
- Review IAM permissions, logging, retention, encryption, backups, and recovery procedures.
- Independently verify receipts; caller-supplied JSON is not proof of execution or AWS cost.
- Threat-model proxying before adding any downstream request-forwarding capability.

Report vulnerabilities privately to the repository maintainer. Do not include credentials, tokens, or account identifiers in issues.
