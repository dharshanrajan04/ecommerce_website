from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import current_user
from sqlalchemy import or_
from models.product import Category, Product

products_bp = Blueprint("products", __name__)


def _viewer_role():
    if current_user.is_authenticated:
        return current_user.role
    return None


@products_bp.route("/")
def home():
    role = _viewer_role()
    categories = (
        Category.query.filter_by(is_active=True)
        .order_by(Category.mrp_value.asc(), Category.name.asc())
        .all()
    )
    featured_products = (
        Product.query.filter_by(is_available=True, is_featured=True)
        .filter(Product.stock > 0)
        .order_by(Product.id.desc())
        .limit(8)
        .all()
    )
    if not featured_products:
        featured_products = (
            Product.query.filter_by(is_available=True)
            .order_by(Product.id.desc())
            .limit(8)
            .all()
        )

    featured_data = [p.to_public_dict(role=role) for p in featured_products]
    return render_template(
        "home.html",
        categories=categories,
        featured_products=featured_data,
        viewer_role=role,
    )


@products_bp.route("/about")
def about():
    categories = (
        Category.query.filter_by(is_active=True)
        .order_by(Category.mrp_value.asc(), Category.name.asc())
        .all()
    )
    return render_template("about.html", categories=categories)


@products_bp.route("/contact")
def contact():
    return render_template("contact.html")


@products_bp.route("/catalogue")
def catalogue():
    role = _viewer_role()
    categories = (
        Category.query.filter_by(is_active=True)
        .order_by(Category.mrp_value.asc(), Category.name.asc())
        .all()
    )

    page = max(1, request.args.get("page", 1, type=int))
    per_page = current_app.config.get("PRODUCTS_PER_PAGE", 24)
    cat_slug = (request.args.get("category") or "").strip()
    search_q = (request.args.get("q") or "").strip()
    sort_by = (request.args.get("sort") or "featured").strip()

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
        like_pat = f"%{search_q}%"
        query = query.filter(
            or_(
                Product.name.ilike(like_pat),
                Product.product_code.ilike(like_pat),
                Product.description.ilike(like_pat),
            )
        )

    price_col = Product.wholesale_price if role == "wholesale" else Product.retail_price
    if sort_by == "price_asc":
        query = query.order_by(price_col.asc(), Product.id.asc())
    elif sort_by == "price_desc":
        query = query.order_by(price_col.desc(), Product.id.asc())
    elif sort_by == "newest":
        query = query.order_by(Product.id.desc())
    else:
        query = query.order_by(Product.is_featured.desc(), Product.id.asc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    products_data = [p.to_public_dict(role=role) for p in pagination.items]

    return render_template(
        "catalogue.html",
        products=products_data,
        pagination=pagination,
        categories=categories,
        selected_category=selected_category,
        search_q=search_q,
        sort_by=sort_by,
        viewer_role=role,
    )


@products_bp.route("/products/<product_code>")
def product_detail(product_code: str):
    role = _viewer_role()
    product = Product.query.filter_by(product_code=product_code).first_or_404()
    related = (
        Product.query.filter(
            Product.category_id == product.category_id,
            Product.id != product.id,
            Product.is_available.is_(True),
        )
        .limit(4)
        .all()
    )
    return render_template(
        "product_detail.html",
        product=product.to_public_dict(role=role),
        related_products=[p.to_public_dict(role=role) for p in related],
        viewer_role=role,
    )


@products_bp.route("/api/products/public")
def api_public_products():
    role = _viewer_role()
    search_q = (request.args.get("q") or "").strip()
    cat_id = request.args.get("category_id", type=int)

    query = Product.query.filter_by(is_available=True)
    if cat_id:
        query = query.filter_by(category_id=cat_id)
    if search_q:
        pat = f"%{search_q}%"
        query = query.filter(
            or_(Product.name.ilike(pat), Product.product_code.ilike(pat))
        )

    items = [p.to_public_dict(role=role) for p in query.order_by(Product.id.asc()).all()]
    return jsonify({"ok": True, "products": items})
