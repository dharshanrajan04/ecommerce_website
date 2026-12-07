import os
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from config import Config
from database.db import db, init_db
from models.user import User
from utils.security import get_cart_count

load_dotenv()

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to access this page."
login_manager.login_message_category = "info"


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def create_app(config_override: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_override:
        app.config.update(config_override)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    from routes import (
        admin_bp,
        auth_bp,
        billing_bp,
        customer_bp,
        orders_bp,
        products_bp,
        wholesale_bp,
    )

    app.register_blueprint(auth_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(wholesale_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(billing_bp)

    @app.context_processor
    def inject_globals():
        return {
            "company": {
                "name": app.config["COMPANY_NAME"],
                "short_name": app.config["COMPANY_SHORT_NAME"],
                "slogan_main": app.config["COMPANY_SLOGAN_MAIN"],
                "slogan_second": app.config["COMPANY_SLOGAN_SECOND"],
                "tagline": app.config["COMPANY_TAGLINE"],
                "phone": app.config["COMPANY_PHONE"],
                "email": app.config["COMPANY_EMAIL"],
                "address": app.config["COMPANY_ADDRESS"],
                "gstin": app.config["COMPANY_GSTIN"],
            },
            "cart_count": get_cart_count(current_user),
        }

    @app.errorhandler(403)
    def forbidden(err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(err):
        return render_template("errors/404.html"), 404

    init_db(app)
    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port, debug=False)
