from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_
from database.db import db
from models.order import Order
from models.product import Category, Product
from models.user import CustomerAddress
from utils.security import get_cart_count, role_required

customer_bp = Blueprint("customer", __name__, url_prefix="/customer")


@customer_bp.route("/")
@role_required("customer")
def dashboard():
    orders = (
        Order.query.filter_by(user_id=current_user.id)
        .order_by(Order.id.desc())
        .all()
    )
    addresses = (
        CustomerAddress.query.filter_by(user_id=current_user.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id.desc())
        .all()
    )
    active_orders = sum(1 for o in orders if o.status not in ("Delivered", "Cancelled"))
    total_spent = sum(float(o.total_amount) for o in orders if o.status != "Cancelled")

    categories = Category.query.filter_by(is_active=True).order_by(Category.mrp_value.asc(), Category.name.asc()).all()
    featured_products = (
        Product.query.filter_by(is_available=True)
        .filter(Product.stock > 0)
        .order_by(Product.is_featured.desc(), Product.id.desc())
        .limit(8)
        .all()
    )

    return render_template(
        "customer/dashboard.html",
        recent_orders=orders[:5],
        total_orders=len(orders),
        active_orders=active_orders,
        total_spent=total_spent,
        addresses_count=len(addresses),
        cart_count=get_cart_count(current_user),
        categories=categories,
        featured_products=[p.to_public_dict(role="customer") for p in featured_products],
    )


@customer_bp.route("/products")
@role_required("customer")
def products():
    categories = Category.query.filter_by(is_active=True).order_by(Category.mrp_value.asc(), Category.name.asc()).all()
    cat_slug = (request.args.get("category") or "").strip()
    search_q = (request.args.get("q") or "").strip()

    query = Product.query.join(Category).filter(
        Product.is_available.is_(True), Category.is_active.is_(True)
    )
    selected_category = None
    if cat_slug:
        selected_category = Category.query.filter_by(slug=cat_slug, is_active=True).first()
        if selected_category:
            query = query.filter(Product.category_id == selected_category.id)
    if search_q:
        pat = f"%{search_q}%"
        query = query.filter(
            or_(
                Product.name.ilike(pat),
                Product.product_code.ilike(pat),
                Product.description.ilike(pat),
            )
        )

    items = [p.to_public_dict(role="customer") for p in query.order_by(Product.id.asc()).all()]
    return render_template(
        "customer/products.html",
        products=items,
        categories=categories,
        selected_category=selected_category,
        search_q=search_q,
    )


@customer_bp.route("/orders")
@role_required("customer")
def orders():
    user_orders = (
        Order.query.filter_by(user_id=current_user.id)
        .order_by(Order.id.desc())
        .all()
    )
    return render_template("customer/orders.html", orders=user_orders)


@customer_bp.route("/addresses", methods=["GET"])
@role_required("customer")
def addresses():
    saved = (
        CustomerAddress.query.filter_by(user_id=current_user.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id.desc())
        .all()
    )
    return render_template("customer/addresses.html", addresses=saved)


@customer_bp.route("/addresses/add", methods=["POST"])
@role_required("customer")
def add_address():
    required = [
        "recipient_name",
        "mobile_number",
        "house_number",
        "street_name",
        "area",
        "city",
        "state",
        "pin_code",
    ]
    missing = [f for f in required if not (request.form.get(f) or "").strip()]
    if missing:
        flash("Please complete all required address fields.", "danger")
        return redirect(request.referrer or url_for("customer.addresses"))

    make_default = request.form.get("is_default") == "on"
    existing_count = CustomerAddress.query.filter_by(user_id=current_user.id).count()
    if existing_count == 0:
        make_default = True

    if make_default:
        CustomerAddress.query.filter_by(user_id=current_user.id).update({"is_default": False})

    addr = CustomerAddress(
        user_id=current_user.id,
        recipient_name=request.form["recipient_name"].strip(),
        mobile_number=request.form["mobile_number"].strip(),
        house_number=request.form["house_number"].strip(),
        street_name=request.form["street_name"].strip(),
        area=request.form["area"].strip(),
        city=request.form["city"].strip(),
        state=request.form["state"].strip(),
        pin_code=request.form["pin_code"].strip(),
        delivery_instructions=(request.form.get("delivery_instructions") or "").strip(),
        is_default=make_default,
    )
    db.session.add(addr)
    db.session.commit()
    flash("Delivery address saved successfully.", "success")
    next_target = request.form.get("next") or ""
    if next_target == "cart":
        return redirect(url_for("orders.view_cart"))
    return redirect(url_for("customer.addresses"))


@customer_bp.route("/addresses/edit/<int:addr_id>", methods=["POST"])
@role_required("customer")
def edit_address(addr_id: int):
    addr = CustomerAddress.query.filter_by(id=addr_id, user_id=current_user.id).first_or_404()
    required = [
        "recipient_name",
        "mobile_number",
        "house_number",
        "street_name",
        "area",
        "city",
        "state",
        "pin_code",
    ]
    if any(not (request.form.get(f) or "").strip() for f in required):
        flash("All required address fields must be filled.", "danger")
        return redirect(url_for("customer.addresses"))

    addr.recipient_name = request.form["recipient_name"].strip()
    addr.mobile_number = request.form["mobile_number"].strip()
    addr.house_number = request.form["house_number"].strip()
    addr.street_name = request.form["street_name"].strip()
    addr.area = request.form["area"].strip()
    addr.city = request.form["city"].strip()
    addr.state = request.form["state"].strip()
    addr.pin_code = request.form["pin_code"].strip()
    addr.delivery_instructions = (request.form.get("delivery_instructions") or "").strip()

    if request.form.get("is_default") == "on":
        CustomerAddress.query.filter_by(user_id=current_user.id).update({"is_default": False})
        addr.is_default = True

    db.session.commit()
    flash("Address updated.", "success")
    return redirect(url_for("customer.addresses"))


@customer_bp.route("/addresses/default/<int:addr_id>", methods=["POST"])
@role_required("customer")
def set_default_address(addr_id: int):
    addr = CustomerAddress.query.filter_by(id=addr_id, user_id=current_user.id).first_or_404()
    CustomerAddress.query.filter_by(user_id=current_user.id).update({"is_default": False})
    addr.is_default = True
    db.session.commit()
    flash("Default delivery address updated.", "success")
    return redirect(url_for("customer.addresses"))


@customer_bp.route("/addresses/delete/<int:addr_id>", methods=["POST"])
@role_required("customer")
def delete_address(addr_id: int):
    addr = CustomerAddress.query.filter_by(id=addr_id, user_id=current_user.id).first_or_404()
    db.session.delete(addr)
    db.session.commit()
    flash("Address deleted.", "info")
    return redirect(url_for("customer.addresses"))
