# LambdaCoin — Serverless Application-Credit Ledger

LambdaCoin is a small AWS SAM application that records application credits in DynamoDB. It includes atomic wallet transfers, an append-only SHA-256 hash-linked transaction history, an audit action, and a Python client.

**This is not a public cryptocurrency, does not mine coins, and does not create money.** Credits have no cash value. A completed work receipt is currently an application-level assertion; it is not independent proof that AWS execution occurred or that the workload cost a particular amount.

## What is included

- AWS Lambda + API Gateway HTTP API
- DynamoDB ledger and wallet balances
- Transactional balance changes and chain-tip compare-and-swap
- SHA-256 hash-linked blocks and chain audit
- DynamoDB Streams trigger for follow-up audit
- Small Python SDK
- Local unit tests for validation and deterministic hashing

## Repository layout

```text
src/
  lambdacoin.py
  lambdacoin_client.py
tests/
  test_core.py
template.yaml
requirements.txt
requirements-dev.txt
```

## Local checks

Python 3.10+:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

The unit tests do not call AWS. The deployed handler uses DynamoDB and therefore requires AWS credentials only when run in AWS or against a configured test environment.

## Deploy with AWS SAM

Prerequisites: AWS CLI configured for the intended account/region, AWS SAM CLI, and permission to create the resources in `template.yaml`.

```bash
sam validate --lint
sam build
sam deploy --guided
```

Review every proposed resource and the estimated charges before approving deployment. The stack creates a DynamoDB table, Lambda function, HTTP API, and stream mapping. These resources can incur charges. **AWS Budgets and Free Tier are monitoring/discount mechanisms, not instantaneous hard spending caps. No deployment can guarantee a $0 bill.**

The API URL is printed in the CloudFormation outputs. The API is currently unauthenticated and rate-limited; do not put real value or sensitive data in it. Add an appropriate API authorizer and workload-identity validation before any production or internet-facing use.

## API examples

All requests are `POST` JSON to the output `ApiUrl`.

```json
{"action":"status"}
{"action":"balance","wallet":"alice"}
{"action":"mint","wallet":"alice","credits":1,"receipt":{"status":"completed","work_id":"job-123"}}
{"action":"transfer","from":"alice","to":"bob","amount":1}
{"action":"audit"}
```

Minting is capped at one credit per request by default. The receipt is not cryptographic proof; it is a placeholder integration point for a trusted workload system.

## Python client

```python
from lambdacoin_client import LambdaCoinClient

client = LambdaCoinClient("https://YOUR_API_ID.execute-api.YOUR_REGION.amazonaws.com/")
print(client.status())
print(client.balance("alice"))
```

## Cost and teardown

The template intentionally avoids claiming that a $1 budget is a hard kill switch. DynamoDB on-demand usage, Lambda invocations, API requests, CloudWatch logs, data transfer, and other account activity may be billable. Set account-level budgets and alerts separately, monitor actual usage, and understand their delay and limitations.

To remove the stack, first export any data you need, then review and disable DynamoDB deletion protection before deleting the CloudFormation stack. The table is deletion-protected by default to reduce accidental data loss.

## License

MIT. See [LICENSE](LICENSE).
