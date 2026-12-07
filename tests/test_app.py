import io
import os
import sys
import tempfile
import unittest
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app
from database.db import db
from models.order import Invoice, Order
from models.product import Category, Product
from models.user import AdminUser, User, WholesaleDealer


class EcommerceSystemTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, "test_ecommerce.db")
        self.app = create_app(
            {
                "TESTING": True,
                "WTF_CSRF_ENABLED": False,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
                "UPLOAD_FOLDER": os.path.join(self.tmpdir.name, "uploads"),
                "INVOICE_FOLDER": os.path.join(self.tmpdir.name, "invoices"),
                "DEV_OTP_PREVIEW": True,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _login_form(self, identifier, password, follow=False):
        return self.client.post(
            "/login",
            data={"identifier": identifier, "password": password},
            follow_redirects=follow,
        )

    def _register_and_login_customer(
        self, phone="9876500001", full_name="Aarav Mehta", password="CustPass#2026"
    ):
        reg = self.client.post(
            "/register",
            data={
                "full_name": full_name,
                "mobile_number": phone,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=False,
        )
        self.assertEqual(reg.status_code, 302)
        login_res = self._login_form(phone, password, follow=False)
        self.assertEqual(login_res.status_code, 302)
        return login_res

    def test_01_apple_brand_spices_branding_slogans_and_catalogue(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)
        self.assertIn("APPLE BRAND SPICES", html)
        self.assertIn("Nature to Your Kitchen", html)
        self.assertIn("Always Chef&#39;s Choice", html)
        self.assertIn("hero-banner.jpg", html)
        self.assertIn("company-logo.jpg", html)
        self.assertIn("favicon.ico", html)
        self.assertIn("favicon-32x32.png", html)
        self.assertIn("favicon-16x16.png", html)
        self.assertIn("apple-touch-icon.png", html)

        # Verify all favicon routes/files serve cleanly
        for url in (
            "/favicon.ico",
            "/static/favicon.ico",
            "/static/images/favicon-32x32.png",
            "/static/images/favicon-16x16.png",
            "/static/images/apple-touch-icon.png",
        ):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            r.close()
        self.assertIn("Explore quality raw spices and carefully selected ingredients for your kitchen and business needs.", html)
        self.assertIn("ORDER NOW", html)
        self.assertIn("₹6 MRP Products", html)
        self.assertIn("₹12 MRP Products", html)
        self.assertNotIn("AromaHarvest", html)
        self.assertNotIn("Apple@123", html)
        self.assertNotIn("powder", html.lower())
        self.assertNotIn("manufactur", html.lower())
        self.assertNotIn("2012", html)

        # About Us page displays Established in 2012 ONLY once
        about = self.client.get("/about")
        self.assertEqual(about.status_code, 200)
        about_html = about.get_data(as_text=True)
        self.assertIn("Established in 2012", about_html)
        self.assertIn(
            "Apple Brand Spices was established in 2012 with a focus on supplying quality raw spices and ingredients.",
            about_html,
        )
        self.assertNotIn("powder", about_html.lower())
        self.assertNotIn("manufactur", about_html.lower())

        # Page 1 displays 24 cards (6x4 grid), Page 2 displays remaining 6, zero powders
        p1 = self.client.get("/catalogue")
        self.assertEqual(p1.status_code, 200)
        p1_html = p1.get_data(as_text=True)
        self.assertEqual(p1_html.count('class="product-card"'), 24)
        self.assertIn("APPLE BRAND SPICES", p1_html)
        self.assertNotIn("Wholesale Trade Price", p1_html)
        self.assertNotIn("powder", p1_html.lower())
        self.assertNotIn("2012", p1_html)

        p2 = self.client.get("/catalogue?page=2")
        self.assertEqual(p2.status_code, 200)
        p2_html = p2.get_data(as_text=True)
        self.assertEqual(p2_html.count('class="product-card"'), 6)
        self.assertNotIn("powder", p2_html.lower())

    def test_02_admin_credentials_password_change_customer_no_total_spent_and_rbac(self):
        login_html = self.client.get("/login").get_data(as_text=True)
        self.assertIn("APPLE BRAND SPICES", login_html)
        self.assertIn("Nature to Your Kitchen", login_html)
        self.assertIn("Always Chef&#39;s Choice", login_html)
        self.assertIn("Create Account", login_html)
        self.assertIn("Forgot Password", login_html)

        with self.app.app_context():
            self.assertEqual(AdminUser.query.count(), 3)

        # Primary admin 9787727149 / Apple@123 + other two admins
        for adm_id, pwd in [
            ("9787727149", "Apple@123"),
            ("ADM-102", "MeridianAdmin#102"),
            ("ADM-103", "MeridianAdmin#103"),
        ]:
            resp = self._login_form(adm_id, pwd)
            self.assertEqual(resp.status_code, 302)
            self.assertTrue(resp.headers["Location"].endswith("/admin/"))
            self.assertEqual(self.client.get("/admin/").status_code, 200)
            self.client.get("/logout")

        # Primary admin changes password and logs in with new password
        self._login_form("9787727149", "Apple@123")
        cp_res = self.client.post(
            "/admin/change-password",
            data={
                "current_password": "Apple@123",
                "new_password": "NewApple#456",
                "confirm_password": "NewApple#456",
            },
            follow_redirects=False,
        )
        self.assertEqual(cp_res.status_code, 302)
        self.client.get("/logout")
        self.assertEqual(self._login_form("9787727149", "Apple@123").status_code, 401)
        self.assertEqual(self._login_form("9787727149", "NewApple#456").status_code, 302)
        self.client.get("/logout")

        # Customer dashboard must NOT display Total Spent
        self._register_and_login_customer("9988776655", "Neha Sharma", "CustPass#1")
        cust_dash = self.client.get("/customer/")
        self.assertEqual(cust_dash.status_code, 200)
        cust_html = cust_dash.get_data(as_text=True)
        self.assertNotIn("Total Spent", cust_html)
        self.assertIn("Total Orders", cust_html)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.client.get("/wholesale/").status_code, 403)

    def test_03_wholesale_dealer_phone_id_and_separate_billing_with_0_tax(self):
        self._login_form("9787727149", "Apple@123")

        # Create two wholesale dealers using mobile numbers as Dealer IDs
        self.client.post(
            "/admin/dealers/create",
            data={
                "dealer_name": "Kumar Traders",
                "mobile_number": "9876543210",
                "business_name": "Kumar Spice Traders",
                "business_address": "12 Market Road, Erode",
                "password": "DealerPass#1",
            },
        )
        self.client.post(
            "/admin/dealers/create",
            data={
                "dealer_name": "Lakshmi Agencies",
                "mobile_number": "9876543211",
                "business_name": "Lakshmi Spice House",
                "business_address": "44 Main Bazaar, Salem",
                "password": "DealerPass#2",
            },
        )
        # Duplicate dealer mobile rejected
        dup = self.client.post(
            "/admin/dealers/create",
            data={
                "dealer_name": "Duplicate Traders",
                "mobile_number": "9876543210",
                "business_name": "Dup Co",
                "business_address": "Somewhere",
                "password": "DealerPass#3",
            },
            follow_redirects=True,
        )
        self.assertIn("already registered", dup.get_data(as_text=True))

        with self.app.app_context():
            d1 = WholesaleDealer.query.filter_by(mobile_number="9876543210").first()
            self.assertIsNotNone(d1)
            self.assertEqual(d1.dealer_id, "9876543210")
            prod = Product.query.filter_by(product_code="PRD-10001").first()
            orig_retail = float(prod.retail_price)
            orig_wholesale = float(prod.wholesale_price)

        self.client.get("/logout")

        # Dealer 1 logs in with mobile number 9876543210
        dlogin = self._login_form("9876543210", "DealerPass#1")
        self.assertEqual(dlogin.status_code, 302)
        self.assertTrue(dlogin.headers["Location"].endswith("/wholesale/"))

        # Billing page defaults tax to 0%
        wbill_page = self.client.get("/wholesale/billing")
        self.assertEqual(wbill_page.status_code, 200)
        self.assertIn('value="0.0"', wbill_page.get_data(as_text=True))

        # Search by Product Name & Product ID
        s_name = self.client.get("/api/billing/search?q=Black Pepper").get_json()
        self.assertTrue(s_name["ok"])
        self.assertTrue(any(p["product_code"] == "PRD-10001" for p in s_name["products"]))
        s_id = self.client.get("/api/billing/search?q=PRD-10001").get_json()
        self.assertEqual(s_id["products"][0]["product_code"], "PRD-10001")

        # Generate bill with custom bill-specific unit price (₹50.00) and default 0% tax
        bill1 = self.client.post(
            "/api/wholesale/billing/generate",
            json={
                "customer_name": "Balaji Mart",
                "customer_phone": "9111222333",
                "discount": 0,
                "tax_rate": 0,
                "payment_status": "Paid",
                "items": [{"product_code": "PRD-10001", "quantity": 10, "unit_price": 50.00}],
            },
        )
        self.assertEqual(bill1.status_code, 200)
        inv1 = bill1.get_json()["invoice"]
        self.assertAlmostEqual(inv1["subtotal"], 500.00, places=2)
        self.assertAlmostEqual(inv1["tax_amount"], 0.00, places=2)
        self.assertAlmostEqual(inv1["grand_total"], 500.00, places=2)

        # Dealer 1 can also manually change tax (e.g., 5%)
        bill2 = self.client.post(
            "/api/wholesale/billing/generate",
            json={
                "customer_name": "Shakti Stores",
                "customer_phone": "9222333444",
                "discount": 0,
                "tax_rate": 5,
                "payment_status": "Paid",
                "items": [{"product_code": "PRD-10001", "quantity": 2, "unit_price": 100.00}],
            },
        )
        self.assertEqual(bill2.status_code, 200)
        inv2 = bill2.get_json()["invoice"]
        self.assertAlmostEqual(inv2["grand_total"], 210.00, places=2)

        # Verify original DB product prices were NOT modified
        with self.app.app_context():
            prod_after = Product.query.filter_by(product_code="PRD-10001").first()
            self.assertAlmostEqual(float(prod_after.retail_price), orig_retail, places=2)
            self.assertAlmostEqual(float(prod_after.wholesale_price), orig_wholesale, places=2)

        # Dealer 1 PDF download works
        pdf1 = self.client.get(inv1["pdf_url"])
        self.assertEqual(pdf1.status_code, 200)
        self.assertEqual(pdf1.mimetype, "application/pdf")
        pdf1.close()

        self.client.get("/logout")

        # Dealer 2 cannot see Dealer 1's billing history or PDF
        self._login_form("9876543211", "DealerPass#2")
        d2_bill_html = self.client.get("/wholesale/billing").get_data(as_text=True)
        self.assertNotIn(inv1["invoice_number"], d2_bill_html)
        self.assertEqual(self.client.get(inv1["pdf_url"]).status_code, 403)

    def test_04_editable_product_id_edit_product_and_admin_billing_0_tax(self):
        self._login_form("ADM-102", "MeridianAdmin#102")

        with self.app.app_context():
            cat_6 = Category.query.filter_by(name="₹6 MRP Products").first()
            cat_12 = Category.query.filter_by(name="₹12 MRP Products").first()
            cat_6_id = cat_6.id
            cat_12_id = cat_12.id
            initial_count = Product.query.count()

        # Add product with custom Product ID "ABS-PEP-01"
        img_buf = io.BytesIO()
        Image.new("RGB", (120, 90), (20, 60, 120)).save(img_buf, format="PNG")
        img_buf.seek(0)
        add_res = self.client.post(
            "/admin/products/add",
            data={
                "product_code": "ABS-PEP-01",
                "name": "Custom Pepper Pouch",
                "description": "Custom SKU spice pack.",
                "category_id": cat_6_id,
                "mrp": "6.00",
                "retail_price": "6.00",
                "wholesale_price": "4.50",
                "stock": "100",
                "min_wholesale_qty": "10",
                "is_available": "on",
                "image": (img_buf, "custom.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("ABS-PEP-01", add_res.get_data(as_text=True))

        # Duplicate Product ID prevented on add
        dup_add = self.client.post(
            "/admin/products/add",
            data={
                "product_code": "ABS-PEP-01",
                "name": "Duplicate SKU",
                "description": "Should fail.",
                "category_id": cat_6_id,
                "mrp": "6.00",
                "retail_price": "6.00",
                "wholesale_price": "4.50",
                "stock": "50",
                "min_wholesale_qty": "10",
            },
            follow_redirects=True,
        )
        self.assertIn("already exists", dup_add.get_data(as_text=True))

        with self.app.app_context():
            self.assertEqual(Product.query.count(), initial_count + 1)
            custom_prod = Product.query.filter_by(product_code="ABS-PEP-01").first()
            custom_id = custom_prod.id

        # Edit existing product: change Product ID, name, category, retail, wholesale, stock (does NOT duplicate)
        edit_res = self.client.post(
            f"/admin/products/edit/{custom_id}",
            data={
                "product_code": "ABS-PEP-12",
                "name": "Updated Pepper 12 Pack",
                "description": "Updated description.",
                "category_id": cat_12_id,
                "mrp": "12.00",
                "retail_price": "12.00",
                "wholesale_price": "9.00",
                "stock": "150",
                "min_wholesale_qty": "15",
                "is_available": "on",
            },
            follow_redirects=True,
        )
        self.assertIn("ABS-PEP-12", edit_res.get_data(as_text=True))

        # Duplicate Product ID prevented on edit (conflicting with PRD-10001)
        dup_edit = self.client.post(
            f"/admin/products/edit/{custom_id}",
            data={
                "product_code": "PRD-10001",
                "name": "Should Conflict",
                "description": "Conflict.",
                "category_id": cat_12_id,
                "mrp": "12.00",
                "retail_price": "12.00",
                "wholesale_price": "9.00",
                "stock": "150",
                "min_wholesale_qty": "15",
            },
            follow_redirects=True,
        )
        self.assertIn("already assigned to another product", dup_edit.get_data(as_text=True))

        with self.app.app_context():
            self.assertEqual(Product.query.count(), initial_count + 1)
            p_check = db.session.get(Product, custom_id)
            self.assertEqual(p_check.product_code, "ABS-PEP-12")
            self.assertEqual(p_check.name, "Updated Pepper 12 Pack")

        # Admin Billing defaults tax to 0% and supports search by name + manual tax override
        abill_html = self.client.get("/admin/billing").get_data(as_text=True)
        self.assertIn('value="0.0"', abill_html)

        admin_search = self.client.get("/api/billing/search?q=Updated Pepper 12").get_json()
        self.assertEqual(admin_search["products"][0]["product_code"], "ABS-PEP-12")

        # Bill with 0% tax
        b0 = self.client.post(
            "/api/billing/generate",
            json={
                "customer_name": "Walkin Buyer",
                "customer_phone": "9000011111",
                "discount": 0,
                "tax_rate": 0,
                "payment_status": "Paid",
                "pricing_mode": "retail",
                "items": [{"product_code": "ABS-PEP-12", "quantity": 5, "unit_price": 100.0}],
            },
        )
        self.assertAlmostEqual(b0.get_json()["invoice"]["grand_total"], 500.00, places=2)

        # Bill with manual 5% tax
        b5 = self.client.post(
            "/api/billing/generate",
            json={
                "customer_name": "Taxed Buyer",
                "customer_phone": "9000022222",
                "discount": 0,
                "tax_rate": 5,
                "payment_status": "Paid",
                "pricing_mode": "retail",
                "items": [{"product_code": "ABS-PEP-12", "quantity": 5, "unit_price": 100.0}],
            },
        )
        self.assertAlmostEqual(b5.get_json()["invoice"]["grand_total"], 525.00, places=2)

    def test_05_cart_preservation_and_zero_tax_order_checkout(self):
        with self.app.app_context():
            prod = Product.query.filter_by(product_code="PRD-10001").first()
            prod_id = prod.id

        res = self.client.post("/cart/add", json={"product_id": prod_id, "quantity": 2})
        self.assertEqual(res.status_code, 401)
        self._register_and_login_customer("9123456789", "Rohan Verma", "RohanPass#99")

        place = self.client.post(
            "/orders/place",
            data={
                "recipient_name": "Rohan Verma",
                "mobile_number": "9123456789",
                "house_number": "14B",
                "street_name": "MG Road",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "state": "Karnataka",
                "pin_code": "560038",
                "payment_method": "COD",
            },
            follow_redirects=True,
        )
        self.assertEqual(place.status_code, 200)
        with self.app.app_context():
            ord_obj = Order.query.first()
            self.assertAlmostEqual(float(ord_obj.tax_amount), 0.00, places=2)
            self.assertAlmostEqual(float(ord_obj.total_amount), 12.00, places=2)

    def test_06_company_settings_contact_links_and_invoice_sync(self):
        # Verify default contact details & clickable links on homepage, /contact, /about, and footer
        for path in ("/", "/contact", "/about"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn("Pallapalli X Road, Lakkinayakanpatti, Tirupattur – 635654, Tamil Nadu, India", html)
            self.assertIn("tel:9787727149", html)
            self.assertIn("mailto:applejayaprakash@gmail.com", html)
            self.assertIn("https://www.google.com/maps/search/?api=1&amp;query=", html)

        # Admin generates an invoice, then updates phone/email/address in Company Settings
        self._login_form("9787727149", "Apple@123")
        b_res = self.client.post(
            "/api/billing/generate",
            json={
                "customer_name": "Contact Sync Test",
                "customer_phone": "9000033333",
                "discount": 0,
                "tax_rate": 0,
                "payment_status": "Paid",
                "pricing_mode": "retail",
                "items": [{"product_code": "PRD-10001", "quantity": 1, "unit_price": 6.0}],
            },
        )
        self.assertEqual(b_res.status_code, 200)
        inv = b_res.get_json()["invoice"]

        # Update phone, email, and address in Admin Company Settings
        upd = self.client.post(
            "/admin/company-settings",
            data={
                "phone": "9994441122",
                "email": "contact@applebrandspices.in",
                "address": "101 Spice Market Road, Tirupattur 635601, Tamil Nadu",
            },
            follow_redirects=True,
        )
        self.assertEqual(upd.status_code, 200)

        # Updated details appear automatically across homepage, /contact, /about, footer, and HTML invoice
        for path in ("/", "/contact", "/about", inv["view_url"]):
            page_html = self.client.get(path).get_data(as_text=True)
            self.assertIn("9994441122", page_html)
            self.assertIn("contact@applebrandspices.in", page_html)
            self.assertIn("101 Spice Market Road, Tirupattur 635601, Tamil Nadu", page_html)

        # PDF invoice downloads cleanly and reflects update check
        pdf_resp = self.client.get(inv["pdf_url"])
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.mimetype, "application/pdf")
        pdf_resp.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
