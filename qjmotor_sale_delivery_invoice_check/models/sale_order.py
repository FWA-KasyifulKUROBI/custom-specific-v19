# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_confirm(self):
        for order in self:
            if order.company_id.fal_enable_90_day_payment_validation:
                order._fal_check_outstanding_invoices()
        return super().action_confirm()

    def _fal_check_outstanding_invoices(self):
        self.ensure_one()
        partner = self.partner_id
        if partner and partner.fal_has_outstanding_invoices(company_id=self.company_id):
            raise UserError(
                _("This customer has outstanding invoices from the past three months")
            )
