import re
from functools import wraps
from urllib.parse import quote_plus
from flask import abort, current_app, jsonify, redirect, request, session, url_for
from flask_login import current_user


def get_company_profile() -> dict:
    """Single source of truth for company name, slogans, and live DB contact settings."""
    from models.user import CompanySetting

    cfg = current_app.config
    setting = CompanySetting.query.first()
    name = setting.company_name if setting else cfg["COMPANY_NAME"]
    phone = setting.phone if setting else cfg["COMPANY_PHONE"]
    email = setting.email if setting else cfg["COMPANY_EMAIL"]
    address = setting.address if setting else cfg["COMPANY_ADDRESS"]
    updated_at = setting.updated_at if setting else None

    tel_clean = re.sub(r"[^\d+]", "", phone or "")
    return {
        "name": name,
        "short_name": cfg["COMPANY_SHORT_NAME"],
        "slogan_main": cfg["COMPANY_SLOGAN_MAIN"],
        "slogan_second": cfg["COMPANY_SLOGAN_SECOND"],
        "tagline": cfg["COMPANY_TAGLINE"],
        "phone": phone,
        "tel_href": f"tel:{tel_clean}",
        "email": email,
        "address": address,
        "maps_url": f"https://www.google.com/maps/search/?api=1&query={quote_plus(address or '')}",
        "gstin": cfg.get("COMPANY_GSTIN", ""),
        "updated_at": updated_at,
    }


def normalize_phone(raw: str) -> str:
    """Normalize a mobile phone number to digits (and leading + if provided)."""
    if not raw:
        return ""
    cleaned = re.sub(r"[\s\-\(\)]+", "", raw.strip())
    if cleaned.startswith("+"):
        digits = re.sub(r"\D", "", cleaned[1:])
        return f"+{digits}" if digits else ""
    digits = re.sub(r"\D", "", cleaned)
    return digits


def is_valid_phone(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return 10 <= len(digits) <= 15


def role_required(*allowed_roles):
    """Strict RBAC decorator preventing cross-role URL access."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            is_api = request.path.startswith("/api/") or request.is_json
            if not current_user.is_authenticated:
                if is_api:
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))

            if not current_user.active:
                if is_api:
                    return jsonify({"error": "Account is disabled."}), 403
                abort(403)

            if current_user.role not in allowed_roles:
                if is_api:
                    return jsonify({"error": "Access denied for your role."}), 403
                abort(403)

            return fn(*args, **kwargs)

        return wrapper

    return decorator


def add_to_pending_cart(product_id: int, quantity: int = 1) -> None:
    """Store guest-selected cart items in signed session until login completes."""
    pending = session.get("pending_cart", {})
    key = str(product_id)
    pending[key] = int(pending.get(key, 0)) + max(1, int(quantity))
    session["pending_cart"] = pending
    session.modified = True


def get_or_create_cart(user):
    from database.db import db
    from models.order import Cart

    if user.role not in ("customer", "wholesale"):
        return None
    cart_type = "wholesale" if user.role == "wholesale" else "retail"
    cart = Cart.query.filter_by(user_id=user.id, cart_type=cart_type).first()
    if not cart:
        cart = Cart(user_id=user.id, cart_type=cart_type)
        db.session.add(cart)
        db.session.flush()
    return cart


def merge_pending_cart_for_user(user) -> int:
    """Merge guest-preserved cart items into the logged-in customer or dealer DB cart."""
    from database.db import db
    from models.order import CartItem
    from models.product import Product

    pending = session.pop("pending_cart", None)
    if not pending or user.role not in ("customer", "wholesale"):
        return 0

    cart = get_or_create_cart(user)
    merged_count = 0
    for pid_str, raw_qty in pending.items():
        try:
            pid = int(pid_str)
            qty = max(1, int(raw_qty))
        except (TypeError, ValueError):
            continue

        product = db.session.get(Product, pid)
        if not product or not product.is_available or product.stock <= 0:
            continue

        if user.role == "wholesale":
            if product.stock < product.min_wholesale_qty:
                continue
            qty = max(qty, product.min_wholesale_qty)

        existing = CartItem.query.filter_by(cart_id=cart.id, product_id=product.id).first()
        if existing:
            new_qty = min(product.stock, existing.quantity + qty)
            existing.quantity = new_qty
        else:
            new_qty = min(product.stock, qty)
            db.session.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=new_qty))
        merged_count += 1

    db.session.commit()
    session.modified = True
    return merged_count


def get_cart_count(user) -> int:
    if not user or not getattr(user, "is_authenticated", False):
        pending = session.get("pending_cart", {})
        return sum(int(v) for v in pending.values()) if isinstance(pending, dict) else 0
    if user.role not in ("customer", "wholesale"):
        return 0
    from models.order import Cart
    cart_type = "wholesale" if user.role == "wholesale" else "retail"
    cart = Cart.query.filter_by(user_id=user.id, cart_type=cart_type).first()
    if not cart:
        return 0
    return sum(item.quantity for item in cart.items)
