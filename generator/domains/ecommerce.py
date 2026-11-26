"""
E-Commerce & Retail domain knowledge:
- Customer purchasing profiles (Occasional, Frequent, High-Value, Budget-Conscious, etc.)
- Scenario-specific catalogs, price distributions, and category weights
- Entity-consistent relational e-commerce schema with temporal & basket rules
"""

from typing import Any


def _col(name: str, col_type: str, description: str = "", **kwargs: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": name,
        "type": col_type,
        "description": description,
        "nullable": kwargs.pop("nullable", False),
        "unique": kwargs.pop("unique", False),
        "is_primary_key": kwargs.pop("is_primary_key", False),
        "distribution": kwargs.pop("distribution", "uniform"),
    }
    data.update(kwargs)
    return data


CUSTOMER_PROFILES = [
    "Frequent Shopper",
    "Occasional Shopper",
    "High-Value Customer",
    "Budget-Conscious",
    "Discount-Driven",
    "Category-Focused",
    "Seasonal Shopper",
    "Recently Acquired",
    "Inactive",
]

CUSTOMER_PROFILE_WEIGHTS = [16, 24, 10, 16, 12, 8, 6, 5, 3]


ECOMMERCE_SCENARIOS: dict[str, dict[str, Any]] = {
    "online_marketplace": {
        "name": "Large Online Marketplace",
        "categories": ["Electronics", "Apparel", "Home & Kitchen", "Beauty & Personal Care", "Books", "Groceries"],
        "weights": [22, 22, 18, 15, 10, 13],
        "price_min": 5.0,
        "price_max": 950.0,
    },
    "neighbourhood_retail": {
        "name": "Small Neighbourhood Retail Store",
        "categories": ["Groceries", "Beauty & Personal Care", "Household", "Snacks & Beverages", "Stationery"],
        "weights": [35, 20, 20, 18, 7],
        "price_min": 1.5,
        "price_max": 85.0,
    },
    "grocery_delivery": {
        "name": "Grocery Delivery Service",
        "categories": ["Fresh Produce", "Dairy & Bakery", "Staples", "Snacks & Beverages", "Household"],
        "weights": [28, 24, 22, 16, 10],
        "price_min": 1.0,
        "price_max": 60.0,
    },
    "fashion_ecommerce": {
        "name": "Fashion & Apparel Store",
        "categories": ["Tops & Tees", "Denim & Trousers", "Footwear", "Accessories", "Outerwear"],
        "weights": [28, 22, 20, 18, 12],
        "price_min": 12.0,
        "price_max": 320.0,
    },
    "electronics_store": {
        "name": "Electronics & Gadgets Store",
        "categories": ["Audio & Headphones", "Laptops & Tablets", "Smartphones", "Accessories", "Smart Home"],
        "weights": [24, 18, 20, 26, 12],
        "price_min": 15.0,
        "price_max": 1800.0,
    },
}


ECOMMERCE_RELATIONAL_PRESET: dict[str, Any] = {
    "name": "E-Commerce Relational Database",
    "description": "Customers (with behavioural profiles), Products (consistent catalog), Orders (order_date >= signup_date), and Order Items (price-aware basket quantities).",
    "scenarios": {k: v["name"] for k, v in ECOMMERCE_SCENARIOS.items()},
    "tables": [
        {
            "name": "customers",
            "row_count": 250,
            "entity_metadata_cols": ["signup_date", "city", "customer_profile", "loyalty_tier"],
            "columns": [
                _col("customer_id", "unique_id", "Customer PK", prefix="CUST-", is_primary_key=True),
                _col("full_name", "text", "Customer name", text_kind="name"),
                _col("email", "email", "Customer email", unique=True),
                _col("phone", "phone", "Customer phone"),
                _col("city", "text", "Home city", text_kind="city"),
                _col("customer_profile", "categorical", "Purchasing behaviour segment", categories=CUSTOMER_PROFILES, weights=CUSTOMER_PROFILE_WEIGHTS),
                _col("loyalty_tier", "categorical", "Membership tier", categories=["Bronze", "Silver", "Gold", "Platinum"], weights=[45, 30, 18, 7]),
                _col("signup_date", "date", "Account registration date", start_date="2022-01-01", end_date="2025-12-31"),
            ],
        },
        {
            "name": "products",
            "row_count": 100,
            "entity_metadata_cols": ["product_name", "category", "unit_price"],
            "columns": [
                _col("product_id", "unique_id", "Product PK", prefix="PROD-", is_primary_key=True),
                _col("product_name", "text", "Product title", text_kind="product"),
                _col("category", "categorical", "Product category", categories=ECOMMERCE_SCENARIOS["online_marketplace"]["categories"], weights=ECOMMERCE_SCENARIOS["online_marketplace"]["weights"]),
                _col("unit_price", "decimal", "Consistent catalog base price", min_value=5.0, max_value=950.0, decimal_places=2, distribution="skewed"),
                _col("in_stock", "boolean", "Currently in stock"),
            ],
        },
        {
            "name": "orders",
            "row_count": 600,
            "entity_metadata_cols": ["order_date", "customer_id"],
            "columns": [
                _col("order_id", "unique_id", "Order PK", prefix="ORD-", is_primary_key=True),
                _col("customer_id", "foreign_key", "References customers.customer_id", ref_table="customers", ref_column="customer_id"),
                _col("customer_city", "text", "Consistent customer city", rule={"type": "copy_from_fk", "fk_column": "customer_id", "source_col": "city"}),
                _col("order_date", "date", "Order placement date (>= signup_date)", start_date="2022-01-01", end_date="2026-11-26", rule={"type": "date_after_fk", "fk_column": "customer_id", "ref_date_column": "signup_date", "min_days": 0, "max_days": 365}),
                _col("delivery_date", "date", "Delivery date (>= order_date)", start_date="2022-01-01", end_date="2026-12-15", rule={"type": "date_after", "source": "order_date", "min_days": 1, "max_days": 10}),
                _col("status", "categorical", "Order status", categories=["Delivered", "Shipped", "Processing", "Cancelled"], weights=[72, 13, 9, 6]),
                _col("payment_method", "categorical", "Payment method", categories=["Credit Card", "UPI", "Debit Card", "Net Banking", "COD"], weights=[34, 32, 16, 10, 8]),
            ],
        },
        {
            "name": "order_items",
            "row_count": 1500,
            "columns": [
                _col("item_id", "unique_id", "Order item PK", prefix="ITM-", is_primary_key=True),
                _col("order_id", "foreign_key", "References orders.order_id", ref_table="orders", ref_column="order_id"),
                _col("product_id", "foreign_key", "References products.product_id", ref_table="products", ref_column="product_id"),
                _col("product_category", "text", "Consistent product category", rule={"type": "copy_from_fk", "fk_column": "product_id", "source_col": "category"}),
                _col("unit_price", "decimal", "Product unit price", min_value=1.0, max_value=2000.0, decimal_places=2, rule={"type": "copy_from_fk", "fk_column": "product_id", "source_col": "unit_price"}),
                _col("quantity", "integer", "Price-aware basket quantity", min_value=1, max_value=8, rule={"type": "basket_quantity", "price_col": "unit_price"}),
                _col("discount_pct", "percentage", "Applied discount %", min_value=0.0, max_value=30.0, decimal_places=1, distribution="skewed"),
                _col("line_total", "decimal", "Net line total", min_value=1.0, max_value=15000.0, decimal_places=2, rule={"type": "multiply_discount", "qty": "quantity", "price": "unit_price", "discount": "discount_pct"}),
            ],
        },
    ],
}
