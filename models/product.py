import re
from datetime import datetime, timezone
from decimal import Decimal
from database.db import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug or "category"


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    mrp_value = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    products = db.relationship("Product", back_populates="category")


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    product_code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    image_path = db.Column(db.String(255), nullable=False)
    mrp = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    retail_price = db.Column(db.Numeric(12, 2), nullable=False)
    wholesale_price = db.Column(db.Numeric(12, 2), nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)
    min_wholesale_qty = db.Column(db.Integer, nullable=False, default=10)
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    is_featured = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    category = db.relationship("Category", back_populates="products")
    cart_items = db.relationship(
        "CartItem", back_populates="product", cascade="all, delete-orphan"
    )
    order_items = db.relationship("OrderItem", back_populates="product")

    @staticmethod
    def generate_next_code() -> str:
        latest = db.session.query(Product.id).order_by(Product.id.desc()).first()
        next_num = (latest[0] + 10001) if latest else 10001
        candidate = f"PRD-{next_num}"
        while Product.query.filter_by(product_code=candidate).first() is not None:
            next_num += 1
            candidate = f"PRD-{next_num}"
        return candidate

    def price_for_role(self, role: str | None) -> float:
        if role == "wholesale":
            return float(Decimal(self.wholesale_price))
        return float(Decimal(self.retail_price))

    def to_public_dict(self, role: str | None = None) -> dict:
        """Return product representation strictly respecting role pricing visibility."""
        data = {
            "id": self.id,
            "product_code": self.product_code,
            "name": self.name,
            "description": self.description,
            "category_id": self.category_id,
            "category_name": self.category.name if self.category else "",
            "category_mrp": float(Decimal(self.category.mrp_value)) if self.category else float(Decimal(self.mrp)),
            "mrp": float(Decimal(self.mrp)),
            "image_path": self.image_path,
            "stock": int(self.stock),
            "is_available": bool(self.is_available),
            "is_featured": bool(self.is_featured),
        }
        if role == "wholesale":
            data["price"] = float(Decimal(self.wholesale_price))
            data["min_wholesale_qty"] = int(self.min_wholesale_qty)
            data["pricing_tier"] = "wholesale"
        elif role == "admin":
            data["retail_price"] = float(Decimal(self.retail_price))
            data["wholesale_price"] = float(Decimal(self.wholesale_price))
            data["min_wholesale_qty"] = int(self.min_wholesale_qty)
            data["price"] = float(Decimal(self.retail_price))
        else:
            # Visitors and normal customers must NEVER receive wholesale pricing
            data["price"] = float(Decimal(self.retail_price))
            data["pricing_tier"] = "retail"
        return data
