import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from database.db import db
from models.order import Cart, CartItem, Invoice, Order, OrderItem, Payment
from models.product import Product
from models.user import CustomerAddress
from utils.pdf_generator import generate_invoice_pdf
from utils.security import add_to_pending_cart, get_company_profile, get_or_create_cart, role_required

orders_bp = Blueprint("orders", __name__)


def _build_cart_summary(cart: Cart | None, role: str) -> dict:
    if not cart or not cart.items:
        return {
            "items": [],
            "subtotal": 0.0,
            "tax_rate": current_app.config.get("DEFAULT_TAX_RATE", 0.0),
            "tax_amount": 0.0,
            "grand_total": 0.0,
            "total_units": 0,
            "has_issues": False,
        }

    items_data = []
    subtotal = 0.0
    total_units = 0
    has_issues = False

    for ci in cart.items:
        prod = ci.product
        if not prod:
            continue
        unit_price = prod.price_for_role(role)
        line_total = round(unit_price * ci.quantity, 2)
        subtotal += line_total
        total_units += ci.quantity

        issue = None
        if not prod.is_available or prod.stock <= 0:
            issue = "Currently out of stock"
            has_issues = True
        elif ci.quantity > prod.stock:
            issue = f"Only {prod.stock} units available in stock"
            has_issues = True
        elif role == "wholesale" and ci.quantity < prod.min_wholesale_qty:
            issue = f"Minimum wholesale order quantity is {prod.min_wholesale_qty}"
            has_issues = True

        items_data.append(
            {
                "item_id": ci.id,
                "product_id": prod.id,
                "product_code": prod.product_code,
                "name": prod.name,
                "image_path": prod.image_path,
                "unit_price": unit_price,
                "quantity": ci.quantity,
                "stock": prod.stock,
                "min_wholesale_qty": prod.min_wholesale_qty if role == "wholesale" else 1,
                "line_total": line_total,
                "issue": issue,
            }
        )

    subtotal = round(subtotal, 2)
    tax_rate = float(current_app.config.get("DEFAULT_TAX_RATE", 0.0))
    tax_amount = round(subtotal * (tax_rate / 100.0), 2)
    grand_total = round(subtotal + tax_amount, 2)

    return {
        "items": items_data,
        "subtotal": subtotal,
        "tax_rate": tax_rate,
        "tax_amount": tax_amount,
        "grand_total": grand_total,
        "total_units": total_units,
        "has_issues": has_issues,
    }


@orders_bp.route("/cart/add", methods=["POST"])
def add_to_cart():
    is_json = request.is_json
    data = request.get_json(silent=True) or request.form
    try:
        product_id = int(data.get("product_id"))
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        if is_json:
            return jsonify({"ok": False, "error": "Invalid product or quantity."}), 400
        flash("Invalid product or quantity.", "danger")
        return redirect(url_for("products.catalogue"))

    product = db.session.get(Product, product_id)
    if not product or not product.is_available or product.stock <= 0:
        msg = "This product is currently unavailable or out of stock."
        if is_json:
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "warning")
        return redirect(request.referrer or url_for("products.catalogue"))

    # If visitor is not logged in -> preserve cart selection and redirect to single login page
    if not current_user.is_authenticated:
        add_to_pending_cart(product.id, max(1, quantity))
        login_url = url_for("auth.login", next=url_for("orders.view_cart"))
        if is_json:
            return jsonify(
                {
                    "ok": False,
                    "requires_login": True,
                    "redirect_url": login_url,
                    "message": "Please sign in to add items to your cart. Your selection has been saved.",
                }
            ), 401
        flash("Please sign in to continue. Your selected item will remain in your cart.", "info")
        return redirect(login_url)

    if current_user.role == "admin":
        msg = "Administrator accounts cannot place cart orders. Use the Admin Billing module instead."
        if is_json:
            return jsonify({"ok": False, "error": msg}), 403
        flash(msg, "warning")
        return redirect(request.referrer or url_for("admin.dashboard"))

    if current_user.role == "wholesale":
        if quantity < product.min_wholesale_qty:
            msg = f"Wholesale minimum order quantity for {product.name} is {product.min_wholesale_qty} units."
            if is_json:
                return jsonify({"ok": False, "error": msg}), 400
            flash(msg, "warning")
            return redirect(request.referrer or url_for("wholesale.dashboard"))

    if quantity < 1:
        quantity = 1

    cart = get_or_create_cart(current_user)
    existing = CartItem.query.filter_by(cart_id=cart.id, product_id=product.id).first()
    new_qty = (existing.quantity + quantity) if existing else quantity

    if new_qty > product.stock:
        msg = f"Only {product.stock} units available in stock for {product.name}."
        if is_json:
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "warning")
        return redirect(request.referrer or url_for("orders.view_cart"))

    if existing:
        existing.quantity = new_qty
    else:
        db.session.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=new_qty))
    db.session.commit()

    cart_count = sum(i.quantity for i in cart.items)
    if is_json:
        return jsonify(
            {
                "ok": True,
                "message": f"Added {product.name} to your cart.",
                "cart_count": cart_count,
            }
        )
    flash(f"Added {product.name} to your cart.", "success")
    return redirect(request.referrer or url_for("orders.view_cart"))


@orders_bp.route("/cart", methods=["GET"])
@role_required("customer", "wholesale")
def view_cart():
    cart = get_or_create_cart(current_user)
    summary = _build_cart_summary(cart, current_user.role)
    addresses = (
        CustomerAddress.query.filter_by(user_id=current_user.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id.desc())
        .all()
    )
    dealer_profile = current_user.dealer_profile if current_user.role == "wholesale" else None
    return render_template(
        "cart.html",
        cart_summary=summary,
        addresses=addresses,
        dealer_profile=dealer_profile,
        role=current_user.role,
    )


@orders_bp.route("/cart/update", methods=["POST"])
@role_required("customer", "wholesale")
def update_cart_item():
    is_json = request.is_json
    data = request.get_json(silent=True) or request.form
    try:
        item_id = int(data.get("item_id"))
        quantity = int(data.get("quantity"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid quantity."}), 400

    cart = get_or_create_cart(current_user)
    item = CartItem.query.filter_by(id=item_id, cart_id=cart.id).first()
    if not item:
        return jsonify({"ok": False, "error": "Cart item not found."}), 404

    if quantity <= 0:
        db.session.delete(item)
        db.session.commit()
    else:
        product = item.product
        if current_user.role == "wholesale" and quantity < product.min_wholesale_qty:
            msg = f"Minimum wholesale quantity is {product.min_wholesale_qty} units."
            if is_json:
                return jsonify({"ok": False, "error": msg}), 400
            flash(msg, "warning")
            return redirect(url_for("orders.view_cart"))

        if quantity > product.stock:
            msg = f"Only {product.stock} units available in stock."
            if is_json:
                return jsonify({"ok": False, "error": msg}), 400
            flash(msg, "warning")
            return redirect(url_for("orders.view_cart"))

        item.quantity = quantity
        db.session.commit()

    summary = _build_cart_summary(cart, current_user.role)
    if is_json:
        return jsonify({"ok": True, "cart_summary": summary})
    return redirect(url_for("orders.view_cart"))


@orders_bp.route("/cart/remove/<int:item_id>", methods=["POST"])
@role_required("customer", "wholesale")
def remove_cart_item(item_id: int):
    cart = get_or_create_cart(current_user)
    item = CartItem.query.filter_by(id=item_id, cart_id=cart.id).first()
    if item:
        db.session.delete(item)
        db.session.commit()
        flash("Item removed from cart.", "info")
    if request.is_json:
        return jsonify({"ok": True, "cart_summary": _build_cart_summary(cart, current_user.role)})
    return redirect(url_for("orders.view_cart"))


@orders_bp.route("/orders/place", methods=["POST"])
@role_required("customer", "wholesale")
def place_order():
    cart = get_or_create_cart(current_user)
    if not cart or not cart.items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("orders.view_cart"))

    address_id = request.form.get("address_id", type=int)
    payment_method = (request.form.get("payment_method") or "COD").strip()
    notes = (request.form.get("notes") or "").strip()

    if payment_method not in ("COD",):
        payment_method = "COD"

    shipping_snapshot = {}
    selected_address = None

    if address_id:
        selected_address = CustomerAddress.query.filter_by(
            id=address_id, user_id=current_user.id
        ).first()

    if current_user.role == "customer":
        if not selected_address:
            # Allow inline address creation during checkout if user has no saved address yet
            required_fields = [
                "recipient_name",
                "mobile_number",
                "house_number",
                "street_name",
                "area",
                "city",
                "state",
                "pin_code",
            ]
            if all((request.form.get(f) or "").strip() for f in required_fields):
                selected_address = CustomerAddress(
                    user_id=current_user.id,
                    recipient_name=request.form.get("recipient_name").strip(),
                    mobile_number=request.form.get("mobile_number").strip(),
                    house_number=request.form.get("house_number").strip(),
                    street_name=request.form.get("street_name").strip(),
                    area=request.form.get("area").strip(),
                    city=request.form.get("city").strip(),
                    state=request.form.get("state").strip(),
                    pin_code=request.form.get("pin_code").strip(),
                    delivery_instructions=(request.form.get("delivery_instructions") or "").strip(),
                    is_default=True,
                )
                db.session.add(selected_address)
                db.session.flush()
            else:
                flash("Please select or enter a complete delivery address before placing your order.", "danger")
                return redirect(url_for("orders.view_cart"))
        shipping_snapshot = selected_address.to_dict()
        customer_name = selected_address.recipient_name
        customer_phone = selected_address.mobile_number
    else:
        # Wholesale dealer: use selected address or fall back to dealer's registered business address
        dealer = current_user.dealer_profile
        if selected_address:
            shipping_snapshot = selected_address.to_dict()
            customer_name = f"{dealer.business_name} ({selected_address.recipient_name})"
            customer_phone = selected_address.mobile_number
        elif dealer:
            shipping_snapshot = {
                "recipient_name": dealer.dealer_name,
                "business_name": dealer.business_name,
                "mobile_number": dealer.mobile_number,
                "formatted_address": dealer.business_address,
            }
            customer_name = f"{dealer.business_name} ({dealer.dealer_name})"
            customer_phone = dealer.mobile_number
        else:
            flash("Dealer profile incomplete.", "danger")
            return redirect(url_for("orders.view_cart"))

    # Validate stock & MOQ and compute totals
    subtotal = Decimal("0.00")
    validated_lines = []
    for ci in cart.items:
        prod = db.session.get(Product, ci.product_id)
        if not prod or not prod.is_available:
            flash(f"Product {ci.product_id} is no longer available.", "danger")
            return redirect(url_for("orders.view_cart"))
        if ci.quantity > prod.stock:
            flash(f"Insufficient stock for {prod.name} (Available: {prod.stock}).", "danger")
            return redirect(url_for("orders.view_cart"))
        if current_user.role == "wholesale" and ci.quantity < prod.min_wholesale_qty:
            flash(
                f"{prod.name} requires a minimum wholesale order of {prod.min_wholesale_qty} units.",
                "danger",
            )
            return redirect(url_for("orders.view_cart"))

        unit_price = (
            Decimal(prod.wholesale_price)
            if current_user.role == "wholesale"
            else Decimal(prod.retail_price)
        )
        line_total = (unit_price * ci.quantity).quantize(Decimal("0.01"))
        subtotal += line_total
        validated_lines.append((prod, ci.quantity, unit_price, line_total))

    tax_rate = Decimal(str(current_app.config.get("DEFAULT_TAX_RATE", 0.0)))
    tax_amount = (subtotal * (tax_rate / Decimal("100"))).quantize(Decimal("0.01"))
    total_amount = (subtotal + tax_amount).quantize(Decimal("0.01"))

    order = Order(
        order_number=Order.generate_order_number(),
        user_id=current_user.id,
        order_type="wholesale" if current_user.role == "wholesale" else "retail",
        address_id=selected_address.id if selected_address else None,
        shipping_snapshot=json.dumps(shipping_snapshot),
        subtotal=subtotal,
        discount_amount=Decimal("0.00"),
        tax_amount=tax_amount,
        total_amount=total_amount,
        status="Pending",
        notes=notes,
    )
    db.session.add(order)
    db.session.flush()

    invoice_items = []
    for prod, qty, unit_price, line_total in validated_lines:
        prod.stock -= qty
        db.session.add(
            OrderItem(
                order_id=order.id,
                product_id=prod.id,
                product_code=prod.product_code,
                product_name=prod.name,
                quantity=qty,
                unit_price=unit_price,
                line_total=line_total,
            )
        )
        invoice_items.append(
            {
                "product_code": prod.product_code,
                "product_name": prod.name,
                "quantity": qty,
                "unit_price": float(unit_price),
                "subtotal": float(line_total),
            }
        )

    invoice = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        order_id=order.id,
        billing_source="order",
        customer_name=customer_name,
        customer_phone=customer_phone,
        items_json=json.dumps(invoice_items),
        subtotal=subtotal,
        discount=Decimal("0.00"),
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        grand_total=total_amount,
        payment_status="COD Pending",
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.session.add(invoice)
    db.session.flush()

    pdf_path = generate_invoice_pdf(
        invoice,
        current_app.config,
        os.path.join(current_app.root_path, "static"),
        current_app.config["INVOICE_FOLDER"],
    )
    invoice.pdf_path = pdf_path

    payment = Payment(
        order_id=order.id,
        invoice_id=invoice.id,
        payment_method=payment_method,
        payment_status="Pending",
        amount=total_amount,
        transaction_reference=f"COD-{order.order_number}",
    )
    db.session.add(payment)

    # Clear user's cart
    for ci in list(cart.items):
        db.session.delete(ci)

    db.session.commit()
    flash(f"Order {order.order_number} placed successfully!", "success")
    return redirect(url_for("orders.order_confirmation", order_number=order.order_number))


@orders_bp.route("/orders/confirmation/<order_number>")
@role_required("customer", "wholesale")
def order_confirmation(order_number: str):
    order = Order.query.filter_by(order_number=order_number, user_id=current_user.id).first_or_404()
    shipping = json.loads(order.shipping_snapshot or "{}")
    return render_template(
        "order_confirmation.html",
        order=order,
        shipping=shipping,
        invoice=order.invoice,
    )


@orders_bp.route("/invoices/<invoice_number>/pdf")
@login_required
def download_invoice_pdf(invoice_number: str):
    invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()

    # Enforce strict ownership unless Admin
    if current_user.role != "admin":
        owns_order = bool(invoice.order and invoice.order.user_id == current_user.id)
        owns_pos = bool(invoice.created_by_user_id and invoice.created_by_user_id == current_user.id)
        if not owns_order and not owns_pos:
            abort(403)

    company = get_company_profile()
    settings_updated = company.get("updated_at")
    needs_regen = not invoice.pdf_path or not os.path.exists(invoice.pdf_path)
    if not needs_regen and settings_updated:
        pdf_mtime = datetime.fromtimestamp(os.path.getmtime(invoice.pdf_path), tz=timezone.utc).replace(tzinfo=None)
        if settings_updated > pdf_mtime:
            needs_regen = True

    if needs_regen:
        invoice.pdf_path = generate_invoice_pdf(
            invoice,
            current_app.config,
            os.path.join(current_app.root_path, "static"),
            current_app.config["INVOICE_FOLDER"],
        )
        db.session.commit()

    return send_file(
        invoice.pdf_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{invoice.invoice_number}.pdf",
    )


@orders_bp.route("/invoices/<invoice_number>/view")
@login_required
def view_invoice_html(invoice_number: str):
    invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
    if current_user.role != "admin":
        owns_order = bool(invoice.order and invoice.order.user_id == current_user.id)
        owns_pos = bool(invoice.created_by_user_id and invoice.created_by_user_id == current_user.id)
        if not owns_order and not owns_pos:
            abort(403)

    items = json.loads(invoice.items_json or "[]")
    return render_template("invoice_print.html", invoice=invoice, items=items)
