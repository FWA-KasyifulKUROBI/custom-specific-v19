# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    fal_company_type = fields.Selection(
        [
            ("spv", "SPV"),
            ("holding", "Holding"),
            ("services", "Services"),
            ("holdco", "HoldCo"),
            ("to_be_defined", "To be defined"),
        ],
        string="Company Type",
        copy=True,
        help="Define the type of the company, which implies a lot of default "
             "configuration (COA, Approval flow, ...).",
    )

    fal_risk = fields.Boolean(
        string="Risk?",
        copy=True,
        help="Flag the company as a risk company. Can be propagated to "
             "payments / batch payments through a related field.",
    )
