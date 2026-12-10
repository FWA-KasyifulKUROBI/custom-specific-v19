# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import float_round


class StockValuationLayer(models.Model):
    _inherit = "stock.valuation.layer"

    # Get Total Cost from Manufacture
    fal_total_component_cost = fields.Float(
        string="MRP's Components Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="fal_compute_mrp_cost",
        help="Total Cost of Components",
    )

    fal_total_operation_cost = fields.Float(
        string="MRP's Operations Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="fal_compute_mrp_cost",
        help="Total Cost of Operation",
    )

    fal_total_mrp_cost = fields.Float(
        string="MRP's Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="fal_compute_mrp_cost",
        help="Manufacture Total Cost",
    )

    fal_total_unit_cost = fields.Float(
        string="MRP's Unit Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="fal_compute_mrp_cost",
        help="Total Cost per unit (in Units)",
    )

    @api.depends(
        "stock_move_id",
        "stock_move_id.production_id",
        "stock_move_id.production_id.state",
    )
    def fal_compute_mrp_cost(self):
        for stock_valuation in self:
            stock_valuation.fal_total_component_cost = False
            stock_valuation.fal_total_operation_cost = False
            stock_valuation.fal_total_mrp_cost = False
            stock_valuation.fal_total_unit_cost = False
            if stock_valuation and stock_valuation.stock_move_id:
                stock_valuation.fal_total_component_cost = 0.0
                stock_valuation.fal_total_operation_cost = 0.0
                stock_valuation.fal_total_mrp_cost = 0.0
                stock_valuation.fal_total_unit_cost = 0.0
                if (
                    stock_valuation.stock_move_id.production_id
                    and stock_valuation.stock_move_id.production_id.state == "done"
                ):
                    production_order = stock_valuation.stock_move_id.production_id
                    stock_valuation.fal_total_component_cost = (
                        production_order.fal_total_component_cost
                    )
                    stock_valuation.fal_total_operation_cost = (
                        production_order.fal_total_operation_cost
                    )
                    stock_valuation.fal_total_mrp_cost = (
                        production_order.fal_total_mrp_cost
                    )
                    stock_valuation.fal_total_unit_cost = (
                        production_order.fal_total_unit_cost
                    )
