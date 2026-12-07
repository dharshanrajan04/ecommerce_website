from datetime import datetime, timezone
from decimal import Decimal
from database.db import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


ORDER_STATUSES = [
    "Pending",
    "Confirmed",
    "Processing",
    "Shipped",
    "Delivered",
    "Cancelled",
]


class Cart(db.Model):
    __tablename__ = "carts"
    __table_args__ = (db.UniqueConstraint("user_id", "cart_type", name="uq_user_cart_type"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    cart_type = db.Column(db.String(20), nullable=False)  # 'retail' or 'wholesale'
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="carts")
    items = db.relationship(
        "CartItem", back_populates="cart", cascade="all, delete-orphan", order_by="CartItem.id"
    )


class CartItem(db.Model):
    __tablename__ = "cart_items"
    __table_args__ = (db.UniqueConstraint("cart_id", "product_id", name="uq_cart_product"),)

    id = db.Column(db.Integer, primary_key=True)
    cart_id = db.Column(
        db.Integer, db.ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    quantity = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    cart = db.relationship("Cart", back_populates="items")
    product = db.relationship("Product", back_populates="cart_items")

    def unit_price(self) -> float:
        if not self.product:
            return 0.0
        role = "wholesale" if self.cart.cart_type == "wholesale" else "customer"
        return self.product.price_for_role(role)

    def line_total(self) -> float:
        return round(self.unit_price() * self.quantity, 2)


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(40), unique=True, nullable=False)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    order_type = db.Column(db.String(20), nullable=False)  # 'retail' or 'wholesale'
    address_id = db.Column(
        db.Integer, db.ForeignKey("customer_addresses.id", ondelete="SET NULL"), nullable=True
    )
    shipping_snapshot = db.Column(db.Text, nullable=False)
    subtotal = db.Column(db.Numeric(12, 2), nullable=False)
    discount_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_amount = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Pending")
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="orders")
    address = db.relationship("CustomerAddress")
    items = db.relationship(
        "OrderItem", back_populates="order", cascade="all, delete-orphan"
    )
    invoice = db.relationship("Invoice", back_populates="order", uselist=False)
    payments = db.relationship(
        "Payment", back_populates="order", cascade="all, delete-orphan"
    )

    @staticmethod
    def generate_order_number() -> str:
        date_part = datetime.now().strftime("%Y%m%d")
        latest = db.session.query(Order.id).order_by(Order.id.desc()).first()
        seq = (latest[0] + 1) if latest else 1
        candidate = f"ORD-{date_part}-{seq:04d}"
        while Order.query.filter_by(order_number=candidate).first() is not None:
            seq += 1
            candidate = f"ORD-{date_part}-{seq:04d}"
        return candidate


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(
        db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    product_code = db.Column(db.String(40), nullable=False)
    product_name = db.Column(db.String(180), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False)
    line_total = db.Column(db.Numeric(12, 2), nullable=False)

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product", back_populates="order_items")


class Invoice(db.Model):
    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(40), unique=True, nullable=False)
    order_id = db.Column(
        db.Integer, db.ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    billing_source = db.Column(db.String(30), nullable=False, default="order")
    customer_name = db.Column(db.String(120), nullable=False)
    customer_phone = db.Column(db.String(20), nullable=False)
    items_json = db.Column(db.Text, nullable=False)
    subtotal = db.Column(db.Numeric(12, 2), nullable=False)
    discount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    tax_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    grand_total = db.Column(db.Numeric(12, 2), nullable=False)
    payment_status = db.Column(db.String(30), nullable=False, default="Paid")
    pdf_path = db.Column(db.String(255), nullable=True)
    created_by_admin_id = db.Column(
        db.Integer, db.ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    order = db.relationship("Order", back_populates="invoice")
    created_by_admin = db.relationship("AdminUser", back_populates="created_invoices")
    created_by_user = db.relationship("User", foreign_keys=[created_by_user_id])
    payments = db.relationship("Payment", back_populates="invoice")

    @staticmethod
    def generate_invoice_number() -> str:
        date_part = datetime.now().strftime("%Y%m%d")
        latest = db.session.query(Invoice.id).order_by(Invoice.id.desc()).first()
        seq = (latest[0] + 1) if latest else 1
        candidate = f"INV-{date_part}-{seq:04d}"
        while Invoice.query.filter_by(invoice_number=candidate).first() is not None:
            seq += 1
            candidate = f"INV-{date_part}-{seq:04d}"
        return candidate


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(
        db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=True
    )
    invoice_id = db.Column(
        db.Integer, db.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True
    )
    payment_method = db.Column(db.String(40), nullable=False, default="COD")
    payment_status = db.Column(db.String(30), nullable=False, default="Pending")
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    transaction_reference = db.Column(db.String(100), nullable=True)
    gateway_payload = db.Column(db.Text, nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    order = db.relationship("Order", back_populates="payments")
    invoice = db.relationship("Invoice", back_populates="payments")
