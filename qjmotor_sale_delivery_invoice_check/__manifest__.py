# -*- coding: utf-8 -*-
{
    "name": "QJ-Motor Sale and Delivery Invoice Validation",
    "version": "19.0.10.0.0",
    "category": "Sales/Inventory",
    "summary": "Block Sales Order confirmation and Delivery validation if customer has unpaid invoices older than 90 days",
    "description": """
QJ-Motor Outstanding Invoice Check
===================================
1. Automatically checks whether customer has unpaid invoices older than 90 days on Sales Order confirmation.
2. Automatically checks whether customer has unpaid invoices older than 90 days on Delivery Order validation (supports 1-step, 2-step, and 3-step delivery flows).
3. Provides a company-level configuration toggle to enable/disable this validation per company.
    """,
    "author": "CLuedoo",
    "website": "https://www.cluedoo.com",
    "support": "support@cluedoo.com",
    "license": "OPL-1",
    "depends": ["sale_management", "stock", "account", "sale_stock"],
    "data": [
        "views/res_company_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
