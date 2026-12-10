# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountAnalyticAccount(models.Model):
    _inherit = "account.analytic.account"

    fal_analytic_account_dev = fields.Boolean(
        string="Is this Analytic Account DEV?",
        copy=True,
        help="Flag this analytic account as a DEV (development) account.",
    )
