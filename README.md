# APPLE BRAND SPICES — E-Commerce & Wholesale Portal

*"Nature to Your Kitchen"* &bull; *"Always Chef's Choice"*

A Python Flask + SQLite/MySQL e-commerce platform for **APPLE BRAND SPICES**, featuring a Blue, Green & Red corporate UI, dynamic MRP product categories, a unified single login form, customer self-registration, wholesale dealer bulk ordering & billing (using mobile number as Wholesale Dealer ID), and admin Product-ID/Name billing with 0% default tax and PDF invoice generation.

## Quick Start

```bash
cd ecommerce_website
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Initial Seeded Administrator Accounts

| Admin ID | Name | Department | Default Password |
| :--- | :--- | :--- | :--- |
| `9787727149` | Primary Administrator | Executive Operations | `Apple@123` |
| `ADM-102` | Priya Deshmukh | Spice Processing & Inventory | `MeridianAdmin#102` |
| `ADM-103` | Vikram Kulkarni | Wholesale & Billing | `MeridianAdmin#103` |

## Authentication Flows

- **Single Login (`/login`):** All three user types (Admin, Wholesale Dealer, Normal Customer) sign in through one unified `ID / Mobile Number` + `Password` form.
- **Customer Registration (`/register`):** Public self-registration with Full Name, unique Mobile Number, Password, and Confirm Password.
- **Wholesale Dealers:** Created exclusively by an Administrator under **Admin Console -> Wholesale Dealers**. The dealer's mobile number serves directly as their Wholesale Dealer ID.
