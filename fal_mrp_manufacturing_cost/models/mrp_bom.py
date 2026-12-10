# -*- coding: utf-8 -*-
from odoo import api, fields, models
import logging

_logger = logging.getLogger(__name__)


class MrpBom(models.Model):
    _inherit = "mrp.bom"

    cds_total_material_cost = fields.Float(
        string="Material Cost",
        compute="_compute_material_cost",
        help="Total Cost of Components",
    )
    cds_total_operation_cost = fields.Float(
        string="Operation Cost",
        compute="_compute_operation_cost",
        help="Total Cost of Components",
    )
    cds_unit_operation_cost = fields.Float(
        string="Operation Cost",
        compute="_compute_operation_cost",
        help="Total Cost of Components",
    )

    def _get_subcontracting_line(self, bom, seller, level, bom_quantity):
        ratio_uom_seller = seller.product_uom_id.factor / bom.product_uom_id.factor
        price = seller.currency_id._convert(
            seller.price,
            self.env.company.currency_id,
            (bom.company_id or self.env.company),
            fields.Date.today(),
        )
        return {
            "bom_cost": price / ratio_uom_seller * bom_quantity,
        }

    @api.depends(
        "product_qty",
        "bom_line_ids",
        "bom_line_ids.product_qty",
        "bom_line_ids.product_id",
        "bom_line_ids.product_id.standard_price",
    )
    def _compute_material_cost(self):
        company = self.env.company
        """Recursively compute total material cost for all BoM levels."""

        def _recursive_cost(bom, parent_qty=1, line=False, skip=False):
            """Compute cost recursively to avoid double counting or loops."""
            if not bom:
                return 0.0

            total_cost = 0.0

            # --- Handle Subcontract BoMs ---
            if bom.type == "subcontract":
                seller = False

                # Try to find subcontractor seller
                product = bom.product_id or bom.product_tmpl_id.product_variant_id
                if product:
                    # Odoo uses this to pick the best seller
                    seller = product._select_seller(
                        quantity=parent_qty,
                        uom_id=bom.product_uom_id,
                        params={"subcontractor_ids": bom.subcontractor_ids},
                    )

                    if seller:
                        # Call Odoo internal helper to get subcontract line cost
                        subcontract_line = bom._get_subcontracting_line(
                            bom, seller, 1, parent_qty
                        )
                        total_cost += subcontract_line.get("bom_cost", 0.0)

            # get operation cost, and skip operation cost for parent bom
            operation_cost = 0
            if not skip:
                operation_cost = bom._get_operation_cost() * parent_qty

            total_cost += operation_cost

            if not skip:
                if line:
                    current_quantity = (
                        line.product_uom_id._compute_quantity(
                            parent_qty, bom.product_uom_id
                        )
                        or 0
                    )
                    parent_qty = current_quantity / (bom.product_qty or 1.0)
                else:
                    parent_qty = parent_qty / bom.product_qty

            for line in bom.bom_line_ids:
                if line.child_bom_id:
                    # Recursive call for child BoM, pass down the parent_qty
                    child_cost = _recursive_cost(
                        line.child_bom_id, parent_qty * line.product_qty, line
                    )
                    total_cost += child_cost
                else:
                    # Compute cost for this line
                    price = (
                        line.product_id.uom_id._compute_price(
                            line.product_id.with_company(company).standard_price,
                            line.product_uom_id,
                        )
                        * line.product_qty
                        * parent_qty
                    )  # Multiply by parent quantity
                    total_cost += price
            return company.currency_id.round(total_cost)

        for bom in self:
            bom.cds_total_material_cost = _recursive_cost(bom, skip=True)

    def _get_operation_cost(self):
        cost = 0
        for opt in self.operation_ids:
            product = self.product_id or self.product_tmpl_id.product_variant_id
            if product and opt._skip_operation_line(product):
                continue

            workcenter = opt.workcenter_id
            unit = self.product_uom_id
            # Odoo 19: workcenter._get_expected_duration() and
            # operation._total_cost_per_hour() were removed.
            # Use _get_capacity() for setup/cleanup times (mirrors
            # mrp.routing.workcenter._compute_time_cycle logic) and
            # workcenter.costs_hour directly for the hourly rate.
            (capacity, setup, cleanup) = workcenter._get_capacity(product, unit, self.product_qty or 1)
            duration_expected = (
                setup + cleanup
                + opt.time_cycle * 100 / (workcenter.time_efficiency or 100.0)
            )
            cost += (duration_expected / 60) * workcenter.costs_hour
        return cost

    @api.depends(
        "product_qty",
        "operation_ids",
        "operation_ids.time_cycle",
        "operation_ids.workcenter_id",
        "operation_ids.workcenter_id.time_efficiency",
    )
    def _compute_operation_cost(self):
        for bom in self:
            cost = bom._get_operation_cost()
            bom.cds_unit_operation_cost = cost
            bom.cds_total_operation_cost = cost * bom.product_qty
