# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

from odoo import fields, models


class AccountBatchPayment(models.Model):
    _inherit = "account.batch.payment"

    fal_is_reconciling_queue = fields.Boolean(
        string="Reconciling in Queue",
        default=False,
        copy=False,
        help="Technical field indicating that this batch payment is being reconciled in the background queue.",
    )
