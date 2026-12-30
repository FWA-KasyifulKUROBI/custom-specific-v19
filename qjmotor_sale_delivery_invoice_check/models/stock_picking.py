# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        for picking in self:
            if picking.company_id.fal_enable_90_day_payment_validation:
                picking._fal_check_outstanding_invoices()
        return super().button_validate()

    def _fal_check_outstanding_invoices(self):
        self.ensure_one()
        if not self._fal_is_delivery_operation():
            return

        partner = self._fal_get_delivery_customer()
        if partner and partner.fal_has_outstanding_invoices(company_id=self.company_id):
            raise UserError(
                _("This customer has outstanding invoices from the past three months")
            )

    def _fal_is_delivery_operation(self):
        """
        Check if picking is part of customer delivery flow in 1-step, 2-step, or 3-step.
        - 1-step: WH/OUT (code == 'outgoing', dest is customer).
        - 2-step: WH/PICK (Stock -> Output) and WH/OUT (Output -> Customer).
        - 3-step: WH/PICK (Stock -> Packing), WH/PACK (Packing -> Output), WH/OUT (Output -> Customer).
        - Standalone outgoing transfers to customer.
        """
        self.ensure_one()
        # 1. Standard outgoing picking
        if self.picking_type_id.code == "outgoing":
            return True
        # 2. Destination is customer
        if self.location_dest_id.usage == "customer":
            return True
        # 3. Linked to sales order delivery (supports 2-step WH/PICK and 3-step WH/PICK & WH/PACK)
        if self.sale_id:
            return True
        if any(move.sale_line_id for move in self.move_ids):
            return True
        return False

    def _fal_get_delivery_customer(self):
        """
        Find customer partner for the picking across 1-step, 2-step, 3-step.
        """
        self.ensure_one()
        if self.partner_id:
            return self.partner_id
        if self.sale_id and self.sale_id.partner_id:
            return self.sale_id.partner_id
        for move in self.move_ids:
            if move.sale_line_id and move.sale_line_id.order_id.partner_id:
                return move.sale_line_id.order_id.partner_id
            if move.partner_id:
                return move.partner_id
        return False
