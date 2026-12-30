{
    'name': 'GME - Barcode and serial number rules',
    'version': '19.0.1.19.3',
    'summary': 'GME LOG automated actions: barcode and serial number rules, companion update, backorder naming, métier analytic on dotation lines, sérigraphie on serial numbers, and checks at the scan in the Barcode app.',
    'author': 'Falinwa',
    'category': 'Inventory',
    'license': 'LGPL-3',
    'depends': ['base_automation', 'stock', 'sale_stock', 'mrp', 'stock_barcode', 'fal_serial_number_last_move', 'printnode_base'],
    'data': [
        'data/sequence.xml',
        'data/serigraphie_fields.xml',
        'data/automation_rules.xml',
        'data/sn_cleanup_actions.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'fal_gme_barcode_rules/static/src/barcode_picking_patch.js',
        ],
    },
    'installable': True,
    'application': False,
}
