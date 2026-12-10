from odoo import fields, models, api


class ResCompany(models.Model):
    _inherit = "res.company"

    cds_avg_on_time_rate_customers = fields.Float(
        "Average On-Time Delivery Rate (Customers)",
        compute="_compute_cds_avg_on_time_rate_customers",
    )

    @api.depends("partner_id.cds_on_time_rate_sales")
    def _compute_cds_avg_on_time_rate_customers(self):
        """Calculates the average on-time delivery rate for all customers."""
        # Fetch partners with a positive on-time rate
        partners_with_rate = self.env["res.partner"].search(
            [("cds_on_time_rate_sales", ">", 0)]
        )

        # Gather all on-time rates
        totals_rate = [partner.cds_on_time_rate_sales for partner in partners_with_rate]

        # Calculate the average on-time rate if there are partners with a rate
        total_rate = sum(totals_rate)
        avg_rate = (total_rate / len(totals_rate)) if totals_rate else 0
        for company in self:
            company.cds_avg_on_time_rate_customers = avg_rate

