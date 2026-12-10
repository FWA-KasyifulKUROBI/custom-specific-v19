# -*- coding: utf-8 -*-
{
    "name": "AKUO Purchase Order",
    "version": "19.0.1.0.2",
    "category": "Purchases",
    "summary": "AKUO-specific CDP fields on P2P models (Community port of x_studio_cdp_*)",
    "description": """
        Adds the AKUO CDP-specific fields (initially built with Studio in the
        AKUO enterprise database) as native Python fields, so they can run on
        Community Edition without Studio.

        Covered models:
            - purchase.order : budget, plus the four analytic helpers
              (cost center, activity, temporary project, business opportunity)
              computed from the first PO line analytic distribution
            - product.template : auto delivery (used by the [Fal-Takashi]
              Auto Delivery automation on sale.order)
            - res.company : company type, risk

        WARNING: TO BE INVOICED on the P2P package. Most likely already
        included in the P2P contract.
    """,
    "author": "CLuedoo",
    "website": "https://www.cluedoo.com",
    "support": "support@cluedoo.com",
    "license": "OPL-1",
    "depends": [
        "purchase",
        "purchase_stock",
        "product",
        "account",
        "analytic",
        "sale_project",
        "base_automation",
        "fal_default_main_engine",
    ],
    "data": [
        "data/base_automation.xml",
        "views/purchase_order_views.xml",
        "views/product_template_views.xml",
        "views/res_company_views.xml",
        "views/account_analytic_account_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
