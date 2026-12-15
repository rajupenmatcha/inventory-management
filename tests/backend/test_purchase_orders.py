"""
Tests for purchase order API endpoints (restocking orders).

A purchase order is one record with one or more item lines.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

# conftest.py adds server/ to sys.path; import the shared list to restore it between tests.
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "server"))
from main import purchase_orders  # noqa: E402


@pytest.fixture(autouse=True)
def restore_purchase_orders():
    """POSTs append to the shared in-memory list; restore it so tests stay independent."""
    snapshot = list(purchase_orders)
    yield
    purchase_orders[:] = snapshot


@pytest.fixture
def valid_skus(client):
    """Two SKUs that exist in inventory."""
    skus = [i["sku"] for i in client.get("/api/inventory").json()]
    return skus[:2]


def _line(sku, quantity=10, unit_cost=24.99):
    return {"item_sku": sku, "quantity": quantity, "unit_cost": unit_cost}


def _order_body(lines, **overrides):
    body = {"supplier_name": "Default Supplier", "items": lines}
    body.update(overrides)
    return body


class TestPurchaseOrderEndpoints:
    """Test suite for purchase order endpoints."""

    def test_list_purchase_orders_includes_totals_and_lead_time(self, client, valid_skus):
        """Test that each order carries total_value and an integer lead_time_days."""
        client.post("/api/purchase-orders", json=_order_body([_line(valid_skus[0])]))

        orders = client.get("/api/purchase-orders").json()
        assert isinstance(orders, list)
        for po in orders:
            assert isinstance(po["lead_time_days"], int)
            assert isinstance(po["total_value"], (int, float))

    def test_one_request_creates_one_order_with_all_lines(self, client, valid_skus):
        """Test that a multi-item submission is stored as a single order."""
        before = len(client.get("/api/purchase-orders").json())

        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0], 5, 10.0), _line(valid_skus[1], 3, 2.5)]),
        )
        assert response.status_code == 201

        orders = client.get("/api/purchase-orders").json()
        assert len(orders) == before + 1
        po = response.json()
        assert [line["item_sku"] for line in po["items"]] == valid_skus
        assert po["total_value"] == pytest.approx(5 * 10.0 + 3 * 2.5)

    def test_create_order_defaults_to_14_day_lead_time(self, client, valid_skus):
        """Test that omitting expected_delivery_date sets delivery 14 days after creation."""
        response = client.post("/api/purchase-orders", json=_order_body([_line(valid_skus[0])]))
        assert response.status_code == 201

        po = response.json()
        assert po["status"] == "Submitted"
        assert po["created_date"] == date.today().isoformat()
        assert po["expected_delivery_date"] == (date.today() + timedelta(days=14)).isoformat()
        assert po["lead_time_days"] == 14

    def test_create_order_uses_given_delivery_date(self, client, valid_skus):
        """Test that an explicit expected_delivery_date is kept and lead time follows it."""
        expected = (date.today() + timedelta(days=30)).isoformat()
        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0])], expected_delivery_date=expected),
        )
        assert response.status_code == 201
        assert response.json()["expected_delivery_date"] == expected
        assert response.json()["lead_time_days"] == 30

    def test_created_order_appears_in_list(self, client, valid_skus):
        """Test that a submitted order is returned by the list endpoint."""
        created = client.post("/api/purchase-orders", json=_order_body([_line(valid_skus[0])])).json()

        ids = [po["id"] for po in client.get("/api/purchase-orders").json()]
        assert created["id"] in ids

    def test_create_order_requires_at_least_one_line(self, client):
        """Test that an order with no item lines is rejected."""
        response = client.post("/api/purchase-orders", json=_order_body([]))
        assert response.status_code == 400

    @pytest.mark.parametrize("quantity", [0, -5])
    def test_create_order_rejects_non_positive_quantity(self, client, valid_skus, quantity):
        """Test that a line with zero or negative quantity is rejected."""
        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0], quantity=quantity)]),
        )
        assert response.status_code == 400

    def test_create_order_rejects_negative_unit_cost(self, client, valid_skus):
        """Test that a negative unit cost is rejected."""
        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0], unit_cost=-1.0)]),
        )
        assert response.status_code == 400

    def test_create_order_unknown_sku_returns_404(self, client):
        """Test that a line for a SKU not in inventory returns 404."""
        response = client.post("/api/purchase-orders", json=_order_body([_line("NOPE-999")]))
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_create_order_invalid_date_returns_400(self, client, valid_skus):
        """Test that a malformed expected_delivery_date is rejected."""
        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0])], expected_delivery_date="15/01/2026"),
        )
        assert response.status_code == 400

    def test_order_for_backlog_item_marks_it_ordered(self, client, valid_skus):
        """Test that an order referencing a backlog item sets has_purchase_order on it."""
        backlog = client.get("/api/backlog").json()
        target = next(item for item in backlog if not item["has_purchase_order"])

        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0], quantity=5, unit_cost=10.0)],
                             backlog_item_id=target["id"]),
        )
        assert response.status_code == 201

        updated = next(item for item in client.get("/api/backlog").json() if item["id"] == target["id"])
        assert updated["has_purchase_order"] is True

    def test_unknown_backlog_item_returns_404(self, client, valid_skus):
        """Test that referencing a backlog item that does not exist returns 404."""
        response = client.post(
            "/api/purchase-orders",
            json=_order_body([_line(valid_skus[0])], backlog_item_id="missing-999"),
        )
        assert response.status_code == 404
