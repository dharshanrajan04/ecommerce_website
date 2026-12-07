import secrets
import time
from urllib.parse import urlparse
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash
from database.db import db
from models.user import AdminUser, User, WholesaleDealer
from utils.security import is_valid_phone, merge_pending_cart_for_user, normalize_phone

auth_bp = Blueprint("auth", __name__)


def _is_safe_next(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/")


def _dashboard_for_role(role: str) -> str:
    if role == "admin":
        return url_for("admin.dashboard")
    if role == "wholesale":
        return url_for("wholesale.dashboard")
    return url_for("customer.dashboard")


def _resolve_post_login_redirect(user: User, next_url: str | None) -> str:
    if _is_safe_next(next_url):
        if user.role == "admin" and next_url.startswith("/admin"):
            return next_url
        if user.role == "customer" and (
            next_url.startswith("/customer") or next_url.startswith("/cart") or next_url.startswith("/catalogue")
        ):
            return next_url
        if user.role == "wholesale" and (
            next_url.startswith("/wholesale") or next_url.startswith("/cart") or next_url.startswith("/catalogue")
        ):
            return next_url
    return _dashboard_for_role(user.role)


def _authenticate_identifier(identifier: str, password: str) -> tuple[User | None, str | None]:
    """
    Identify and authenticate any user (Admin, Wholesale Dealer, or Customer)
    strictly against database records and password hashes (never by ID string pattern).
    """
    raw = (identifier or "").strip()
    if not raw or not password:
        return None, "Please enter your ID / Mobile Number and password."

    upper_id = raw.upper()
    user = None

    # 1. Check Administrator accounts
    admin_prof = AdminUser.query.filter(db.func.upper(AdminUser.admin_id) == upper_id).first()
    if admin_prof:
        user = admin_prof.user

    # 2. Check Wholesale Dealer accounts
    if not user:
        dealer_prof = WholesaleDealer.query.filter(
            db.func.upper(WholesaleDealer.dealer_id) == upper_id
        ).first()
        if dealer_prof:
            user = dealer_prof.user

    # 3. Check Normal Customer accounts by normalized mobile number
    if not user:
        norm_phone = normalize_phone(raw)
        if norm_phone:
            cust = User.query.filter_by(phone=norm_phone, role="customer").first()
            if cust:
                user = cust

    if not user or not user.check_password(password):
        return None, "Invalid credentials. Please check your ID / Mobile Number and password."

    if not user.active:
        return None, "This account has been deactivated. Contact an administrator."

    return user, None


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(_dashboard_for_role(current_user.role))

    next_url = (request.values.get("next") or "").strip()

    if request.method == "POST":
        identifier = request.form.get("identifier") or ""
        password = request.form.get("password") or ""
        user, err = _authenticate_identifier(identifier, password)
        if err:
            flash(err, "danger")
            return render_template("login.html", next_url=next_url, last_identifier=identifier), 401

        login_user(user, remember=False)
        merged = merge_pending_cart_for_user(user)
        target = _resolve_post_login_redirect(user, next_url)
        if merged > 0:
            flash(f"{merged} item(s) preserved from your browsing session.", "success")
        return redirect(target)

    return render_template("login.html", next_url=next_url, last_identifier="")


@auth_bp.route("/api/auth/credentials-login", methods=["POST"])
def credentials_login():
    """JSON login endpoint supporting Admin ID, Dealer ID, and Customer Mobile + Password."""
    data = request.get_json(silent=True) or request.form
    identifier = data.get("identifier") or ""
    password = data.get("password") or ""
    next_url = (data.get("next") or "").strip()

    user, err = _authenticate_identifier(identifier, password)
    if err:
        status = 403 if "deactivated" in err.lower() else 401
        return jsonify({"ok": False, "error": err}), status

    login_user(user, remember=False)
    merged = merge_pending_cart_for_user(user)
    target = _resolve_post_login_redirect(user, next_url)
    if merged > 0:
        flash(f"{merged} item(s) preserved from your browsing session.", "success")
    return jsonify({"ok": True, "role": user.role, "redirect_url": target})


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Public Normal Customer self-registration ONLY (Full Name, Mobile Number, Password, Confirm Password)."""
    if current_user.is_authenticated:
        return redirect(_dashboard_for_role(current_user.role))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        raw_phone = request.form.get("mobile_number") or ""
        phone = normalize_phone(raw_phone)
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if len(full_name) < 2:
            flash("Please enter your full name (at least 2 characters).", "danger")
            return render_template("register.html", full_name=full_name, mobile_number=raw_phone), 400

        if not is_valid_phone(phone):
            flash("Please enter a valid 10 to 15 digit mobile number.", "danger")
            return render_template("register.html", full_name=full_name, mobile_number=raw_phone), 400

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html", full_name=full_name, mobile_number=raw_phone), 400

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html", full_name=full_name, mobile_number=raw_phone), 400

        existing = (
            User.query.filter_by(phone=phone).first()
            or AdminUser.query.filter_by(admin_id=phone).first()
            or WholesaleDealer.query.filter_by(dealer_id=phone).first()
        )
        if existing:
            flash("An account with this mobile number already exists. Please sign in.", "warning")
            return render_template("register.html", full_name=full_name, mobile_number=raw_phone), 409

        # Always create strictly as 'customer' — never admin or wholesale
        customer = User(
            role="customer",
            full_name=full_name,
            phone=phone,
            is_active=True,
        )
        customer.set_password(password)
        db.session.add(customer)
        db.session.commit()

        flash("Account created successfully! Please sign in with your mobile number and password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html", full_name="", mobile_number="")


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Customer password recovery via mobile verification (Admins/Dealers reset via Admin Console)."""
    if current_user.is_authenticated:
        return redirect(_dashboard_for_role(current_user.role))

    step = "request"
    phone_val = ""
    dev_otp = None

    if request.method == "POST":
        action = request.form.get("action") or "request_otp"
        if action == "request_otp":
            raw_phone = request.form.get("mobile_number") or ""
            phone = normalize_phone(raw_phone)
            phone_val = raw_phone
            if not is_valid_phone(phone):
                flash("Please enter a valid 10 to 15 digit mobile number.", "danger")
                return render_template("forgot_password.html", step="request", mobile_number=phone_val), 400

            user = User.query.filter_by(phone=phone).first()
            if not user:
                flash("No customer account found with that mobile number.", "danger")
                return render_template("forgot_password.html", step="request", mobile_number=phone_val), 404
            if user.role != "customer":
                flash("Wholesale dealers and administrators must contact an administrator to reset their password.", "warning")
                return render_template("forgot_password.html", step="request", mobile_number=phone_val), 403

            otp_code = f"{secrets.randbelow(900000) + 100000}"
            session["reset_otp"] = {
                "phone": phone,
                "otp_hash": generate_password_hash(otp_code),
                "expires_at": time.time() + current_app.config.get("OTP_EXPIRY_SECONDS", 300),
                "attempts": 0,
            }
            session.modified = True
            step = "reset"
            phone_val = phone
            if current_app.config.get("DEV_OTP_PREVIEW", False):
                dev_otp = otp_code
            flash("Verification code sent to your mobile number.", "info")

        elif action == "verify_reset":
            phone = normalize_phone(request.form.get("mobile_number") or "")
            otp_input = (request.form.get("otp") or "").strip()
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""
            phone_val = phone

            challenge = session.get("reset_otp")
            if not challenge or challenge.get("phone") != phone:
                flash("Session expired. Please request a fresh verification code.", "danger")
                return render_template("forgot_password.html", step="request", mobile_number=phone_val), 400

            if time.time() > challenge.get("expires_at", 0):
                session.pop("reset_otp", None)
                flash("Verification code expired. Please try again.", "danger")
                return render_template("forgot_password.html", step="request", mobile_number=phone_val), 400

            if not check_password_hash(challenge["otp_hash"], otp_input):
                challenge["attempts"] = challenge.get("attempts", 0) + 1
                session["reset_otp"] = challenge
                flash("Incorrect verification code.", "danger")
                return render_template("forgot_password.html", step="reset", mobile_number=phone_val), 400

            if len(new_pw) < 6 or new_pw != confirm_pw:
                flash("Passwords must match and be at least 6 characters long.", "danger")
                return render_template("forgot_password.html", step="reset", mobile_number=phone_val), 400

            user = User.query.filter_by(phone=phone, role="customer").first()
            if not user:
                flash("Customer account not found.", "danger")
                return redirect(url_for("auth.forgot_password"))

            user.set_password(new_pw)
            db.session.commit()
            session.pop("reset_otp", None)
            flash("Password updated! You can now sign in with your new password.", "success")
            return redirect(url_for("auth.login"))

    return render_template("forgot_password.html", step=step, mobile_number=phone_val, dev_otp=dev_otp)


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    logout_user()
    session.pop("reset_otp", None)
    flash("You have been signed out safely.", "info")
    return redirect(url_for("products.home"))
