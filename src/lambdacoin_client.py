"""Small standard-library client for the LambdaCoin HTTP API."""
from __future__ import annotations
import json
import urllib.error
import urllib.request


class LambdaCoinClient:
    def __init__(self, api_url: str, timeout: int = 10):
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout

    def request(self, action: str, **payload):
        body = json.dumps({"action": action, **payload}, separators=(",", ":")).encode()
        req = urllib.request.Request(
            self.api_url,
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        try:
            response = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {"raw": raw}
            return {"status": response.status, "data": data}

    def status(self):
        return self.request("status")

    def balance(self, wallet: str):
        return self.request("balance", wallet=wallet)

    def mint(self, wallet: str, work_id: str, credits: int = 1):
        return self.request("mint", wallet=wallet, credits=credits,
                            receipt={"status": "completed", "work_id": work_id})

    def transfer(self, sender: str, recipient: str, amount: int):
        return self.request("transfer", **{"from": sender, "to": recipient, "amount": amount})

    def audit(self):
        return self.request("audit")
