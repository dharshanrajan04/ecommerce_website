import csv
import io
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from flask import (
    Blueprint,
    Response,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from sqlalchemy import func, or_
from database.db import db
from models.order import ORDER_STATUSES, Invoice, Order, OrderItem, Payment
from models.product import Category, Product, slugify
from models.user import AdminUser, CompanySetting, CustomerAddress, User, WholesaleDealer
from utils.image_utils import generate_product_placeholder, save_uploaded_product_image
from utils.security import is_valid_phone, normalize_phone, role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compute_sales_metrics():
    now = _utc_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=6)
    month_start = today_start - timedelta(days=29)

    valid_orders = Order.query.filter(Order.status != "Cancelled").all()
    pos_invoices = Invoice.query.filter_by(billing_source="admin_pos").all()

    total_retail = sum(float(o.total_amount) for o in valid_orders if o.order_type == "retail")
    total_wholesale = sum(float(o.total_amount) for o in valid_orders if o.order_type == "wholesale")
    total_pos = sum(float(inv.grand_total) for inv in pos_invoices)
    total_sales = total_retail + total_wholesale + total_pos

    def sum_since(cutoff):
        ord_sum = sum(float(o.total_amount) for o in valid_orders if o.created_at >= cutoff)
        inv_sum = sum(float(inv.grand_total) for inv in pos_invoices if inv.created_at >= cutoff)
        return ord_sum + inv_sum

    daily_sales = sum_since(today_start)
    weekly_sales = sum_since(week_start)
    monthly_sales = sum_since(month_start)

    # 14-day revenue trend for charts
    day_buckets = {}
    for offset in range(13, -1, -1):
        d = (today_start - timedelta(days=offset)).strftime("%Y-%m-%d")
        day_buckets[d] = {"retail": 0.0, "wholesale": 0.0, "pos": 0.0}

    for o in valid_orders:
        key = o.created_at.strftime("%Y-%m-%d")
        if key in day_buckets:
            day_buckets[key][o.order_type] += float(o.total_amount)
    for inv in pos_invoices:
        key = inv.created_at.strftime("%Y-%m-%d")
        if key in day_buckets:
            day_buckets[key]["pos"] += float(inv.grand_total)

    chart_labels = [datetime.strptime(k, "%Y-%m-%d").strftime("%d %b") for k in day_buckets]
    chart_retail = [round(v["retail"], 2) for v in day_buckets.values()]
    chart_wholesale = [round(v["wholesale"], 2) for v in day_buckets.values()]
    chart_pos = [round(v["pos"], 2) for v in day_buckets.values()]

    return {
        "daily_sales": round(daily_sales, 2),
        "weekly_sales": round(weekly_sales, 2),
        "monthly_sales": round(monthly_sales, 2),
        "total_sales": round(total_sales, 2),
        "retail_sales": round(total_retail, 2),
        "wholesale_sales": round(total_wholesale, 2),
        "pos_sales": round(total_pos, 2),
        "chart_labels": chart_labels,
        "chart_retail": chart_retail,
        "chart_wholesale": chart_wholesale,
        "chart_pos": chart_pos,
    }


@admin_bp.route("/")
@role_required("admin")
def dashboard():
    total_products = Product.query.count()
    total_orders = Order.query.count()
    pending_orders = Order.query.filter_by(status="Pending").count()
    completed_orders = Order.query.filter_by(status="Delivered").count()
    total_customers = User.query.filter_by(role="customer").count()
    total_dealers = WholesaleDealer.query.count()

    sales = _compute_sales_metrics()

    status_counts = {}
    for st in ORDER_STATUSES:
        status_counts[st] = Order.query.filter_by(status=st).count()

    recent_orders = Order.query.order_by(Order.id.desc()).limit(8).all()
    low_stock_products = Product.query.filter(Product.stock <= 20).order_by(Product.stock.asc()).limit(6).all()

    return render_template(
        "admin/dashboard.html",
        total_products=total_products,
        total_orders=total_orders,
        pending_orders=pending_orders,
        completed_orders=completed_orders,
        total_customers=total_customers,
        total_dealers=total_dealers,
        sales=sales,
        status_counts=status_counts,
        recent_orders=recent_orders,
        low_stock_products=low_stock_products,
    )


# ---------------------------------------------------------------------------
# CATEGORY MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/categories")
@role_required("admin")
def categories():
    cats = Category.query.order_by(Category.mrp_value.asc(), Category.name.asc()).all()
    product_counts = dict(
        db.session.query(Product.category_id, func.count(Product.id))
        .group_by(Product.category_id)
        .all()
    )
    return render_template("admin/categories.html", categories=cats, product_counts=product_counts)


@admin_bp.route("/categories/add", methods=["POST"])
@role_required("admin")
def add_category():
    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip()
    try:
        mrp_value = Decimal(request.form.get("mrp_value", "0"))
    except Exception:
        flash("Please enter a valid numeric MRP value.", "danger")
        return redirect(url_for("admin.categories"))

    if len(name) < 2:
        flash("Category name must be at least 2 characters.", "danger")
        return redirect(url_for("admin.categories"))
    if mrp_value <= 0:
        flash("Category MRP value must be greater than zero.", "danger")
        return redirect(url_for("admin.categories"))

    slug = slugify(name)
    if Category.query.filter(or_(func.lower(Category.name) == name.lower(), Category.slug == slug)).first():
        flash("A category with that name already exists.", "warning")
        return redirect(url_for("admin.categories"))

    db.session.add(
        Category(
            name=name,
            slug=slug,
            mrp_value=mrp_value,
            description=description,
            is_active=True,
        )
    )
    db.session.commit()
    flash(f"Category '{name}' (MRP ₹{mrp_value}) created.", "success")
    return redirect(url_for("admin.categories"))


@admin_bp.route("/categories/edit/<int:cat_id>", methods=["POST"])
@role_required("admin")
def edit_category(cat_id: int):
    cat = db.session.get(Category, cat_id)
    if not cat:
        flash("Category not found.", "danger")
        return redirect(url_for("admin.categories"))

    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip()
    is_active = request.form.get("is_active") == "on"
    try:
        mrp_value = Decimal(request.form.get("mrp_value", str(cat.mrp_value)))
    except Exception:
        flash("Please enter a valid numeric MRP value.", "danger")
        return redirect(url_for("admin.categories"))

    if len(name) < 2:
        flash("Category name must be at least 2 characters.", "danger")
        return redirect(url_for("admin.categories"))
    if mrp_value <= 0:
        flash("Category MRP value must be greater than zero.", "danger")
        return redirect(url_for("admin.categories"))

    slug = slugify(name)
    conflict = Category.query.filter(
        Category.id != cat.id,
        or_(func.lower(Category.name) == name.lower(), Category.slug == slug),
    ).first()
    if conflict:
        flash("Another category already uses this name.", "warning")
        return redirect(url_for("admin.categories"))

    old_mrp = Decimal(cat.mrp_value)
    cat.name = name
    cat.slug = slug
    cat.mrp_value = mrp_value
    cat.description = description
    cat.is_active = is_active

    # Automatically update assigned products' MRP when category MRP changes
    if old_mrp != mrp_value:
        Product.query.filter_by(category_id=cat.id).update({"mrp": mrp_value})
        if request.form.get("sync_retail") == "on":
            Product.query.filter_by(category_id=cat.id).update({"retail_price": mrp_value})

    db.session.commit()
    flash(f"Category '{name}' updated.", "success")
    return redirect(url_for("admin.categories"))


@admin_bp.route("/categories/delete/<int:cat_id>", methods=["POST"])
@role_required("admin")
def delete_category(cat_id: int):
    cat = db.session.get(Category, cat_id)
    if not cat:
        flash("Category not found.", "danger")
        return redirect(url_for("admin.categories"))

    in_use = Product.query.filter_by(category_id=cat.id).count()
    if in_use > 0:
        flash(
            f"Cannot delete '{cat.name}' because {in_use} product(s) belong to this category.",
            "danger",
        )
        return redirect(url_for("admin.categories"))

    db.session.delete(cat)
    db.session.commit()
    flash(f"Category '{cat.name}' deleted.", "info")
    return redirect(url_for("admin.categories"))


# ---------------------------------------------------------------------------
# PRODUCT MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/products")
@role_required("admin")
def products():
    q = (request.args.get("q") or "").strip()
    cat_id = request.args.get("category_id", type=int)

    query = Product.query.join(Category)
    if cat_id:
        query = query.filter(Product.category_id == cat_id)
    if q:
        pat = f"%{q}%"
        query = query.filter(
            or_(
                Product.name.ilike(pat),
                Product.product_code.ilike(pat),
                Product.description.ilike(pat),
            )
        )

    prods = query.order_by(Product.id.desc()).all()
    cats = Category.query.order_by(Category.mrp_value.asc(), Category.name.asc()).all()
    next_code = Product.generate_next_code()
    return render_template(
        "admin/products.html",
        products=prods,
        categories=cats,
        next_code=next_code,
        q=q,
        selected_cat_id=cat_id,
    )


@admin_bp.route("/products/add", methods=["POST"])
@role_required("admin")
def add_product():
    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip()
    category_id = request.form.get("category_id", type=int)

    category = db.session.get(Category, category_id) if category_id else None
    if not name or not description or not category:
        flash("Product name, description, and valid category are required.", "danger")
        return redirect(url_for("admin.products"))

    try:
        raw_mrp = (request.form.get("mrp") or "").strip()
        mrp = Decimal(raw_mrp) if raw_mrp else Decimal(category.mrp_value)
        retail_price = Decimal(request.form.get("retail_price", "0"))
        wholesale_price = Decimal(request.form.get("wholesale_price", "0"))
        stock = int(request.form.get("stock", "0"))
        min_wholesale_qty = int(request.form.get("min_wholesale_qty", "10"))
    except Exception:
        flash("Please enter valid numeric values for MRP, prices, stock, and minimum wholesale qty.", "danger")
        return redirect(url_for("admin.products"))

    if mrp <= 0 or retail_price <= 0 or wholesale_price <= 0 or stock < 0 or min_wholesale_qty < 1:
        flash("MRP and prices must be positive, stock non-negative, and minimum wholesale qty at least 1.", "danger")
        return redirect(url_for("admin.products"))

    product_code = (request.form.get("product_code") or "").strip().upper()
    if not product_code:
        product_code = Product.generate_next_code()
    if len(product_code) < 2:
        flash("Product ID must be at least 2 characters.", "danger")
        return redirect(url_for("admin.products"))
    if Product.query.filter(func.upper(Product.product_code) == product_code).first():
        flash(f"Product ID '{product_code}' already exists. Please use a unique Product ID.", "danger")
        return redirect(url_for("admin.products"))

    image_file = request.files.get("image")
    if image_file and image_file.filename:
        try:
            image_path = save_uploaded_product_image(
                image_file,
                current_app.config["UPLOAD_FOLDER"],
                current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
            )
        except ValueError as err:
            flash(str(err), "danger")
            return redirect(url_for("admin.products"))
    else:
        rel_img = f"images/products/{product_code}.png"
        abs_img = f"{current_app.config['SEEDED_IMAGE_FOLDER']}/{product_code}.png"
        generate_product_placeholder(abs_img, product_code, name, category.name, idx=Product.query.count() + 1)
        image_path = rel_img

    prod = Product(
        product_code=product_code,
        name=name,
        description=description,
        category_id=category.id,
        image_path=image_path,
        mrp=mrp,
        retail_price=retail_price,
        wholesale_price=wholesale_price,
        stock=stock,
        min_wholesale_qty=min_wholesale_qty,
        is_available=request.form.get("is_available") == "on",
        is_featured=request.form.get("is_featured") == "on",
    )
    db.session.add(prod)
    db.session.commit()
    flash(f"Product '{name}' ({product_code}) added to catalogue.", "success")
    return redirect(url_for("admin.products"))


@admin_bp.route("/products/edit/<int:prod_id>", methods=["POST"])
@role_required("admin")
def edit_product(prod_id: int):
    prod = db.session.get(Product, prod_id)
    if not prod:
        flash("Product not found.", "danger")
        return redirect(url_for("admin.products"))

    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip()
    product_code = (request.form.get("product_code") or prod.product_code).strip().upper()
    category_id = request.form.get("category_id", type=int)
    category = db.session.get(Category, category_id) if category_id else None

    if len(product_code) < 2:
        flash("Product ID must be at least 2 characters.", "danger")
        return redirect(url_for("admin.products"))

    code_conflict = Product.query.filter(
        Product.id != prod.id,
        func.upper(Product.product_code) == product_code,
    ).first()
    if code_conflict:
        flash(f"Product ID '{product_code}' is already assigned to another product.", "danger")
        return redirect(url_for("admin.products"))

    try:
        raw_mrp = (request.form.get("mrp") or "").strip()
        mrp = Decimal(raw_mrp) if raw_mrp else Decimal(category.mrp_value if category else prod.mrp)
        retail_price = Decimal(request.form.get("retail_price", "0"))
        wholesale_price = Decimal(request.form.get("wholesale_price", "0"))
        stock = int(request.form.get("stock", "0"))
        min_wholesale_qty = int(request.form.get("min_wholesale_qty", "10"))
    except Exception:
        flash("Invalid numeric values entered.", "danger")
        return redirect(url_for("admin.products"))

    if not name or not description or not category:
        flash("Name, description, and category are required.", "danger")
        return redirect(url_for("admin.products"))
    if mrp <= 0 or retail_price <= 0 or wholesale_price <= 0 or stock < 0 or min_wholesale_qty < 1:
        flash("Invalid MRP, price, stock, or MOQ values.", "danger")
        return redirect(url_for("admin.products"))

    image_file = request.files.get("image")
    if image_file and image_file.filename:
        try:
            prod.image_path = save_uploaded_product_image(
                image_file,
                current_app.config["UPLOAD_FOLDER"],
                current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
            )
        except ValueError as err:
            flash(str(err), "danger")
            return redirect(url_for("admin.products"))

    prod.product_code = product_code
    prod.name = name
    prod.description = description
    prod.category_id = category.id
    prod.mrp = mrp
    prod.retail_price = retail_price
    prod.wholesale_price = wholesale_price
    prod.stock = stock
    prod.min_wholesale_qty = min_wholesale_qty
    prod.is_available = request.form.get("is_available") == "on"
    prod.is_featured = request.form.get("is_featured") == "on"

    db.session.commit()
    flash(f"Product {prod.product_code} updated.", "success")
    return redirect(url_for("admin.products"))


@admin_bp.route("/products/toggle/<int:prod_id>", methods=["POST"])
@role_required("admin")
def toggle_product(prod_id: int):
    prod = db.session.get(Product, prod_id)
    if prod:
        prod.is_available = not prod.is_available
        db.session.commit()
        state = "available" if prod.is_available else "unavailable"
        flash(f"{prod.product_code} marked as {state}.", "info")
    return redirect(url_for("admin.products"))


@admin_bp.route("/products/delete/<int:prod_id>", methods=["POST"])
@role_required("admin")
def delete_product(prod_id: int):
    prod = db.session.get(Product, prod_id)
    if prod:
        code = prod.product_code
        db.session.delete(prod)
        db.session.commit()
        flash(f"Product {code} deleted.", "info")
    return redirect(url_for("admin.products"))


# ---------------------------------------------------------------------------
# ORDER MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/orders")
@role_required("admin")
def orders():
    order_type = (request.args.get("type") or "all").strip()
    status_filter = (request.args.get("status") or "").strip()

    query = Order.query
    if order_type in ("retail", "wholesale"):
        query = query.filter_by(order_type=order_type)
    if status_filter in ORDER_STATUSES:
        query = query.filter_by(status=status_filter)

    all_orders = query.order_by(Order.id.desc()).all()
    return render_template(
        "admin/orders.html",
        orders=all_orders,
        order_type=order_type,
        status_filter=status_filter,
        order_statuses=ORDER_STATUSES,
    )


@admin_bp.route("/orders/<order_number>")
@role_required("admin")
def order_detail(order_number: str):
    order = Order.query.filter_by(order_number=order_number).first_or_404()
    shipping = json.loads(order.shipping_snapshot or "{}")
    return render_template(
        "admin/order_detail.html",
        order=order,
        shipping=shipping,
        order_statuses=ORDER_STATUSES,
    )


@admin_bp.route("/orders/<order_number>/status", methods=["POST"])
@role_required("admin")
def update_order_status(order_number: str):
    order = Order.query.filter_by(order_number=order_number).first_or_404()
    new_status = (request.form.get("status") or "").strip()
    if new_status not in ORDER_STATUSES:
        flash("Invalid order status.", "danger")
        return redirect(request.referrer or url_for("admin.orders"))

    old_status = order.status
    if old_status == new_status:
        return redirect(request.referrer or url_for("admin.order_detail", order_number=order_number))

    # Restore stock when cancelling a non-cancelled order
    if new_status == "Cancelled" and old_status != "Cancelled":
        for item in order.items:
            if item.product:
                item.product.stock += item.quantity
        for pmt in order.payments:
            if pmt.payment_status == "Pending":
                pmt.payment_status = "Failed"
        if order.invoice:
            order.invoice.payment_status = "Cancelled"

    # Deduct stock again if re-opening from Cancelled (only if stock permits)
    if old_status == "Cancelled" and new_status != "Cancelled":
        for item in order.items:
            if not item.product or item.product.stock < item.quantity:
                flash("Cannot re-open order: insufficient stock for one or more items.", "danger")
                return redirect(request.referrer or url_for("admin.order_detail", order_number=order_number))
        for item in order.items:
            item.product.stock -= item.quantity

    # Mark COD payment settled when Delivered
    if new_status == "Delivered":
        now = _utc_now()
        for pmt in order.payments:
            if pmt.payment_status == "Pending":
                pmt.payment_status = "Completed"
                pmt.paid_at = now
        if order.invoice:
            order.invoice.payment_status = "Paid"

    order.status = new_status
    db.session.commit()
    flash(f"Order {order.order_number} status updated to {new_status}.", "success")
    return redirect(request.referrer or url_for("admin.order_detail", order_number=order_number))


# ---------------------------------------------------------------------------
# SALES REPORTS
# ---------------------------------------------------------------------------
@admin_bp.route("/sales")
@role_required("admin")
def sales():
    metrics = _compute_sales_metrics()

    # Top selling products across non-cancelled orders
    top_rows = (
        db.session.query(
            OrderItem.product_code,
            OrderItem.product_name,
            func.sum(OrderItem.quantity).label("units"),
            func.sum(OrderItem.line_total).label("revenue"),
        )
        .join(Order)
        .filter(Order.status != "Cancelled")
        .group_by(OrderItem.product_code, OrderItem.product_name)
        .order_by(func.sum(OrderItem.line_total).desc())
        .limit(10)
        .all()
    )

    # Category revenue breakdown
    cat_breakdown = defaultdict(float)
    order_items = (
        OrderItem.query.join(Order)
        .filter(Order.status != "Cancelled")
        .all()
    )
    for oi in order_items:
        cat_name = oi.product.category.name if (oi.product and oi.product.category) else "Other"
        cat_breakdown[cat_name] += float(oi.line_total)

    return render_template(
        "admin/sales.html",
        sales=metrics,
        top_products=top_rows,
        category_breakdown=dict(cat_breakdown),
    )


@admin_bp.route("/sales/export.csv")
@role_required("admin")
def export_sales_csv():
    orders = Order.query.order_by(Order.id.desc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Order Number", "Date", "Channel", "Customer/Dealer", "Status", "Subtotal", "Tax", "Total"])
    for o in orders:
        writer.writerow(
            [
                o.order_number,
                o.created_at.strftime("%Y-%m-%d %H:%M"),
                o.order_type.title(),
                o.user.full_name if o.user else "",
                o.status,
                f"{float(o.subtotal):.2f}",
                f"{float(o.tax_amount):.2f}",
                f"{float(o.total_amount):.2f}",
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=apple_brand_spices_sales_report.csv"},
    )


# ---------------------------------------------------------------------------
# WHOLESALE DEALER MANAGEMENT (Dealer ID = Mobile Number)
# ---------------------------------------------------------------------------
@admin_bp.route("/dealers")
@role_required("admin")
def dealers():
    all_dealers = WholesaleDealer.query.order_by(WholesaleDealer.id.desc()).all()
    dealer_stats = {}
    for d in all_dealers:
        orders = Order.query.filter_by(user_id=d.user_id).filter(Order.status != "Cancelled").all()
        dealer_stats[d.id] = {
            "order_count": len(orders),
            "total_purchases": sum(float(o.total_amount) for o in orders),
        }
    return render_template(
        "admin/dealers.html",
        dealers=all_dealers,
        dealer_stats=dealer_stats,
    )


@admin_bp.route("/dealers/create", methods=["POST"])
@role_required("admin")
def create_dealer():
    dealer_name = (request.form.get("dealer_name") or "").strip()
    mobile_number = normalize_phone(request.form.get("mobile_number") or "")
    business_name = (request.form.get("business_name") or "").strip()
    business_address = (request.form.get("business_address") or "").strip()
    password = request.form.get("password") or ""

    if not dealer_name or not business_name or not business_address or not is_valid_phone(mobile_number):
        flash("Please provide valid dealer name, 10-15 digit mobile number, business name, and address.", "danger")
        return redirect(url_for("admin.dealers"))

    if len(password) < 6:
        flash("Assigned password must be at least 6 characters.", "danger")
        return redirect(url_for("admin.dealers"))

    if (
        User.query.filter_by(phone=mobile_number).first()
        or WholesaleDealer.query.filter_by(dealer_id=mobile_number).first()
        or AdminUser.query.filter_by(admin_id=mobile_number).first()
    ):
        flash("That mobile number is already registered to another account.", "warning")
        return redirect(url_for("admin.dealers"))

    dealer_code = mobile_number
    user = User(
        role="wholesale",
        full_name=dealer_name,
        phone=mobile_number,
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    admin_id = current_user.admin_profile.id if current_user.admin_profile else None
    dealer = WholesaleDealer(
        user_id=user.id,
        dealer_id=dealer_code,
        dealer_name=dealer_name,
        mobile_number=mobile_number,
        business_name=business_name,
        business_address=business_address,
        is_active=True,
        created_by=admin_id,
    )
    db.session.add(dealer)
    db.session.commit()
    flash(
        f"Wholesale dealer account created! Wholesale Dealer ID (Mobile): {dealer_code}",
        "success",
    )
    return redirect(url_for("admin.dealers"))


@admin_bp.route("/dealers/edit/<int:dealer_pk>", methods=["POST"])
@role_required("admin")
def edit_dealer(dealer_pk: int):
    dealer = db.session.get(WholesaleDealer, dealer_pk)
    if not dealer:
        flash("Dealer not found.", "danger")
        return redirect(url_for("admin.dealers"))

    dealer_name = (request.form.get("dealer_name") or "").strip()
    mobile_number = normalize_phone(request.form.get("mobile_number") or "")
    business_name = (request.form.get("business_name") or "").strip()
    business_address = (request.form.get("business_address") or "").strip()
    new_password = request.form.get("password") or ""

    if not dealer_name or not business_name or not business_address or not is_valid_phone(mobile_number):
        flash("All dealer profile fields must be valid.", "danger")
        return redirect(url_for("admin.dealers"))

    conflict = User.query.filter(User.phone == mobile_number, User.id != dealer.user_id).first()
    dealer_conflict = WholesaleDealer.query.filter(
        WholesaleDealer.dealer_id == mobile_number, WholesaleDealer.id != dealer.id
    ).first()
    admin_conflict = AdminUser.query.filter_by(admin_id=mobile_number).first()
    if conflict or dealer_conflict or admin_conflict:
        flash("Mobile number already belongs to another account.", "warning")
        return redirect(url_for("admin.dealers"))

    dealer.dealer_id = mobile_number
    dealer.dealer_name = dealer_name
    dealer.mobile_number = mobile_number
    dealer.business_name = business_name
    dealer.business_address = business_address
    dealer.user.full_name = dealer_name
    dealer.user.phone = mobile_number
    if new_password:
        if len(new_password) < 6:
            flash("New password must be at least 6 characters.", "danger")
            return redirect(url_for("admin.dealers"))
        dealer.user.set_password(new_password)

    db.session.commit()
    flash(f"Dealer {dealer.dealer_id} updated.", "success")
    return redirect(url_for("admin.dealers"))


@admin_bp.route("/dealers/toggle/<int:dealer_pk>", methods=["POST"])
@role_required("admin")
def toggle_dealer(dealer_pk: int):
    dealer = db.session.get(WholesaleDealer, dealer_pk)
    if dealer:
        dealer.is_active = not dealer.is_active
        dealer.user.is_active = dealer.is_active
        db.session.commit()
        flash(
            f"Dealer {dealer.dealer_id} {'activated' if dealer.is_active else 'disabled'}.",
            "info",
        )
    return redirect(url_for("admin.dealers"))


@admin_bp.route("/dealers/<int:dealer_pk>")
@role_required("admin")
def dealer_detail(dealer_pk: int):
    dealer = db.session.get(WholesaleDealer, dealer_pk)
    if not dealer:
        flash("Dealer not found.", "danger")
        return redirect(url_for("admin.dealers"))
    orders = Order.query.filter_by(user_id=dealer.user_id).order_by(Order.id.desc()).all()
    total_purchases = sum(float(o.total_amount) for o in orders if o.status != "Cancelled")
    return render_template(
        "admin/dealer_detail.html",
        dealer=dealer,
        orders=orders,
        total_purchases=total_purchases,
    )


# ---------------------------------------------------------------------------
# CUSTOMER MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/customers")
@role_required("admin")
def customers():
    custs = User.query.filter_by(role="customer").order_by(User.id.desc()).all()
    cust_stats = {}
    for c in custs:
        orders = Order.query.filter_by(user_id=c.id).filter(Order.status != "Cancelled").all()
        cust_stats[c.id] = {
            "order_count": len(orders),
            "total_spent": sum(float(o.total_amount) for o in orders),
        }
    return render_template("admin/customers.html", customers=custs, cust_stats=cust_stats)


@admin_bp.route("/customers/<int:user_id>")
@role_required("admin")
def customer_detail(user_id: int):
    customer = User.query.filter_by(id=user_id, role="customer").first_or_404()
    orders = Order.query.filter_by(user_id=customer.id).order_by(Order.id.desc()).all()
    addresses = CustomerAddress.query.filter_by(user_id=customer.id).all()
    total_spent = sum(float(o.total_amount) for o in orders if o.status != "Cancelled")
    return render_template(
        "admin/customer_detail.html",
        customer=customer,
        orders=orders,
        addresses=addresses,
        total_spent=total_spent,
    )


@admin_bp.route("/customers/toggle/<int:user_id>", methods=["POST"])
@role_required("admin")
def toggle_customer(user_id: int):
    customer = User.query.filter_by(id=user_id, role="customer").first_or_404()
    customer.is_active = not customer.is_active
    db.session.commit()
    flash(
        f"Customer {customer.full_name} {'activated' if customer.is_active else 'blocked'}.",
        "info",
    )
    return redirect(request.referrer or url_for("admin.customers"))


# ---------------------------------------------------------------------------
# ADMIN PASSWORD MANAGEMENT
# ---------------------------------------------------------------------------
@admin_bp.route("/change-password", methods=["GET", "POST"])
@role_required("admin")
def change_password():
    if request.method == "POST":
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if not current_user.check_password(current_pw):
            flash("Current password is incorrect.", "danger")
            return render_template("admin/change_password.html"), 400
        if len(new_pw) < 6:
            flash("New password must be at least 6 characters long.", "danger")
            return render_template("admin/change_password.html"), 400
        if new_pw != confirm_pw:
            flash("New password and confirmation do not match.", "danger")
            return render_template("admin/change_password.html"), 400

        current_user.set_password(new_pw)
        db.session.commit()
        flash("Administrator password updated successfully.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/change_password.html")


# ---------------------------------------------------------------------------
# COMPANY CONTACT SETTINGS (Single Source of Truth)
# ---------------------------------------------------------------------------
@admin_bp.route("/company-settings", methods=["GET", "POST"])
@role_required("admin")
def company_settings():
    setting = CompanySetting.query.first()
    if not setting:
        setting = CompanySetting(
            company_name=current_app.config["COMPANY_NAME"],
            phone=current_app.config["COMPANY_PHONE"],
            email=current_app.config["COMPANY_EMAIL"],
            address=current_app.config["COMPANY_ADDRESS"],
        )
        db.session.add(setting)
        db.session.commit()

    if request.method == "POST":
        phone = (request.form.get("phone") or "").strip()
        email = (request.form.get("email") or "").strip()
        address = (request.form.get("address") or "").strip()

        if not phone or not email or not address:
            flash("Phone number, email address, and company address are all required.", "danger")
            return render_template("admin/company_settings.html", setting=setting), 400
        if "@" not in email or "." not in email:
            flash("Please enter a valid company email address.", "danger")
            return render_template("admin/company_settings.html", setting=setting), 400

        setting.phone = phone
        setting.email = email
        setting.address = address
        setting.updated_at = _utc_now()
        db.session.commit()
        flash("Company contact details updated across website pages and invoices.", "success")
        return redirect(url_for("admin.company_settings"))

    return render_template("admin/company_settings.html", setting=setting)
