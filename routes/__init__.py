from routes.auth import auth_bp
from routes.products import products_bp
from routes.orders import orders_bp
from routes.customer import customer_bp
from routes.wholesale import wholesale_bp
from routes.admin import admin_bp
from routes.billing import billing_bp

__all__ = [
    "auth_bp",
    "products_bp",
    "orders_bp",
    "customer_bp",
    "wholesale_bp",
    "admin_bp",
    "billing_bp",
]
