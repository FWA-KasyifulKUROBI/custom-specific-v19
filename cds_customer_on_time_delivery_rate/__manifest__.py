# -*- coding:utf-8 -*-
{
    "name": "CDS Customer Delivery On-Time Rate",
    "version": "19.0.11.0.0",
    "license": "OPL-1",
    "summary": "Customer Delivery On-Time Rate",
    "sequence": 20,
    "category": "Sales",
    "author": "CLuedoo",
    "website": "https://www.cluedoo.com",
    "support": "support@cluedoo.com",
    "description": """
        Customer Delivery On-Time Rate
    """,
    "depends": [
        "contacts",
        "sale_management",
        "sale_stock",
        "fal_sale_date_stock",
    ],
    "data": [
        "security/ir.model.access.csv",
        "report/customer_delays_report.xml",
        "views/sale_order_views.xml",
        "views/res_partner_views.xml",
        "views/res_company_views.xml",
    ],
    "images": [
        "static/description/banner.png",
    ],
    "price": 360.00,
    "currency": "EUR",
    "installable": True,
    "application": False,
    "auto_install": False,
    "assets": {},
}

