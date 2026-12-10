from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    cds_on_time_rate_sales = fields.Float(
        related="partner_id.cds_on_time_rate_sales",
        string="Customer On-Time Delivery Rate",
        readonly=True,
    )


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    cds_date_planned = fields.Datetime(
        related="order_id.fal_date_planned",
        string="Planned Date",
        store=True,
        readonly=False,
    )
    partner_id = fields.Many2one(
        "res.partner",
        related="order_id.partner_id",
        string="Partner",
        readonly=True,
        store=True,
    )
    date_order = fields.Datetime(
        related="order_id.date_order",
        string="Order Date",
        readonly=True,
    )

