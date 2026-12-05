from app.config import settings

SAMPLE_CSV = (
    "Order ID,Order Date,Product Category,Total Revenue ($)\n"
    "1,2024-01-05,Books,12.50\n"
    "2,2024-01-09,Games,40.00\n"
    "3,2024-02-14,Books,8.25\n"
    "4,2024-02-20,Toys,15.75\n"
)


def _upload(client, name: str, content: bytes):
    return client.post("/datasets/upload", files={"file": (name, content, "text/csv")})


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "demo_dataset_ready": True}


def test_demo_dataset_profile(client):
    body = client.get("/datasets/demo_sales").json()
    assert body["table_name"] == "sales"
    assert body["is_demo"] is True
    assert body["row_count"] > 5000
    assert body["primary_date_column"] == "order_date"
    cols = {c["name"]: c for c in body["columns"]}
    assert "total_revenue" in cols
    assert cols["order_date"]["kind"] == "date"
    assert cols["order_date"]["min_value"].startswith("2023-01")
    assert cols["order_date"]["max_value"].startswith("2024-12")
    assert "Electronics" in cols["category"]["distinct_values"]
    assert len(body["sample_rows"]) == 3


def test_upload_normalizes_columns(client):
    resp = _upload(client, "my_orders.csv", SAMPLE_CSV.encode("utf-8"))
    assert resp.status_code == 201
    profile = resp.json()["profile"]
    assert profile["table_name"] == "my_orders"
    assert profile["is_demo"] is False
    assert profile["row_count"] == 4
    assert [c["name"] for c in profile["columns"]] == [
        "order_id", "order_date", "product_category", "total_revenue",
    ]
    assert profile["primary_date_column"] == "order_date"

    listed = [d["dataset_id"] for d in client.get("/datasets").json()]
    assert profile["dataset_id"] in listed
    assert listed[0] == "demo_sales"  # demo is always listed first


def test_upload_rejects_non_csv(client):
    resp = _upload(client, "notes.txt", b"hello")
    assert resp.status_code == 400


def test_upload_row_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_rows", 3)
    resp = _upload(client, "my_orders.csv", SAMPLE_CSV.encode("utf-8"))
    assert resp.status_code == 400
    assert "limit" in resp.json()["detail"].lower()


def test_upload_size_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)  # any non-empty file is too big
    resp = _upload(client, "my_orders.csv", SAMPLE_CSV.encode("utf-8"))
    assert resp.status_code == 413


def test_unknown_dataset_is_404(client):
    assert client.get("/datasets/does_not_exist").status_code == 404


def test_invalid_dataset_id_is_404(client):
    assert client.get("/datasets/Bad-ID").status_code == 404