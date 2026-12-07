from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_
from database.db import db
from models.order import Invoice, Order
from models.product import Category, Product
from models.user import CustomerAddress
from utils.security import get_cart_count, role_required

wholesale_bp = Blueprint("wholesale", __name__, url_prefix="/wholesale")


@wholesale_bp.route("/")
@role_required("wholesale")
def dashboard():
    dealer = current_user.dealer_profile
    categories = Category.query.filter_by(is_active=True).order_by(Category.mrp_value.asc(), Category.name.asc()).all()

    cat_slug = (request.args.get("category") or "").strip()
    search_q = (request.args.get("q") or "").strip()

    query = Product.query.join(Category).filter(
        Product.is_available.is_(True),
        Category.is_active.is_(True),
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

    # Strictly return wholesale pricing only
    products_data = [p.to_public_dict(role="wholesale") for p in query.order_by(Product.id.asc()).all()]

    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.id.desc()).all()
    total_spend = sum(float(o.total_amount) for o in orders if o.status != "Cancelled")
    active_orders = sum(1 for o in orders if o.status not in ("Delivered", "Cancelled"))

    return render_template(
        "wholesale/dashboard.html",
        dealer=dealer,
        products=products_data,
        categories=categories,
        selected_category=selected_category,
        search_q=search_q,
        total_orders=len(orders),
        active_orders=active_orders,
        total_spend=total_spend,
        cart_count=get_cart_count(current_user),
    )


@wholesale_bp.route("/orders")
@role_required("wholesale")
def orders():
    dealer = current_user.dealer_profile
    dealer_orders = (
        Order.query.filter_by(user_id=current_user.id)
        .order_by(Order.id.desc())
        .all()
    )
    return render_template("wholesale/orders.html", dealer=dealer, orders=dealer_orders)


@wholesale_bp.route("/profile", methods=["GET", "POST"])
@role_required("wholesale")
def profile():
    dealer = current_user.dealer_profile
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_business":
            mobile = (request.form.get("mobile_number") or "").strip()
            address = (request.form.get("business_address") or "").strip()
            if not mobile or not address:
                flash("Mobile number and business address are required.", "danger")
            else:
                dealer.mobile_number = mobile
                dealer.business_address = address
                db.session.commit()
                flash("Business profile details updated.", "success")
        elif action == "add_address":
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
                flash("Please fill all required warehouse/delivery address fields.", "danger")
            else:
                make_default = request.form.get("is_default") == "on"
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
                flash("Additional delivery warehouse address added.", "success")
        return redirect(url_for("wholesale.profile"))

    addresses = (
        CustomerAddress.query.filter_by(user_id=current_user.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id.desc())
        .all()
    )
    return render_template("wholesale/profile.html", dealer=dealer, addresses=addresses)


@wholesale_bp.route("/billing")
@role_required("wholesale")
def billing():
    dealer = current_user.dealer_profile
    history = (
        Invoice.query.filter_by(
            billing_source="wholesale_pos",
            created_by_user_id=current_user.id,
        )
        .order_by(Invoice.id.desc())
        .limit(100)
        .all()
    )
    default_tax = current_app.config.get("DEFAULT_TAX_RATE", 0.0)
    return render_template(
        "wholesale/billing.html",
        dealer=dealer,
        invoices=history,
        default_tax=default_tax,
    )
