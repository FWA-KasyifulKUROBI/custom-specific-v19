from odoo import models, fields , api
#from odoo.exceptions import UserError

import logging
_logger = logging.getLogger(__name__)

class CdpConnectorRracksFetch(models.Model):
    _name = "cdp.connector.rracks.data.fetch"
    _description = "Fetched data"
    _rec_name = "name"

    name = fields.Char(
        string="Name",
        compute="_compute_name",
        readonly=True,
        )
    type = fields.Selection(
        string="Type",
        selection=[
            ("cnal","CNAL"),
            ("boc","BOC"),
            ],
        required=True,
        readonly=True,
        )
    date = fields.Date(
        string="Date",
        readonly=True,
        )
    full_data = fields.Text(
        string="Full Data Fetched",
        readonly=True,
        )
    data = fields.Char(
        string="Data",
        readonly=True,
        )

    @api.depends("date")
    def _compute_name(self):
        for record in self:
            record.name = f"{record.type}-{str(record.date)}"

