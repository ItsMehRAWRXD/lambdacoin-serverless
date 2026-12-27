"""LambdaCoin serverless ledger.

This is an auditable application-credit ledger, not a cryptocurrency or proof-of-work miner.
Credits have no cash value and are only meaningful inside an application that trusts this ledger.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from decimal import InvalidOperation
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

ZERO_HASH = "0" * 64
TABLE_NAME = os.environ.get("LEDGER_TABLE", "LambdaCoinLedger")
MAX_MINT_CREDITS = int(os.environ.get("MAX_MINT_CREDITS", "1"))


def canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def block_hash(index: int, previous_hash: str, payload: dict[str, Any]) -> str:
    envelope = {"index": index, "previous_hash": previous_hash, "payload": payload}
    return hashlib.sha256(canonical_json(envelope).encode("utf-8")).hexdigest()


def validate_wallet(wallet: str) -> str:
    if not isinstance(wallet, str):
        raise ValueError("wallet must be a string")
    wallet = wallet.strip()
    if not wallet or len(wallet) > 64 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for c in wallet):
        raise ValueError("wallet must be 1-64 characters: letters, digits, dot, underscore, hyphen")
    return wallet


def validate_amount(amount: Any) -> int:
    if isinstance(amount, bool):
        raise ValueError("amount must be a positive integer")
    try:
        parsed = int(amount)
    except (TypeError, ValueError, InvalidOperation):
        raise ValueError("amount must be a positive integer") from None
    if parsed <= 0 or str(parsed) != str(amount).strip():
        raise ValueError("amount must be a positive integer")
    return parsed


class Ledger:
    def __init__(self, table=None, client=None, table_name: str = TABLE_NAME):
        self.table_name = table_name
        self.resource = boto3.resource("dynamodb") if table is None else None
        self.table = table or self.resource.Table(table_name)
        self.client = client or boto3.client("dynamodb")

    def _tip(self) -> tuple[int, str, int]:
        item = self.table.get_item(Key={"pk": "CHAIN", "sk": "TIP"}, ConsistentRead=True).get("Item")
        if not item:
            return 0, ZERO_HASH, 0
        return int(item["index"]), str(item["hash"]), int(item["version"])

    def balance(self, wallet: str) -> dict:
        wallet = validate_wallet(wallet)
        item = self.table.get_item(
            Key={"pk": f"WALLET#{wallet}", "sk": "BALANCE"}, ConsistentRead=True,
        ).get("Item")
        return {"wallet": wallet, "balance": int(item["credits"]) if item else 0}

    def _append_transaction(self, payload: dict, wallet_updates: list[dict]) -> dict:
        index, previous_hash, version = self._tip()
        next_index = index + 1
        digest = block_hash(next_index, previous_hash, payload)
        tx_id = payload["tx_id"]
        timestamp = int(time.time() * 1000)
        block_item = {
            "pk": "CHAIN", "sk": f"BLK#{next_index:012d}", "index": next_index,
            "tx_id": tx_id, "type": payload["type"], "payload": canonical_json(payload),
            "previous_hash": previous_hash, "hash": digest, "timestamp_ms": timestamp,
        }
        tip_update = {"Update": {
            "TableName": self.table_name,
            "Key": {"pk": {"S": "CHAIN"}, "sk": {"S": "TIP"}},
            "UpdateExpression": "SET #idx = :idx, #hash = :hash, #ver = :newver",
            "ConditionExpression": "#ver = :oldver" if version else "attribute_not_exists(#ver)",
            "ExpressionAttributeNames": {"#idx": "index", "#hash": "hash", "#ver": "version"},
            "ExpressionAttributeValues": {
                ":idx": {"N": str(next_index)}, ":hash": {"S": digest},
                ":newver": {"N": str(version + 1)},
                **({":oldver": {"N": str(version)}} if version else {}),
            },
        }}
        block_put = {"Put": {
            "TableName": self.table_name,
            "Item": {k: self._av(v) for k, v in block_item.items()},
            "ConditionExpression": "attribute_not_exists(sk)",
        }}
        try:
            self.client.transact_write_items(
                TransactItems=[*wallet_updates, block_put, tip_update],
                ClientRequestToken=tx_id[:36],
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"TransactionCanceledException", "ConditionalCheckFailedException"}:
                raise ValueError("transaction conflict or insufficient balance; retry request") from exc
            raise
        return {"status": payload["type"].lower(), "tx_id": tx_id, "block": next_index, "hash": digest}

    @staticmethod
    def _av(value):
        if isinstance(value, bool):
            return {"BOOL": value}
        if isinstance(value, int):
            return {"N": str(value)}
        return {"S": str(value)}

    def mint(self, wallet: str, credits: int = 1, receipt: dict | None = None) -> dict:
        wallet = validate_wallet(wallet)
        credits = validate_amount(credits)
        if credits > MAX_MINT_CREDITS:
            raise ValueError(f"mint limit is {MAX_MINT_CREDITS} credit(s) per request")
        receipt = receipt or {}
        if receipt.get("status") != "completed":
            raise ValueError("mint requires a completed execution receipt")
        if not isinstance(receipt.get("work_id"), str) or not receipt["work_id"]:
            raise ValueError("receipt.work_id is required")
        tx_id = "MINT-" + uuid.uuid4().hex
        payload = {
            "tx_id": tx_id, "type": "MINT", "to": wallet, "amount": credits,
            "work_id": receipt["work_id"], "completed_at_ms": int(time.time() * 1000),
        }
        update = {"Update": {
            "TableName": self.table_name,
            "Key": {"pk": {"S": f"WALLET#{wallet}"}, "sk": {"S": "BALANCE"}},
            "UpdateExpression": "ADD credits :amount",
            "ExpressionAttributeValues": {":amount": {"N": str(credits)}},
        }}
        return self._append_transaction(payload, [update])

    def transfer(self, sender: str, recipient: str, amount: int) -> dict:
        sender, recipient = validate_wallet(sender), validate_wallet(recipient)
        amount = validate_amount(amount)
        if sender == recipient:
            raise ValueError("sender and recipient must differ")
        tx_id = "TX-" + uuid.uuid4().hex
        payload = {"tx_id": tx_id, "type": "TRANSFER", "from": sender, "to": recipient, "amount": amount}
        debit = {"Update": {
            "TableName": self.table_name,
            "Key": {"pk": {"S": f"WALLET#{sender}"}, "sk": {"S": "BALANCE"}},
            "UpdateExpression": "SET credits = credits - :amount",
            "ConditionExpression": "credits >= :amount",
            "ExpressionAttributeValues": {":amount": {"N": str(amount)}},
        }}
        credit = {"Update": {
            "TableName": self.table_name,
            "Key": {"pk": {"S": f"WALLET#{recipient}"}, "sk": {"S": "BALANCE"}},
            "UpdateExpression": "ADD credits :amount",
            "ExpressionAttributeValues": {":amount": {"N": str(amount)}},
        }}
        return self._append_transaction(payload, [debit, credit])

    def audit(self) -> dict:
        items = []
        kwargs = {
            "KeyConditionExpression": Key("pk").eq("CHAIN") & Key("sk").begins_with("BLK#"),
            "ScanIndexForward": True, "ConsistentRead": True,
        }
        while True:
            page = self.table.query(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        previous_hash = ZERO_HASH
        expected_index = 1
        for item in items:
            try:
                payload = json.loads(item["payload"])
                if int(item["index"]) != expected_index:
                    return {"valid": False, "reason": "block index gap", "block": expected_index}
                if item["previous_hash"] != previous_hash:
                    return {"valid": False, "reason": "previous hash mismatch", "block": expected_index}
                calculated = block_hash(expected_index, previous_hash, payload)
                if calculated != item["hash"]:
                    return {"valid": False, "reason": "block hash mismatch", "block": expected_index}
                previous_hash = item["hash"]
                expected_index += 1
            except (KeyError, ValueError, TypeError, json.JSONDecodeError):
                return {"valid": False, "reason": "malformed block", "block": expected_index}
        tip_index, tip_hash, _ = self._tip()
        valid = tip_index == len(items) and tip_hash == previous_hash
        return {
            "valid": valid, "blocks_verified": len(items), "tip_index": tip_index,
            "tip_hash": tip_hash,
            "reason": None if valid else "chain tip does not match block sequence",
        }


def _response(status: int, data: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(data, separators=(",", ":")),
    }


def lambda_handler(event, context):
    """API Gateway HTTP API handler. Configure the table through LEDGER_TABLE."""
    try:
        if "Records" in event:
            result = Ledger().audit()
            return _response(200 if result["valid"] else 409, {"audit": result})
        raw = event.get("body") or "{}"
        body = json.loads(raw) if isinstance(raw, str) else raw
        action = body.get("action", "status")
        ledger = Ledger()
        if action == "status":
            return _response(200, {"service": "LambdaCoin", "status": "ready", "ledger": "DynamoDB"})
        if action == "balance":
            return _response(200, ledger.balance(body["wallet"]))
        if action == "mint":
            receipt = body.get("receipt") or {}
            result = ledger.mint(body["wallet"], body.get("credits", 1), receipt)
            return _response(201, result)
        if action == "transfer":
            result = ledger.transfer(body["from"], body["to"], body["amount"])
            return _response(200, result)
        if action == "audit":
            result = ledger.audit()
            return _response(200 if result["valid"] else 409, result)
        return _response(400, {"error": "unknown action"})
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return _response(400, {"error": str(exc)})
