{
    "name": "Falinwa Connector - RRACKS",
    "version": "18.0.0.1",
    "license": "OPL-1",
    "sequence": 15,
    "summary": "Rracks Connector",
    "category": "Tools",
    "author": "Falinwa",
    "website": "https://www.cluedoo.com",
    "support": "cluedoo@falinwa.com",
    "description": """
Scrape data from websites
    """,
    "depends": [
        "cds_connector_base",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/actions.xml",
        "data/cds_connector_base_integrations.xml",
        "views/inherit_cds_connector_base.xml",
        "views/cdp_connector_rracks.xml",
    ],
    "css": [],
    "js": [],
    "installable": True,
    "application": False,
    "price": 0.00,
    "currency": "EUR",
    "sequence": 10,
}



