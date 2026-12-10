# -*- coding: utf-8 -*-
from odoo import fields, models, tools
from odoo.osv import expression
from odoo.tools.query import Query
from odoo.tools import SQL


class CustomerOnTimeDeliveryReport(models.Model):
    _name = "customer.on.time.delivery.report"
    _description = "Customer On-Time Delivery Report"
    _auto = False

    cds_partner_id = fields.Many2one("res.partner", "Customer", readonly=True)
    cds_product_id = fields.Many2one("product.product", "Product", readonly=True)
    cds_category_id = fields.Many2one("product.category", "Product Category", readonly=True)
    cds_date = fields.Datetime("Delivery Date", readonly=True)
    cds_qty_total = fields.Float("Total Quantity", readonly=True)
    cds_qty_on_time = fields.Float("On-Time Quantity", readonly=True)
    cds_on_time_rate = fields.Float("On-Time Customer Rate", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, "customer_on_time_delivery_report")
        self.env.cr.execute(
            """
CREATE OR REPLACE VIEW customer_on_time_delivery_report AS (
    SELECT m.id                        AS id,
           m.date                      AS cds_date,
           m.sale_line_id              AS sale_line_id,
           m.product_id                AS cds_product_id,
           MIN(pc.id)                  AS cds_category_id,
           MIN(so.partner_id)          AS cds_partner_id,
           MIN(m.product_uom_qty)      AS cds_qty_total,
           SUM(CASE
                WHEN (m.state = 'done' and so.fal_date_planned::date >= m.date::date) THEN (ml.quantity / ml_uom.factor * pt_uom.factor)
             ELSE 0
           END)                 AS cds_qty_on_time
    FROM stock_move m
    JOIN sale_order_line sol
        ON sol.id = m.sale_line_id
    JOIN sale_order so
        ON so.id = sol.order_id
    JOIN product_product p
        ON p.id = m.product_id
    JOIN product_template pt
        ON pt.id = p.product_tmpl_id
    JOIN uom_uom pt_uom
        ON pt_uom.id = pt.uom_id
    JOIN product_category pc
        ON pc.id = pt.categ_id
    LEFT JOIN stock_move_line ml
        ON ml.move_id = m.id
    LEFT JOIN uom_uom ml_uom
        ON ml_uom.id = ml.product_uom_id
    WHERE 
        so.state != 'cancel'
    GROUP BY m.id
)
"""
        )

    # Cluedoo Super
    def _read_group_select(self, aggregate_spec, query):
        if aggregate_spec == "cds_on_time_rate:sum":
            # Make a weighted average instead of a simple average for these fields
            sql_expr = SQL(
                "CASE WHEN SUM(cds_qty_total) != 0 THEN SUM(cds_qty_on_time) / SUM(cds_qty_total) * 100 ELSE 100 END"
            )
            return sql_expr
        return super()._read_group_select(aggregate_spec, query)

    # Cluedoo Super
    def _read_group(
        self,
        domain,
        groupby=(),
        aggregates=(),
        having=(),
        offset=0,
        limit=None,
        order=None,
    ):
        if "cds_on_time_rate:sum" in aggregates:
            if not having:
                having = [("cds_qty_total:sum", ">", "0")]
            else:
                having = expression.AND([having, [("cds_qty_total:sum", ">", "0")]])

        return super()._read_group(domain, groupby, aggregates, having, offset, limit, order)

