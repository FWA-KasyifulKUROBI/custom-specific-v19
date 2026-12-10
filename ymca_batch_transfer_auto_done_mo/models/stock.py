# -*- coding: utf-8 -*-
from odoo import models, api


class StockLot(models.Model):
    _inherit = "stock.lot"

    # Cluedoo Override
    # Override this function to improve loading time when opening contact with RFID
    @api.depends("name")
    def _compute_purchase_order_ids(self):
        lot_id = [lot.id for lot in self]
        stock_moves = (
            self.env["stock.move.line"]
            .search([("lot_id", "in", lot_id), ("state", "=", "done")])
            .mapped("move_id")
        )
        for lot in self:
            stock_moves_filtered = stock_moves.search(
                [("id", "in", stock_moves.ids)]
            ).filtered(
                lambda move: move.picking_id.location_id.usage == "supplier"
                and move.state == "done"
            )
            lot.purchase_order_ids = stock_moves_filtered.mapped(
                "purchase_line_id.order_id"
            )
            lot.purchase_order_count = len(lot.purchase_order_ids)
