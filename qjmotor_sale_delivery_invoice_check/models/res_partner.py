# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    def fal_get_outstanding_invoices(self, company_id=None, days=90):
        """
        Check customer's posted customer invoices (out_invoice) that are not fully paid
        and have invoice_date older than `days` (counting back from today, i.e. invoice_date <= today - 90 days).
        Status must strictly be 'paid' (not 'in_payment', 'not_paid', or 'partial').
        """
        self.ensure_one()
        company = company_id or self.env.company
        cutoff_date = fields.Date.today() - timedelta(days=days)

        partners = self | self.commercial_partner_id
        return partners.mapped("invoice_ids").filtered(
            lambda inv: inv.company_id == company
            and inv.move_type == "out_invoice"
            and inv.state == "posted"
            and inv.payment_state != "paid"
            and inv.invoice_date
            and inv.invoice_date <= cutoff_date
        )

    def fal_has_outstanding_invoices(self, company_id=None, days=90):
        self.ensure_one()
        return bool(self.fal_get_outstanding_invoices(company_id=company_id, days=days))
