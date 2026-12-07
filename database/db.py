import os
from decimal import Decimal
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """Enable foreign key constraints on SQLite connections."""
    module_name = type(dbapi_connection).__module__
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _ensure_mrp_columns():
    """Safely add mrp_value / mrp / created_by_user_id columns on existing SQLite DB."""
    insp = inspect(db.engine)
    if insp.has_table("categories"):
        cat_cols = {c["name"] for c in insp.get_columns("categories")}
        if "mrp_value" not in cat_cols:
            db.session.execute(text("ALTER TABLE categories ADD COLUMN mrp_value NUMERIC(10, 2) NOT NULL DEFAULT 0.00"))
    if insp.has_table("products"):
        prod_cols = {c["name"] for c in insp.get_columns("products")}
        if "mrp" not in prod_cols:
            db.session.execute(text("ALTER TABLE products ADD COLUMN mrp NUMERIC(10, 2) NOT NULL DEFAULT 0.00"))
    if insp.has_table("invoices"):
        inv_cols = {c["name"] for c in insp.get_columns("invoices")}
        if "created_by_user_id" not in inv_cols:
            db.session.execute(text("ALTER TABLE invoices ADD COLUMN created_by_user_id INTEGER REFERENCES users(id)"))
    db.session.commit()


def init_db(app):
    """Initialize directories, create database tables, and seed initial data."""
    os.makedirs(os.path.join(app.root_path, "database"), exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["SEEDED_IMAGE_FOLDER"], exist_ok=True)
    os.makedirs(app.config["INVOICE_FOLDER"], exist_ok=True)

    import models  # noqa: F401
    from utils.image_utils import ensure_company_assets

    ensure_company_assets(os.path.join(app.root_path, "static"))

    with app.app_context():
        db.create_all()
        _ensure_mrp_columns()
        seed_initial_data(app)
        _sanitize_raw_spice_records(app)
        _ensure_company_settings(app)


def seed_initial_data(app):
    """Seed initial 3 admin accounts, 2 dynamic MRP categories (₹6 & ₹12), and 30 raw spice products."""
    from models.user import AdminUser, User
    from models.product import Category, Product, slugify
    from utils.image_utils import generate_product_placeholder

    # 1. Seed 3 Administrator Accounts if none exist (or migrate ADM-101 -> 9787727149)
    if AdminUser.query.count() == 0:
        initial_admins = [
            {
                "admin_id": os.environ.get("ADMIN_1_ID", "9787727149"),
                "full_name": "Primary Administrator",
                "department": "Executive Operations",
                "email": "admin@applebrandspices.com",
                "password": os.environ.get("ADMIN_1_PASS", "Apple@123"),
            },
            {
                "admin_id": os.environ.get("ADMIN_2_ID", "ADM-102"),
                "full_name": "Priya Deshmukh",
                "department": "Spice Grading & Inventory",
                "email": "priya.d@applebrandspices.com",
                "password": os.environ.get("ADMIN_2_PASS", "MeridianAdmin#102"),
            },
            {
                "admin_id": os.environ.get("ADMIN_3_ID", "ADM-103"),
                "full_name": "Vikram Kulkarni",
                "department": "Wholesale & Billing",
                "email": "vikram.k@applebrandspices.com",
                "password": os.environ.get("ADMIN_3_PASS", "MeridianAdmin#103"),
            },
        ]
        for adm in initial_admins:
            user = User(
                role="admin",
                full_name=adm["full_name"],
                email=adm["email"],
                is_active=True,
            )
            user.set_password(adm["password"])
            db.session.add(user)
            db.session.flush()

            admin_profile = AdminUser(
                user_id=user.id,
                admin_id=adm["admin_id"],
                department=adm["department"],
            )
            db.session.add(admin_profile)
        db.session.commit()
    else:
        # Ensure primary admin 9787727149 is configured if upgrading from ADM-101
        primary_admin = AdminUser.query.filter_by(admin_id="9787727149").first()
        if not primary_admin:
            old_primary = AdminUser.query.filter_by(admin_id="ADM-101").first()
            if old_primary:
                old_primary.admin_id = "9787727149"
                old_primary.user.email = "admin@applebrandspices.com"
                old_primary.user.set_password(os.environ.get("ADMIN_1_PASS", "Apple@123"))
                db.session.commit()

    # 2. Seed initial 2 MRP categories (₹6 MRP and ₹12 MRP) & 30 raw spice products on fresh setup
    if Category.query.count() == 0 and Product.query.count() == 0:
        initial_categories = [
            (
                "₹6 MRP Products",
                Decimal("6.00"),
                "Single-serve & retail convenience packs of freshly cleaned and packed raw spices priced at ₹6 MRP.",
            ),
            (
                "₹12 MRP Products",
                Decimal("12.00"),
                "Value-size kitchen & trade packs of premium graded raw spices and dry fruits priced at ₹12 MRP.",
            ),
        ]

        cat_map = {}
        for name, mrp_val, desc in initial_categories:
            cat = Category(
                name=name,
                slug=slugify(name),
                mrp_value=mrp_val,
                description=desc,
                is_active=True,
            )
            db.session.add(cat)
            db.session.flush()
            cat_map[name] = cat

        # 30 Authentic Raw Spice Products (15 in ₹6 MRP, 15 in ₹12 MRP -> 24 on Page 1 + 6 on Page 2)
        spice_seed = [
            # ₹6 MRP Products (15 items)
            ("₹6 MRP Products", "Black Pepper (Whole) Mini Pack", "Sun-dried bold Tellicherry black peppercorns, machine cleaned and hygienically sealed.", "6.00", "6.00", "4.50", 480, 25, True),
            ("₹6 MRP Products", "White Pepper (Whole) Pack", "Select graded white peppercorns with crisp aroma for soups and culinary seasoning.", "6.00", "6.00", "4.60", 320, 25, False),
            ("₹6 MRP Products", "Green Cardamom (Elakkai) Sachet", "Aromatic Idukki green cardamom pods hand-sorted for rich essential oil content.", "6.00", "6.00", "4.75", 410, 25, True),
            ("₹6 MRP Products", "Cumin Seeds (Seeragam) Pack", "Uniformly graded whole cumin seeds with earthy flavour for daily tempering.", "6.00", "6.00", "4.30", 560, 30, True),
            ("₹6 MRP Products", "Cinnamon Bark (Pattai) Pack", "Naturally dried aromatic cinnamon bark quills, split and cleaned for home cooking.", "6.00", "6.00", "4.40", 390, 25, False),
            ("₹6 MRP Products", "Cloves (Lavangam) Mini Pack", "Whole oil-rich clove buds carefully cleaned and moisture-sealed for freshness.", "6.00", "6.00", "4.65", 350, 25, False),
            ("₹6 MRP Products", "Coriander Seeds (Dhania) Pack", "Golden-brown whole coriander seeds roasted and sieved for bright citrus aroma.", "6.00", "6.00", "4.20", 620, 30, False),
            ("₹6 MRP Products", "Fennel Seeds (Saunf) Pack", "Sweet green fennel seeds ideal for spice blends, curries, and mouth fresheners.", "6.00", "6.00", "4.25", 500, 30, False),
            ("₹6 MRP Products", "Mustard Seeds (Small Rai) Pack", "High-oil black mustard seeds triple-cleaned for crisp popping in tempering.", "6.00", "6.00", "4.10", 680, 30, False),
            ("₹6 MRP Products", "Whole Turmeric Fingers (Manjal)", "Sun-cured whole Erode turmeric fingers selected for natural curcumin richness and aroma.", "6.00", "6.00", "4.20", 720, 30, True),
            ("₹6 MRP Products", "Whole Red Chillies (Guntur)", "Stemless sun-dried whole Guntur red chillies with vibrant natural colour and bold heat.", "6.00", "6.00", "4.30", 640, 30, False),
            ("₹6 MRP Products", "Star Anise (Chakri Phool) Pack", "Whole eight-pointed star anise pods packed for biryanis and masala blends.", "6.00", "6.00", "4.60", 290, 20, False),
            ("₹6 MRP Products", "Whole Bay Leaves (Tej Patta)", "Sun-cured aromatic bay leaves sorted free of stems and dust.", "6.00", "6.00", "4.15", 430, 25, False),
            ("₹6 MRP Products", "Fenugreek Seeds (Methi) Pack", "Golden fenugreek seeds cleaned and graded for pickles, curries, and tadka.", "6.00", "6.00", "4.15", 510, 30, False),
            ("₹6 MRP Products", "Dry Grapes (Raisins) Mini Pack", "Sweet sun-dried golden raisins cleaned for desserts and festive dishes.", "6.00", "6.00", "4.70", 380, 25, False),
            # ₹12 MRP Products (15 items)
            ("₹12 MRP Products", "Black Pepper Bold Grade Value Pack", "Double-size retail & kitchen pack of bold MG-1 black peppercorns.", "12.00", "12.00", "9.20", 410, 20, True),
            ("₹12 MRP Products", "White Pepper Gourmet Value Pack", "Select graded whole white pepper in moisture-barrier food-grade pouch.", "12.00", "12.00", "9.40", 275, 20, False),
            ("₹12 MRP Products", "Premium Green Cardamom Value Pack", "8mm bold green cardamom pods offering intense fragrance and oil richness.", "12.00", "12.00", "9.60", 310, 20, True),
            ("₹12 MRP Products", "Cumin Seeds (Seeragam) Value Pack", "Extra-bold machine-cleaned cumin seeds for commercial kitchens and homes.", "12.00", "12.00", "8.80", 490, 25, False),
            ("₹12 MRP Products", "Cinnamon Quills (Pattai) Value Pack", "Hand-rolled fragrant cinnamon quills sorted for uniform thickness and aroma.", "12.00", "12.00", "8.90", 330, 20, False),
            ("₹12 MRP Products", "Whole Cloves (Lavangam) Value Pack", "Hand-picked plump whole cloves rich in natural eugenol oil.", "12.00", "12.00", "9.30", 300, 20, False),
            ("₹12 MRP Products", "Whole Cashew Nuts (W320) Pack", "Crunchy Grade W320 whole white cashew kernels nitrogen-flushed for freshness.", "12.00", "12.00", "9.75", 340, 20, True),
            ("₹12 MRP Products", "Golden Dry Grapes (Raisins) Value Pack", "Plump seedless raisins naturally sun-dried for payasam, baking, and snacks.", "12.00", "12.00", "9.20", 360, 20, False),
            ("₹12 MRP Products", "Coriander Seeds Value Pack", "Aromatic whole coriander seeds cleaned and graded for daily kitchen and trade supply.", "12.00", "12.00", "8.50", 520, 25, False),
            ("₹12 MRP Products", "Green Fennel Seeds Value Pack", "Sweet Lucknowi-grade fennel seeds with vibrant natural green colour.", "12.00", "12.00", "8.60", 440, 25, False),
            ("₹12 MRP Products", "Black Mustard Seeds Value Pack", "Farm-sourced small mustard seeds cleaned via gravity separator.", "12.00", "12.00", "8.30", 590, 25, False),
            ("₹12 MRP Products", "Salem Whole Turmeric Bulbs Value Pack", "Whole dried Salem turmeric bulbs sorted for pure natural colour and fragrance.", "12.00", "12.00", "8.60", 610, 25, True),
            ("₹12 MRP Products", "Whole Kashmiri Red Chillies Value Pack", "Select whole Kashmiri red chillies valued for deep natural colour and mild warmth.", "12.00", "12.00", "8.80", 540, 25, False),
            ("₹12 MRP Products", "Whole Star Anise Value Pack", "Intact aromatic star anise pods sorted for whole spice retail display.", "12.00", "12.00", "9.20", 260, 20, False),
            ("₹12 MRP Products", "Fenugreek & Bay Leaf Combo Pack", "Dual kitchen pack of whole fenugreek seeds and sun-cured bay leaves.", "12.00", "12.00", "8.40", 380, 20, False),
        ]

        seeded_dir = app.config["SEEDED_IMAGE_FOLDER"]
        for idx, (cat_name, name, desc, mrp_str, r_price, w_price, stock, moq, featured) in enumerate(
            spice_seed, start=1
        ):
            code = f"PRD-{10000 + idx}"
            rel_img = f"images/products/{code}.png"
            abs_img = os.path.join(seeded_dir, f"{code}.png")
            generate_product_placeholder(abs_img, code, name, cat_name, idx=idx)

            prod = Product(
                product_code=code,
                name=name,
                description=desc,
                category_id=cat_map[cat_name].id,
                image_path=rel_img,
                mrp=Decimal(mrp_str),
                retail_price=Decimal(r_price),
                wholesale_price=Decimal(w_price),
                stock=stock,
                min_wholesale_qty=moq,
                is_available=True,
                is_featured=featured,
            )
            db.session.add(prod)

        db.session.commit()


def _sanitize_raw_spice_records(app):
    """Ensure no powder products or powder references persist in an existing DB."""
    from models.product import Product
    from models.user import AdminUser
    from utils.image_utils import generate_product_placeholder

    # Update legacy admin department wording if present
    adm2 = AdminUser.query.filter_by(admin_id="ADM-102").first()
    if adm2 and "Processing" in (adm2.department or ""):
        adm2.department = "Spice Grading & Inventory"

    replacements = {
        "PRD-10010": (
            "Whole Turmeric Fingers (Manjal)",
            "Sun-cured whole Erode turmeric fingers selected for natural curcumin richness and aroma.",
            10,
        ),
        "PRD-10011": (
            "Whole Red Chillies (Guntur)",
            "Stemless sun-dried whole Guntur red chillies with vibrant natural colour and bold heat.",
            11,
        ),
        "PRD-10024": (
            "Coriander Seeds Value Pack",
            "Aromatic whole coriander seeds cleaned and graded for daily kitchen and trade supply.",
            24,
        ),
        "PRD-10027": (
            "Salem Whole Turmeric Bulbs Value Pack",
            "Whole dried Salem turmeric bulbs sorted for pure natural colour and fragrance.",
            27,
        ),
        "PRD-10028": (
            "Whole Kashmiri Red Chillies Value Pack",
            "Select whole Kashmiri red chillies valued for deep natural colour and mild warmth.",
            28,
        ),
    }

    seeded_dir = app.config["SEEDED_IMAGE_FOLDER"]
    changed = False
    for code, (new_name, new_desc, idx) in replacements.items():
        prod = Product.query.filter_by(product_code=code).first()
        if prod and ("powder" in prod.name.lower() or "powder" in prod.description.lower() or "milled" in prod.description.lower() or "stone-ground" in prod.description.lower() or "grinding" in prod.description.lower() or "curry" in prod.description.lower()):
            prod.name = new_name
            prod.description = new_desc
            abs_img = os.path.join(seeded_dir, f"{code}.png")
            generate_product_placeholder(abs_img, code, new_name, "", idx=idx, force_regen=True)
            changed = True

    # Also remove any user-added product explicitly containing "powder" in name
    extra_powders = Product.query.filter(Product.name.ilike("%powder%")).all()
    for p in extra_powders:
        db.session.delete(p)
        changed = True

    if changed:
        db.session.commit()
    else:
        db.session.commit()


def _ensure_company_settings(app):
    """Ensure the central company_settings record exists and has current contact details."""
    from models.user import CompanySetting

    setting = CompanySetting.query.first()
    if not setting:
        setting = CompanySetting(
            company_name=app.config["COMPANY_NAME"],
            phone=app.config["COMPANY_PHONE"],
            email=app.config["COMPANY_EMAIL"],
            address=app.config["COMPANY_ADDRESS"],
        )
        db.session.add(setting)
        db.session.commit()
    else:
        # Migrate legacy placeholder contact details if still present
        updated = False
        if setting.phone in ("+91 44 2619 7840", "+91 80 4128 9400"):
            setting.phone = app.config["COMPANY_PHONE"]
            updated = True
        if setting.email in ("orders@applebrandspices.com", "orders@aromaharvestspices.com", "sales@meridiansupply.co"):
            setting.email = app.config["COMPANY_EMAIL"]
            updated = True
        if "Agro Spice Park" in (setting.address or "") or "Peenya" in (setting.address or ""):
            setting.address = app.config["COMPANY_ADDRESS"]
            updated = True
        if updated:
            db.session.commit()
