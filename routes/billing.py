import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from flask import Blueprint, current_app, jsonify, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_
from database.db import db
from models.order import Invoice, Payment
from models.product import Product
from utils.pdf_generator import generate_invoice_pdf
from utils.security import role_required

billing_bp = Blueprint("billing", __name__)


@billing_bp.route("/admin/billing")
@role_required("admin")
def billing_page():
    history = (
        Invoice.query.filter(Invoice.billing_source.in_(["order", "admin_pos"]))
        .order_by(Invoice.id.desc())
        .limit(100)
        .all()
    )
    default_tax = current_app.config.get("DEFAULT_TAX_RATE", 0.0)
    return render_template(
        "admin/billing.html",
        invoices=history,
        default_tax=default_tax,
    )


@billing_bp.route("/api/billing/search", methods=["GET"])
@role_required("admin", "wholesale")
def search_billing_products():
    """Search products dynamically by Product ID or Product Name."""
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"ok": True, "products": []})

    pat = f"%{q}%"
    matches = (
        Product.query.filter(
            or_(
                Product.product_code.ilike(pat),
                Product.name.ilike(pat),
            )
        )
        .order_by(Product.id.asc())
        .limit(15)
        .all()
    )

    is_admin = current_user.role == "admin"
    results = []
    for prod in matches:
        entry = {
            "id": prod.id,
            "product_code": prod.product_code,
            "name": prod.name,
            "image_path": url_for("static", filename=prod.image_path),
            "stock": int(prod.stock),
            "is_available": bool(prod.is_available),
            "category_name": prod.category.name if prod.category else "",
            "mrp": float(Decimal(prod.mrp)),
            "default_price": float(Decimal(prod.retail_price if is_admin else prod.wholesale_price)),
        }
        if is_admin:
            entry["retail_price"] = float(Decimal(prod.retail_price))
            entry["wholesale_price"] = float(Decimal(prod.wholesale_price))
        else:
            entry["wholesale_price"] = float(Decimal(prod.wholesale_price))
        results.append(entry)

    return jsonify({"ok": True, "products": results})


@billing_bp.route("/api/billing/lookup/<product_code>", methods=["GET"])
@role_required("admin", "wholesale")
def lookup_product_by_code(product_code: str):
    code = (product_code or "").strip().upper()
    if not code:
        return jsonify({"ok": False, "error": "Enter a Product ID."}), 400

    product = Product.query.filter(db.func.upper(Product.product_code) == code).first()
    if not product:
        return jsonify({"ok": False, "error": f"No product found with ID '{code}'."}), 404

    is_admin = current_user.role == "admin"
    data = {
        "id": product.id,
        "product_code": product.product_code,
        "name": product.name,
        "image_path": url_for("static", filename=product.image_path),
        "stock": int(product.stock),
        "is_available": bool(product.is_available),
        "category_name": product.category.name if product.category else "",
        "mrp": float(Decimal(product.mrp)),
        "default_price": float(Decimal(product.retail_price if is_admin else product.wholesale_price)),
        "wholesale_price": float(Decimal(product.wholesale_price)),
    }
    if is_admin:
        data["retail_price"] = float(Decimal(product.retail_price))
    return jsonify({"ok": True, "product": data})


def _create_pos_invoice(billing_source: str, deduct_stock: bool):
    data = request.get_json(silent=True) or {}
    customer_name = (data.get("customer_name") or "").strip()
    customer_phone = (data.get("customer_phone") or "").strip()
    pricing_mode = (data.get("pricing_mode") or ("wholesale" if billing_source == "wholesale_pos" else "retail")).strip()
    payment_status = (data.get("payment_status") or "Paid").strip()
    raw_items = data.get("items") or []

    if not customer_name or not customer_phone:
        return jsonify({"ok": False, "error": "Customer name and phone number are required."}), 400
    if not raw_items:
        return jsonify({"ok": False, "error": "Add at least one product to the bill."}), 400
    if pricing_mode not in ("retail", "wholesale"):
        pricing_mode = "retail"
    if payment_status not in ("Paid", "Pending", "Partial"):
        payment_status = "Paid"

    try:
        discount = max(Decimal("0.00"), Decimal(str(data.get("discount", 0))))
        tax_rate = max(Decimal("0.00"), Decimal(str(data.get("tax_rate", 0))))
    except Exception:
        return jsonify({"ok": False, "error": "Invalid discount or tax value."}), 400

    subtotal = Decimal("0.00")
    invoice_items = []
    products_to_deduct = []
    qty_by_product_id: dict[int, int] = {}

    for entry in raw_items:
        code = (entry.get("product_code") or "").strip().upper()
        try:
            qty = int(entry.get("quantity", 0))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": f"Invalid quantity for {code}."}), 400
        if not code or qty <= 0:
            return jsonify({"ok": False, "error": "Each billed item must have a valid Product ID and positive quantity."}), 400

        product = Product.query.filter(db.func.upper(Product.product_code) == code).first()
        if not product:
            return jsonify({"ok": False, "error": f"Product ID '{code}' not found in database."}), 404

        if deduct_stock:
            total_requested = qty_by_product_id.get(product.id, 0) + qty
            if total_requested > product.stock:
                return jsonify(
                    {"ok": False, "error": f"Insufficient stock for {product.product_code} ({product.name}). Available: {product.stock}."}
                ), 400
            qty_by_product_id[product.id] = total_requested
            products_to_deduct.append((product, qty))

        # Allow bill-specific unit price override WITHOUT altering database Product prices
        raw_override = entry.get("unit_price")
        if raw_override is not None and str(raw_override).strip() != "":
            try:
                unit_price = Decimal(str(raw_override)).quantize(Decimal("0.01"))
            except Exception:
                return jsonify({"ok": False, "error": f"Invalid unit price for {code}."}), 400
            if unit_price <= 0:
                return jsonify({"ok": False, "error": f"Unit price for {code} must be greater than zero."}), 400
        else:
            unit_price = (
                Decimal(product.wholesale_price)
                if pricing_mode == "wholesale"
                else Decimal(product.retail_price)
            )

        line_sub = (unit_price * qty).quantize(Decimal("0.01"))
        subtotal += line_sub
        invoice_items.append(
            {
                "product_code": product.product_code,
                "product_name": product.name,
                "quantity": qty,
                "unit_price": float(unit_price),
                "subtotal": float(line_sub),
            }
        )

    if discount > subtotal:
        discount = subtotal

    taxable_amount = subtotal - discount
    tax_amount = (taxable_amount * (tax_rate / Decimal("100"))).quantize(Decimal("0.01"))
    grand_total = (taxable_amount + tax_amount).quantize(Decimal("0.01"))

    if deduct_stock:
        for product, qty in products_to_deduct:
            product.stock -= qty

    admin_profile_id = current_user.admin_profile.id if (current_user.role == "admin" and current_user.admin_profile) else None
    invoice = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        order_id=None,
        billing_source=billing_source,
        customer_name=customer_name,
        customer_phone=customer_phone,
        items_json=json.dumps(invoice_items),
        subtotal=subtotal,
        discount=discount,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        grand_total=grand_total,
        payment_status=payment_status,
        created_by_admin_id=admin_profile_id,
        created_by_user_id=current_user.id,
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
        order_id=None,
        invoice_id=invoice.id,
        payment_method="Wholesale Counter" if billing_source == "wholesale_pos" else "Counter / Direct",
        payment_status="Completed" if payment_status == "Paid" else "Pending",
        amount=grand_total,
        transaction_reference=f"POS-{invoice.invoice_number}",
        paid_at=datetime.now(timezone.utc).replace(tzinfo=None) if payment_status == "Paid" else None,
    )
    db.session.add(payment)
    db.session.commit()

    return jsonify(
        {
            "ok": True,
            "invoice": {
                "invoice_number": invoice.invoice_number,
                "customer_name": invoice.customer_name,
                "customer_phone": invoice.customer_phone,
                "subtotal": float(invoice.subtotal),
                "discount": float(invoice.discount),
                "tax_rate": float(invoice.tax_rate),
                "tax_amount": float(invoice.tax_amount),
                "grand_total": float(invoice.grand_total),
                "payment_status": invoice.payment_status,
                "created_at": invoice.created_at.strftime("%d %b %Y, %I:%M %p"),
                "pdf_url": url_for("orders.download_invoice_pdf", invoice_number=invoice.invoice_number),
                "view_url": url_for("orders.view_invoice_html", invoice_number=invoice.invoice_number),
                "items": invoice_items,
            },
        }
    )


@billing_bp.route("/api/billing/generate", methods=["POST"])
@role_required("admin")
def generate_bill():
    return _create_pos_invoice(billing_source="admin_pos", deduct_stock=True)


@billing_bp.route("/api/wholesale/billing/generate", methods=["POST"])
@role_required("wholesale")
def generate_wholesale_bill():
    return _create_pos_invoice(billing_source="wholesale_pos", deduct_stock=False)
