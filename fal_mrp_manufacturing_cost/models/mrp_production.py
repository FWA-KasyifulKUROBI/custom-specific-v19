# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools import float_round


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    fal_total_component_cost = fields.Float(
        string="MRP's Components Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="_compute_fal_mrp_cost",
        help="Total Cost of Components",
    )

    fal_total_operation_cost = fields.Float(
        string="MRP's Operations Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="_compute_fal_mrp_cost",
        help="Total Cost of Operation",
    )

    fal_total_mrp_cost = fields.Float(
        string="MRP's Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="_compute_fal_mrp_cost",
        help="Manufacture Total Cost",
    )

    fal_total_unit_cost = fields.Float(
        string="MRP's Unit Cost",
        digits="Product Unit of Measure",
        store=True,
        compute="_compute_fal_mrp_cost",
        help="Total Cost per Unit",
    )

    cds_standard_material_cost_type = fields.Selection(
        [
            ("bom_cost", "Standard Material Cost based on BOM Cost"),
            ("bom_qty", "Standard Material Cost based on BOM Quantity"),
            ("bom_price", "Standard Material Cost based on BOM Price"),
        ],
        string="Standard Material Cost Type",
        default="bom_cost",
    )

    cds_standard_material_cost = fields.Float(
        string="Standard Material Cost", store=True, compute="_compute_standard_cost"
    )

    cds_standard_operation_cost = fields.Float(
        string="Standard Operation Cost", store=True, compute="_compute_standard_cost"
    )

    # -------------------------------------------------------------------------
    # COMPUTE COSTS
    # -------------------------------------------------------------------------

    @api.depends(
        "cds_standard_material_cost_type",
        "product_qty",
        "qty_producing",
        "state",
        "bom_id",
        "bom_id.product_qty",
        "bom_id.cds_total_material_cost",
        "bom_id.cds_total_operation_cost",
        "bom_id.bom_line_ids.product_qty",
        "bom_id.bom_line_ids.product_uom_id",
        "bom_id.bom_line_ids.product_id.standard_price",
        "move_raw_ids.state",
        "move_raw_ids.quantity",
        "move_raw_ids.product_uom_qty",
        "move_raw_ids.product_uom",
        "move_raw_ids.product_id.standard_price",
    )
    def _compute_standard_cost(self):
        for mrp in self:
            material_cost = 0.0
            operation_cost = 0.0

            # Standard Operation Cost on MO = (Operation Cost on BOM / Qty on BOM) x Qty on MO
            if mrp.bom_id and mrp.product_qty:
                bom_qty = mrp.bom_id.product_qty or 1.0
                operation_cost = (
                    mrp.bom_id.cds_total_operation_cost / bom_qty
                ) * mrp.product_qty

            cost_type = mrp.cds_standard_material_cost_type or "bom_cost"

            if cost_type == "bom_qty":
                # Formula (b): (∑BOM Line Qty/BOM Finished Qty x Component Unit Cost) x MO Finished Qty
                if mrp.bom_id and mrp.bom_id.bom_line_ids:
                    bom_qty = mrp.bom_id.product_qty or 1.0
                    cost_per_unit = 0.0
                    for line in mrp.bom_id.bom_line_ids:
                        product = line.product_id.with_company(mrp.company_id)
                        line_qty = line.product_uom_id._compute_quantity(
                            line.product_qty, product.uom_id
                        )
                        cost_per_unit += (line_qty / bom_qty) * product.standard_price
                    mo_qty = (
                        mrp.qty_producing
                        if mrp.state == "done" and mrp.qty_producing
                        else mrp.product_qty
                    )
                    material_cost = cost_per_unit * mo_qty
            elif cost_type == "bom_price":
                # Formula (c): Σ (MOL Consumed Qty × Product Price)
                raw_moves = mrp.move_raw_ids.filtered(
                    lambda m: not m.scrap_id and m.state != "cancel"
                )
                if raw_moves:
                    for move in raw_moves:
                        product = move.product_id.with_company(mrp.company_id)
                        if mrp.state == "done":
                            move_qty = move.quantity if move.state == "done" else 0.0
                        else:
                            move_qty = (
                                move.quantity if move.quantity else move.product_uom_qty
                            )
                        qty_in_prod_uom = move.product_uom._compute_quantity(
                            move_qty, product.uom_id
                        )
                        material_cost += qty_in_prod_uom * product.standard_price
                elif mrp.bom_id and mrp.bom_id.bom_line_ids:
                    # Fallback before moves are created (e.g. newly created draft MO)
                    bom_qty = mrp.bom_id.product_qty or 1.0
                    cost_per_unit = 0.0
                    for line in mrp.bom_id.bom_line_ids:
                        product = line.product_id.with_company(mrp.company_id)
                        line_qty = line.product_uom_id._compute_quantity(
                            line.product_qty, product.uom_id
                        )
                        cost_per_unit += (line_qty / bom_qty) * product.standard_price
                    material_cost = cost_per_unit * mrp.product_qty
            else:
                # Formula (a): (Material Cost on BOM / Qty on BOM) x Qty on MO
                if mrp.bom_id and mrp.product_qty:
                    bom_qty = mrp.bom_id.product_qty or 1.0
                    material_cost = (
                        mrp.bom_id.cds_total_material_cost / bom_qty
                    ) * mrp.product_qty

            mrp.cds_standard_material_cost = material_cost
            mrp.cds_standard_operation_cost = operation_cost

    def button_mark_done(self):
        res = super().button_mark_done()
        for production in self:
            production._compute_standard_cost()
        return res

    @api.depends("state", "workorder_ids.time_ids", "move_raw_ids", "move_finished_ids")
    def _compute_fal_mrp_cost(self):
        """Rebuild MRP cost computation using Odoo 19 stock.move structure."""
        for mo in self:
            mo.fal_total_component_cost = 0.0
            mo.fal_total_operation_cost = 0.0
            mo.fal_total_mrp_cost = 0.0
            mo.fal_total_unit_cost = 0.0

            if mo.state != "done":
                continue

            # ----------------------------
            # 1️⃣ Component (raw material) cost
            # ----------------------------
            component_moves = mo.move_raw_ids.filtered(
                lambda m: m.state == "done" and not m.scrap_id
            )
            total_component_cost = sum(m.value for m in component_moves)

            # ----------------------------
            # 2️⃣ Operation cost
            # ----------------------------
            total_operation_cost = 0.0
            for workorder in mo.workorder_ids:
                # Combine manual and employee costs (if hr times exist)
                duration_hours = workorder.duration / 60.0
                hourly_cost = workorder.costs_hour or workorder.workcenter_id.costs_hour
                base_cost = duration_hours * hourly_cost

                # Add employee productivity costs (if hr integrated)
                emp_cost = sum(
                    (line.duration / 60.0) * getattr(line.employee_id, "hourly_cost", 0)
                    for line in workorder.time_ids
                )
                total_operation_cost += base_cost + emp_cost

            # ----------------------------
            # 3️⃣ Total & Unit cost
            # ----------------------------
            total_cost = total_component_cost + total_operation_cost
            unit_cost = total_cost / mo.product_qty if mo.product_qty else 0.0

            # ----------------------------
            # 4️⃣ Assign to fields
            # ----------------------------
            mo.fal_total_component_cost = total_component_cost
            mo.fal_total_operation_cost = total_operation_cost
            mo.fal_total_mrp_cost = total_cost
            mo.fal_total_unit_cost = float_round(unit_cost, precision_rounding=mo.product_uom_id.rounding)

    # Alias for backward compatibility
    fal_compute_mrp_cost = _compute_fal_mrp_cost
