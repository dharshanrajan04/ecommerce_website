from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from database.db import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(20), nullable=False)  # 'admin', 'customer', 'wholesale'
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=True)
    email = db.Column(db.String(120), nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    admin_profile = db.relationship(
        "AdminUser", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    dealer_profile = db.relationship(
        "WholesaleDealer", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    addresses = db.relationship(
        "CustomerAddress", back_populates="user", cascade="all, delete-orphan"
    )
    carts = db.relationship("Cart", back_populates="user", cascade="all, delete-orphan")
    orders = db.relationship("Order", back_populates="user")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw_password)

    def get_id(self):
        return str(self.id)

    @property
    def active(self) -> bool:
        if self.role == "wholesale" and self.dealer_profile:
            return bool(self.is_active and self.dealer_profile.is_active)
        return bool(self.is_active)


class AdminUser(db.Model):
    __tablename__ = "admin_users"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    admin_id = db.Column(db.String(40), unique=True, nullable=False)
    department = db.Column(db.String(80), nullable=False, default="Operations")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="admin_profile")
    created_dealers = db.relationship("WholesaleDealer", back_populates="creator")
    created_invoices = db.relationship("Invoice", back_populates="created_by_admin")


class WholesaleDealer(db.Model):
    __tablename__ = "wholesale_dealers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    dealer_id = db.Column(db.String(40), unique=True, nullable=False)
    dealer_name = db.Column(db.String(120), nullable=False)
    mobile_number = db.Column(db.String(20), nullable=False)
    business_name = db.Column(db.String(160), nullable=False)
    business_address = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by = db.Column(
        db.Integer, db.ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="dealer_profile")
    creator = db.relationship("AdminUser", back_populates="created_dealers")


class CustomerAddress(db.Model):
    __tablename__ = "customer_addresses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recipient_name = db.Column(db.String(120), nullable=False)
    mobile_number = db.Column(db.String(20), nullable=False)
    house_number = db.Column(db.String(80), nullable=False)
    street_name = db.Column(db.String(160), nullable=False)
    area = db.Column(db.String(160), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)
    pin_code = db.Column(db.String(20), nullable=False)
    delivery_instructions = db.Column(db.Text, nullable=True)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="addresses")

    def to_dict(self):
        return {
            "id": self.id,
            "recipient_name": self.recipient_name,
            "mobile_number": self.mobile_number,
            "house_number": self.house_number,
            "street_name": self.street_name,
            "area": self.area,
            "city": self.city,
            "state": self.state,
            "pin_code": self.pin_code,
            "delivery_instructions": self.delivery_instructions or "",
            "is_default": bool(self.is_default),
        }

    def formatted_line(self):
        parts = [
            self.house_number,
            self.street_name,
            self.area,
            f"{self.city}, {self.state} - {self.pin_code}",
        ]
        return ", ".join(p for p in parts if p)


class CompanySetting(db.Model):
    """Central single-row database configuration for company contact & branding details."""
    __tablename__ = "company_settings"

    id = db.Column(db.Integer, primary_key=True)
    company_name = db.Column(db.String(160), nullable=False, default="APPLE BRAND SPICES")
    phone = db.Column(db.String(40), nullable=False)
    email = db.Column(db.String(160), nullable=False)
    address = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
