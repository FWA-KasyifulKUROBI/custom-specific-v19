# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.
{
    "name": "YMCA : Reconcile Payment Batch With Job Queue",
    "version": "19.0.10.0.0",
    "license": "OPL-1",
    "summary": "YMCA : Reconcile batch payments and journal items in background using Job Queue",
    "category": "Accounting/Accounting",
    "author": "falinwa",
    "website": "https://www.cluedoo.com",
    "support": "cluedoo@falinwa.com",
    "description": """
        YMCA: Reconcile Payment Batch & Journal Items With Job Queue
        ===========================================================
        - Prevents HTTP timeout issues when reconciling large batch payments or numerous journal items.
        - Offloads bank statement line reconciliation (batch payment and journal items) to queue_job (background worker).
        - Offloads bulk direct journal item reconciliation (account.move.line) to queue_job.
        - Displays an immediate UI warning toast indicating that the reconciliation process is running in the background.
        - Sends a completion message via bus notification and posts to chatter once the reconciliation in the backend is finished.
        - Provides dedicated menu and view in Job Queue to monitor reconciliation jobs.
    """,
    "depends": [
        "account_accountant_batch_payment",
        "queue_job",
        "queue_job_cron_jobrunner",
    ],
    "data": [
        "data/queue_job_data.xml",
        "views/account_batch_payment_views.xml",
        "views/account_bank_statement_line_views.xml",
        "views/queue_job_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "ymca_reconcile_batch_payment_queue_job/static/src/js/bank_rec_batch_payment_patch.js",
            "ymca_reconcile_batch_payment_queue_job/static/src/xml/bank_rec_statement_line.xml",
        ],
    },
    "demo": [],
    "price": 60.00,
    "currency": "EUR",
    "application": False,
    "auto_install": False,
    "installable": True,
}
