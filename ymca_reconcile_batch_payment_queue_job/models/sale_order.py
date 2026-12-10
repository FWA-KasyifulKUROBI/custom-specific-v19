# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging

_logger = logging.getLogger(__name__)

# Patch fal_sale_additional_info to avoid redundant attachment generation on every sale order write
try:
    from odoo.addons.fal_sale_additional_info.models import sale as fal_sale

    _original_sale_order_write = fal_sale.SaleOrder.write

    # Cluedoo Super
    def _fal_patched_sale_order_write(self, vals):
        """Fix for fal_sale_additional_info: only process attachment if fal_attachment is explicitly in vals."""
        # Cluedoo start here
        if "fal_attachment" not in vals:
            # Bypass fal_sale_additional_info's attachment loop by delegating to its super
            return super(fal_sale.SaleOrder, self).write(vals)
        # Cluedoo end here
        return _original_sale_order_write(self, vals)

    fal_sale.SaleOrder.write = _fal_patched_sale_order_write
except (ImportError, AttributeError) as err:
    _logger.debug("fal_sale_additional_info not available or SaleOrder not loaded: %s", err)
