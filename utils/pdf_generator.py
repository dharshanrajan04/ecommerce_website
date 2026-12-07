import json
import os
from decimal import Decimal
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet


def generate_invoice_pdf(invoice, app_config: dict, static_dir: str, invoice_folder: str) -> str:
    """Generate a corporate PDF invoice and return the saved file path."""
    os.makedirs(invoice_folder, exist_ok=True)
    filename = f"{invoice.invoice_number}.pdf"
    pdf_path = os.path.join(invoice_folder, filename)

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#1D4ED8")
    slate = colors.HexColor("#475569")
    border = colors.HexColor("#CBD5E1")
    bg_tint = colors.HexColor("#F8FAFC")

    title_style = ParagraphStyle(
        "CompanyTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        textColor=navy,
        spaceAfter=2,
    )
    muted_style = ParagraphStyle(
        "Muted",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=slate,
    )
    section_style = ParagraphStyle(
        "Section",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        textColor=navy,
        spaceAfter=3,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#0F172A"),
    )

    elements = []

    logo_file = os.path.join(static_dir, "images", "logo.png")
    logo_cell = ""
    if os.path.exists(logo_file):
        logo_cell = RLImage(logo_file, width=26 * mm, height=14 * mm)

    from utils.security import get_company_profile

    company = get_company_profile()
    company_name = company.get("name", app_config.get("COMPANY_NAME", "APPLE BRAND SPICES"))
    slogan_line = company.get("tagline", app_config.get("COMPANY_TAGLINE", "Nature to Your Kitchen • Always Chef's Choice"))
    company_block = [
        Paragraph(company_name, title_style),
        Paragraph(f"<i>{slogan_line}</i>", muted_style),
        Paragraph(company.get("address", ""), muted_style),
        Paragraph(
            f"Phone: {company.get('phone', '')}  |  Email: {company.get('email', '')}",
            muted_style,
        ),
    ]
    if app_config.get("COMPANY_GSTIN"):
        company_block.append(Paragraph(f"GSTIN: {app_config.get('COMPANY_GSTIN')}", muted_style))

    invoice_date_str = (
        invoice.created_at.strftime("%d %b %Y, %I:%M %p")
        if invoice.created_at
        else ""
    )
    meta_block = [
        Paragraph("<b>TAX INVOICE</b>", ParagraphStyle("InvTag", parent=styles["Heading2"], fontSize=14, textColor=navy, alignment=2)),
        Paragraph(f"<b>Invoice #:</b> {invoice.invoice_number}", ParagraphStyle("MR", parent=muted_style, alignment=2)),
        Paragraph(f"<b>Date:</b> {invoice_date_str}", ParagraphStyle("MR2", parent=muted_style, alignment=2)),
        Paragraph(f"<b>Payment Status:</b> {invoice.payment_status}", ParagraphStyle("MR3", parent=muted_style, alignment=2)),
    ]

    header_table = Table(
        [[logo_cell, company_block, meta_block]],
        colWidths=[30 * mm, 92 * mm, 56 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, navy),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 7 * mm))

    # Customer Info Box
    if invoice.order:
        order_ref = invoice.order.order_number
    elif invoice.billing_source == "wholesale_pos":
        order_ref = "Wholesale Dealer Billing"
    else:
        order_ref = "Direct Admin Billing"
    bill_to_table = Table(
        [
            [
                Paragraph("BILL TO", section_style),
                Paragraph("BILLING REFERENCE", section_style),
            ],
            [
                Paragraph(
                    f"<b>{invoice.customer_name}</b><br/>Phone: {invoice.customer_phone}",
                    cell_style,
                ),
                Paragraph(
                    f"Reference: {order_ref}<br/>Source: {invoice.billing_source.replace('_', ' ').title()}",
                    cell_style,
                ),
            ],
        ],
        colWidths=[96 * mm, 82 * mm],
    )
    bill_to_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg_tint),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(bill_to_table)
    elements.append(Spacer(1, 6 * mm))

    # Line items table
    items = json.loads(invoice.items_json or "[]")
    rows = [["#", "Product ID", "Product Description", "Qty", "Unit Price", "Subtotal"]]
    for idx, item in enumerate(items, start=1):
        unit_p = float(item.get("unit_price", 0))
        qty = int(item.get("quantity", 0))
        sub = float(item.get("subtotal", unit_p * qty))
        rows.append(
            [
                str(idx),
                str(item.get("product_code", "")),
                Paragraph(str(item.get("product_name", "")), cell_style),
                str(qty),
                f"INR {unit_p:,.2f}",
                f"INR {sub:,.2f}",
            ]
        )

    item_table = Table(
        rows,
        colWidths=[10 * mm, 28 * mm, 70 * mm, 16 * mm, 26 * mm, 28 * mm],
        repeatRows=1,
    )
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, bg_tint]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(item_table)
    elements.append(Spacer(1, 6 * mm))

    subtotal = float(Decimal(invoice.subtotal))
    discount = float(Decimal(invoice.discount))
    tax_rate = float(Decimal(invoice.tax_rate))
    tax_amt = float(Decimal(invoice.tax_amount))
    grand_total = float(Decimal(invoice.grand_total))

    summary_rows = [
        ["Subtotal", f"INR {subtotal:,.2f}"],
        ["Discount", f"- INR {discount:,.2f}"],
        [f"Tax ({tax_rate:.1f}%)", f"INR {tax_amt:,.2f}"],
        ["Grand Total", f"INR {grand_total:,.2f}"],
    ]
    summary_table = Table(summary_rows, colWidths=[42 * mm, 36 * mm], hAlign="RIGHT")
    summary_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -2), "Helvetica"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTSIZE", (0, -1), (-1, -1), 10.5),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("BACKGROUND", (0, -1), (-1, -1), navy),
                ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("LINEABOVE", (0, -1), (-1, -1), 1, navy),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 12 * mm))

    elements.append(
        Paragraph(
            f"Thank you for choosing {company_name}. "
            "This is a computer-generated invoice and is valid without a physical signature.",
            muted_style,
        )
    )

    doc.build(elements)
    return pdf_path
