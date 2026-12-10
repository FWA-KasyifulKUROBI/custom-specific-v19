# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    fal_auto_delivery = fields.Boolean(
        string="Auto Delivery",
        copy=True,
        help="Deliver the product automatically.",
    )
