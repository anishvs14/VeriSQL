"""Synthetic e-commerce dataset, rebuilt automatically at startup if missing.

Spans 24 months (2023-01 to 2024-12) so month-over-month questions work. Deterministic
(fixed seed) so the eval harness gets the same data every time. Story built in on purpose:
Electronics revenue drops sharply in the last month (2024-12), so
"Which category had the biggest revenue drop last month?" has a clear answer.
"""
import numpy as np
import pandas as pd

from app.config import settings
from app.services.dataset_store import dataset_exists
from app.services.ingestion import ingest_csv

DEMO_DATASET_ID = "demo_sales"
DEMO_TABLE_NAME = "sales"
DEMO_DISPLAY_NAME = "Demo: E-commerce Sales (2023-2024)"

CATALOG: dict[str, list[tuple[str, float]]] = {
    "Electronics": [("Laptop", 899.0), ("Headphones", 129.0), ("Smartwatch", 249.0), ("Tablet", 399.0)],
    "Furniture": [("Office Chair", 189.0), ("Standing Desk", 449.0), ("Bookshelf", 119.0), ("Desk Lamp", 39.0)],
    "Clothing": [("Jacket", 99.0), ("Sneakers", 79.0), ("T-Shirt", 19.0), ("Jeans", 59.0)],
    "Home & Kitchen": [("Blender", 59.0), ("Air Fryer", 109.0), ("Cookware Set", 149.0), ("Coffee Maker", 79.0)],
    "Sports": [("Yoga Mat", 25.0), ("Dumbbell Set", 89.0), ("Tent", 159.0), ("Bicycle Helmet", 49.0)],
}
CATEGORY_WEIGHTS = [0.25, 0.15, 0.25, 0.20, 0.15]  # same order as CATALOG keys
REGIONS = ["North", "South", "East", "West"]
SEGMENTS = ["Consumer", "Corporate", "Small Business"]

# Two date columns on purpose: "date" is ambiguous, which Part 4 uses to test clarifying questions.
COLUMNS = [
    "order_id", "order_date", "ship_date", "category", "product", "region",
    "customer_segment", "quantity", "unit_price", "discount_pct", "total_revenue", "profit",
]


def generate_demo_dataframe(n_rows: int = 6000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    # Nov/Dec get 1.5x the orders (seasonality).
    all_days = pd.date_range("2023-01-01", "2024-12-31", freq="D")
    weights = np.where(all_days.month.isin([11, 12]), 1.5, 1.0)
    day_idx = rng.choice(len(all_days), size=n_rows, p=weights / weights.sum())
    order_dates = all_days[day_idx]

    category_names = list(CATALOG.keys())
    categories = rng.choice(category_names, size=n_rows, p=CATEGORY_WEIGHTS)
    products: list[str] = []
    base_prices: list[float] = []
    for category in categories:
        options = CATALOG[str(category)]
        product, price = options[int(rng.integers(0, len(options)))]
        products.append(product)
        base_prices.append(price)

    df = pd.DataFrame(
        {
            "order_date": order_dates,
            "category": categories,
            "product": products,
            "region": rng.choice(REGIONS, size=n_rows),
            "customer_segment": rng.choice(SEGMENTS, size=n_rows, p=[0.6, 0.25, 0.15]),
            "quantity": rng.choice([1, 2, 3, 4, 5], size=n_rows, p=[0.5, 0.25, 0.12, 0.08, 0.05]),
            "unit_price": (np.array(base_prices) * rng.uniform(0.95, 1.05, size=n_rows)).round(2),
            "discount_pct": rng.choice([0, 5, 10, 15, 20], size=n_rows, p=[0.5, 0.2, 0.15, 0.1, 0.05]),
        }
    )
    df["total_revenue"] = (
        df["quantity"] * df["unit_price"] * (1 - df["discount_pct"] / 100)
    ).round(2)
    df["profit"] = (df["total_revenue"] * rng.uniform(0.10, 0.35, size=n_rows)).round(2)

    # The built-in story: ~55% of Electronics orders vanish in December 2024.
    is_target = (df["category"] == "Electronics") & (df["order_date"] >= "2024-12-01")
    drop_mask = is_target & (rng.random(n_rows) < 0.55)
    df = df.loc[~drop_mask].sort_values("order_date", kind="stable").reset_index(drop=True)

    ship_delay = pd.to_timedelta(rng.integers(1, 8, size=len(df)), unit="D").to_numpy()
    df["ship_date"] = df["order_date"] + ship_delay
    df.insert(0, "order_id", np.arange(1001, 1001 + len(df)))
    return df[COLUMNS]


def ensure_demo_dataset() -> None:
    """Build the demo .duckdb if it doesn't exist (fresh Render restart => works again)."""
    if dataset_exists(DEMO_DATASET_ID):
        return
    settings.ensure_dirs()
    tmp_csv = settings.tmp_dir / "demo_sales.csv"
    try:
        # Same code path as user uploads: DataFrame -> UTF-8 CSV -> ingest_csv.
        generate_demo_dataframe().to_csv(
            tmp_csv, index=False, encoding="utf-8", date_format="%Y-%m-%d", lineterminator="\n"
        )
        ingest_csv(
            tmp_csv,
            dataset_id=DEMO_DATASET_ID,
            display_name=DEMO_DISPLAY_NAME,
            table_name=DEMO_TABLE_NAME,
            is_demo=True,
        )
    finally:
        tmp_csv.unlink(missing_ok=True)