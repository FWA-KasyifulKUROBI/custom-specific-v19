# encoding: utf-8
# Part of Odoo - CLuedoo Edition. Ask Falinwa / CLuedoo representative for full copyright And licensing details.
{
    "name": "Manufacturing Orders: Cost Extension",
    "version": "19.0.0.0.0",
    "license": "OPL-1",
    'summary': 'This module add MRP functionality',
    'sequence': 18,
    'category': 'Manufacturing',
    "author": "CLuedoo",
    "website": "https://www.cluedoo.com/shop/lic-clu-set-ppo-0015-manufacturing-orders-cost-extension-6302",
    "support": "support@cluedoo.com",
    "description": """
        MRP Cost
        ======================================================

        This module has features:
        1. Add Cost Analysis in Manufacturing Order.
        2. Add Cost Analysis in Stock Valuation.
    """,
    'depends': [
        'mrp_account_enterprise',
    ],
    'init_xml': [],
    'data': [
        'views/mrp_production_views.xml',
        "views/mrp_bom_views.xml"
    ],
    "images": [
        "static/description/banner.png",
    ],
    'demo': [],
    'css': [],
    'js': [],
    'qweb': [],
    "price": 100.0,
    "currency": "USD",
    'installable': True,
    'active': False,
    'application': False,
    'auto_install': False,
    'post_init_hook': '',
}
