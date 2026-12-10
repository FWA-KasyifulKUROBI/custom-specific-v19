# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    # Cluedoo Super
    def _get_sale_total_invoiced_amount(self):
        if self.env.context.get("skip_sale_additional_info"):
            return
        if hasattr(super(), "_get_sale_total_invoiced_amount"):
            return super()._get_sale_total_invoiced_amount()

    # Cluedoo Super
    def _get_sale_percentage_invoiced_ordered(self):
        if self.env.context.get("skip_sale_additional_info"):
            return
        if hasattr(super(), "_get_sale_percentage_invoiced_ordered"):
            return super()._get_sale_percentage_invoiced_ordered()
