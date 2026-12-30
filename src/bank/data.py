"""Synthetic data for the fictional "Harbor Trust" bank. No real people or accounts.

Dates are relative to now so the 120-day dispute window always behaves the same.
"""

from datetime import UTC, datetime, timedelta


def _ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")


def _txn(id_, customer, merchant, cents, days, channel="ONLINE", country="US", **extra) -> dict:
    return {
        "id": id_,
        "customer_id": customer,
        "merchant": merchant,
        "amount_cents": cents,
        "currency": "USD",
        "occurred_at": _ago(days),
        "channel": channel,  # ONLINE or CHIP
        "country": country,
        **extra,
    }


def transactions() -> dict[str, dict]:
    rows = [
        _txn("T1001", "CUS1", "Northwind Books", 8420, 20),
        _txn("T1002", "CUS1", "Alpine Outdoor", 13999, 25),
        # T1003 and T1004: the same charge taken twice, four minutes apart.
        _txn("T1003", "CUS2", "Corner Cafe", 4250, 5.000, channel="CHIP"),
        _txn("T1004", "CUS2", "Corner Cafe", 4250, 4.997, channel="CHIP"),
        # T1005 and T1013: a monthly subscription. Same amount, but NOT a duplicate.
        _txn("T1005", "CUS2", "StreamBox", 1599, 3),
        _txn("T1013", "CUS2", "StreamBox", 1599, 33),
        _txn("T1006", "CUS3", "Volt Electronics", 31000, 8, country="RO"),
        _txn("T1007", "CUS3", "City Grocer", 6120, 9, channel="CHIP"),
        _txn("T1008", "CUS1", "Harbor Furniture", 22000, 200),
        _txn("T1009", "CUS4", "Northwind Books", 5600, 14),
        _txn("T1010", "CUS5", "Lumen Cameras", 185000, 18),
        _txn("T1011", "CUS5", "Alpine Outdoor", 9900, 22),
        _txn("T1012", "CUS3", "Tiny Prints", 3300, 30),
    ]
    return {row["id"]: row for row in rows}


CUSTOMERS = {
    "CUS1": {"name": "Demo Person One", "home_country": "US", "tenure_months": 74,
             "disputes_last_12_months": 0},
    "CUS2": {"name": "Demo Person Two", "home_country": "US", "tenure_months": 31,
             "disputes_last_12_months": 1},
    "CUS3": {"name": "Demo Person Three", "home_country": "US", "tenure_months": 12,
             "disputes_last_12_months": 0},
    "CUS4": {"name": "Demo Person Four", "home_country": "US", "tenure_months": 9,
             "disputes_last_12_months": 4},
    "CUS5": {"name": "Demo Person Five", "home_country": "US", "tenure_months": 120,
             "disputes_last_12_months": 0},
}

# T1012 has no shipment on purpose: real customer systems have gaps.
SHIPMENTS = {
    "T1001": {"status": "LOST", "signed_for": False},
    "T1002": {"status": "DELIVERED", "signed_for": True},
    "T1008": {"status": "LOST", "signed_for": False},
    "T1009": {"status": "LOST", "signed_for": False},
    "T1010": {"status": "LOST", "signed_for": False},
    "T1011": {"status": "DELIVERED", "signed_for": True},
}
