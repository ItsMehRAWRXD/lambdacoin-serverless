import pytest
from lambdacoin import ZERO_HASH, block_hash, canonical_json, validate_amount, validate_wallet


def test_canonical_json_is_stable():
    assert canonical_json({"b": 2, "a": 1}) == '{"a":1,"b":2}'


def test_hash_is_deterministic_and_sensitive():
    first = block_hash(1, ZERO_HASH, {"tx_id": "x", "amount": 1})
    assert first == block_hash(1, ZERO_HASH, {"amount": 1, "tx_id": "x"})
    assert first != block_hash(1, ZERO_HASH, {"tx_id": "x", "amount": 2})


@pytest.mark.parametrize("wallet", ["", "has space", "x" * 65, "bad/name"])
def test_rejects_invalid_wallet(wallet):
    with pytest.raises(ValueError):
        validate_wallet(wallet)


def test_accepts_wallet():
    assert validate_wallet("alice_01") == "alice_01"


@pytest.mark.parametrize("amount", [0, -1, "1.5", True, None, "abc"])
def test_rejects_invalid_amount(amount):
    with pytest.raises(ValueError):
        validate_amount(amount)


def test_accepts_positive_integer_amount():
    assert validate_amount("12") == 12
