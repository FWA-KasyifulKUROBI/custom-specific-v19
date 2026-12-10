from collections import defaultdict
from datetime import timedelta
from odoo import fields, models, api


class ResPartner(models.Model):
    _inherit = "res.partner"

    cds_sale_line_ids = fields.One2many(
        "sale.order.line", "partner_id", string="Sales Lines"
    )
    cds_on_time_rate_sales = fields.Float(
        "On-Time Delivery Rate (Sales)",
        compute="_compute_cds_on_time_rate_sales",
        store=True,
        help="Over the past x days, the number of sales orders delivered on time divided by the total number of sales orders.",
    )

    @api.depends(
        "cds_sale_line_ids.qty_delivered",
        "cds_sale_line_ids.date_order",
        "cds_sale_line_ids.product_id",
        "cds_sale_line_ids.order_id.state",
    )
    def _compute_cds_on_time_rate_sales(self):
        date_order_days_delta = int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("sales_stock.on_time_delivery_days", default="365")
        )
        sale_order_lines = self.env["sale.order.line"].search(
            [
                ("partner_id", "in", self.ids),
                (
                    "date_order",
                    ">",
                    fields.Date.today() - timedelta(date_order_days_delta),
                ),
                ("qty_delivered", "!=", 0),
                ("order_id.state", "in", ["sale"]),
                (
                    "product_id",
                    "in",
                    self.env["product.product"]
                    .sudo()
                    ._search([("type", "!=", "service")]),
                ),
            ]
        )
        lines_quantity = defaultdict(lambda: 0)
        moves = self.env["stock.move"].search(
            [("sale_line_id", "in", sale_order_lines.ids), ("state", "=", "done")]
        )
        # Fetch fields from db and put them in cache.
        sale_order_lines.read(
            ["cds_date_planned", "partner_id", "product_uom_qty"], load=""
        )
        moves.read(["sale_line_id", "date"], load="")
        moves = moves.filtered(
            lambda m: m.sale_line_id.cds_date_planned and m.date and m.date.date() <= m.sale_line_id.cds_date_planned.date()
        )
        for move, quantity in zip(moves, moves.mapped("quantity")):
            lines_quantity[move.sale_line_id.id] += quantity
        partner_dict = {}
        # get all ordered
        total_ordered_groups = self.env["stock.move"]._read_group(
            domain=[
                ("partner_id", "in", self.ids),
            ],
            groupby=["partner_id"],
            aggregates=["quantity:sum"],
        )
        ordered_qty_map = {
            partner.id: quantity
            for partner, quantity in total_ordered_groups
        }
        for line in sale_order_lines:
            on_time, ordered = partner_dict.get(line.partner_id, (0, 0))
            ordered += line.product_uom_qty
            on_time += lines_quantity[line.id]
            partner_dict[line.partner_id] = (on_time, ordered)
        seen_partner = self.env["res.partner"]
        for partner, numbers in partner_dict.items():
            seen_partner |= partner
            on_time, ordered = numbers
            ordered = ordered_qty_map.get(partner.id, 0.0)
            partner.cds_on_time_rate_sales = (
                on_time / ordered * 100 if ordered else -1
            )  # use negative number to indicate no data
        (self - seen_partner).cds_on_time_rate_sales = -1

