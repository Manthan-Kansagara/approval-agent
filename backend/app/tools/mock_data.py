"""Fake seeded records for mock read-only tools.

No real customer, order, or personal data is stored here.
"""

from typing import TypedDict


class MockCustomer(TypedDict):
    customer_id: str
    name: str
    tier: str
    account_status: str
    lifetime_orders: int
    mock: bool


class MockOrder(TypedDict):
    order_id: str
    customer_id: str
    status: str
    total_usd: float
    order_date: str
    carrier_note: str
    mock: bool


class MockKBArticle(TypedDict):
    article_id: str
    title: str
    summary: str
    tags: tuple[str, ...]
    mock: bool


MOCK_CUSTOMERS: dict[str, MockCustomer] = {
    "CUST-101": {
        "customer_id": "CUST-101",
        "name": "Maya Lin",
        "tier": "pro",
        "account_status": "active",
        "lifetime_orders": 14,
        "mock": True,
    },
    "CUST-102": {
        "customer_id": "CUST-102",
        "name": "Devon Brooks",
        "tier": "standard",
        "account_status": "active",
        "lifetime_orders": 4,
        "mock": True,
    },
    "CUST-103": {
        "customer_id": "CUST-103",
        "name": "Aria Patel",
        "tier": "enterprise",
        "account_status": "suspended",
        "lifetime_orders": 29,
        "mock": True,
    },
}

MOCK_ORDERS: dict[str, MockOrder] = {
    "ORD-5001": {
        "order_id": "ORD-5001",
        "customer_id": "CUST-101",
        "status": "delivered",
        "total_usd": 89.50,
        "order_date": "2026-12-01",
        "carrier_note": "Delivered to front desk.",
        "mock": True,
    },
    "ORD-5002": {
        "order_id": "ORD-5002",
        "customer_id": "CUST-102",
        "status": "delayed",
        "total_usd": 145.00,
        "order_date": "2026-12-09",
        "carrier_note": "Weather delay at regional hub (+48h).",
        "mock": True,
    },
    "ORD-5003": {
        "order_id": "ORD-5003",
        "customer_id": "CUST-103",
        "status": "cancelled",
        "total_usd": 49.99,
        "order_date": "2026-12-05",
        "carrier_note": "Cancelled before dispatch; refund pending verification.",
        "mock": True,
    },
}

MOCK_KB_ARTICLES: tuple[MockKBArticle, ...] = (
    {
        "article_id": "KB-01",
        "title": "Shipping Delay Credit Policy",
        "summary": (
            "Delayed orders past 48 hours qualify for a courtesy credit up to $25 for standard "
            "or $50 for pro accounts. Credits above $100 require admin approval."
        ),
        "tags": ("shipping", "delay", "credit", "sla"),
        "mock": True,
    },
    {
        "article_id": "KB-02",
        "title": "Duplicate Charge Refund Procedure",
        "summary": (
            "Verify order status first. Issue credit for the duplicate charge amount and attach "
            "a reply draft confirming the refund timeline (3-5 business days)."
        ),
        "tags": ("billing", "duplicate", "charge", "refund", "credit"),
        "mock": True,
    },
    {
        "article_id": "KB-03",
        "title": "Suspended Account Access Triage",
        "summary": (
            "Accounts marked suspended cannot receive automated access resets; create a high-"
            "priority support ticket for compliance review."
        ),
        "tags": ("account", "suspended", "access", "ticket"),
        "mock": True,
    },
    {
        "article_id": "KB-04",
        "title": "Damaged Item Replacement & Ticket Escalation",
        "summary": (
            "Create an urgent or high-priority ticket with order ID and customer tier so the "
            "fulfillment team can arrange replacement."
        ),
        "tags": ("damaged", "order", "ticket", "replacement"),
        "mock": True,
    },
)
