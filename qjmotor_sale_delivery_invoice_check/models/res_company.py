# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    fal_enable_90_day_payment_validation = fields.Boolean(
        string="Enable 90-day Outstanding Payment Validation",
        default=False,
        help="If enabled, sales orders and delivery orders will be blocked if the customer has unpaid invoices older than 90 days.",
    )
