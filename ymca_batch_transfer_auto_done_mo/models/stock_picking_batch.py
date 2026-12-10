# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.osv.expression import AND
from odoo.tools.float_utils import float_compare, float_is_zero, float_round
import logging

_logger = logging.getLogger(__name__)


class StockPickingBatch(models.Model):
    _inherit = "stock.picking.batch"

    # Odoo Override => Auto Done MO from Batch Transfer
    def action_done(self):
        if not self.env.context.get("barcode_trigger"):
            for batch in self:
                for move in batch.picking_ids.move_ids.filtered(
                    lambda m: m.state not in ("done", "cancel")
                ):
                    if move.quantity > 0 and not move.picked:
                        move.picked = True
                        move.move_line_ids.filtered(
                            lambda ml: ml.quantity > 0
                        ).picked = True

        res = super(StockPickingBatch, self).action_done()
        for r in self:
            sale = getattr(r, "x_studio_sale_order_batch", False) or getattr(
                r, "sale_id", False
            )
            if r.state == "done" and sale:

                # --- FIX (carryover / stock-out) -----------------------------
                # When the batch is only partially available, the module
                # fal_stock_picking_batch_backorder creates a NEW backorder
                # batch (flagged with fal_batch_backorder_id = this batch) and
                # moves the un-fulfilled transfers into it. Those transfers and
                # their MOs must stay OPEN until that backorder batch is itself
                # validated. We collect them here so the auto-done logic below
                # skips them, otherwise the backorder batch is flipped to
                # "done" and the production orders are wrongly completed.
                carryover_batches = self.env["stock.picking.batch"].search(
                    [("fal_batch_backorder_id", "=", r.id)]
                )
                carryover_picking_ids = set(carryover_batches.picking_ids.ids)

                procurement_groups = (
                    self.env["procurement.group"].search([("sale_id", "in", sale.ids)])
                    if "procurement.group" in self.env
                    else False
                )

                mrp_ids = set()
                if procurement_groups:
                    if hasattr(procurement_groups, "stock_move_ids"):
                        mrp_ids |= set(
                            procurement_groups.stock_move_ids.created_production_id.procurement_group_id.mrp_production_ids.ids
                            if hasattr(procurement_groups, "mrp_production_ids")
                            else []
                        )
                    if hasattr(procurement_groups, "mrp_production_ids"):
                        mrp_ids |= set(procurement_groups.mrp_production_ids.ids)

                # Fallback search for Studio / Direct SO / Origin relations
                if hasattr(self.env["mrp.production"], "x_studio_dotation"):
                    mrp_ids |= set(
                        self.env["mrp.production"]
                        .search([("x_studio_dotation", "in", sale.ids)])
                        .ids
                    )
                mrp_ids |= set(
                    self.env["mrp.production"]
                    .search([("sale_line_id.order_id", "in", sale.ids)])
                    .ids
                )
                mrp_ids |= set(
                    self.env["mrp.production"]
                    .search([("origin", "like", sale.name)])
                    .ids
                )
                if (
                    "procurement.group" in self.env
                    and hasattr(self.env["mrp.production"], "procurement_group_id")
                    and procurement_groups
                ):
                    mrp_ids |= set(
                        self.env["mrp.production"]
                        .search(
                            [("procurement_group_id", "in", procurement_groups.ids)]
                        )
                        .ids
                    )

                all_mos = self.env["mrp.production"].browse(sorted(list(mrp_ids))).filtered(
                    lambda m: m.state not in ("done", "cancel")
                )

                mrp_to_mark_as_done = self.env["mrp.production"]
                for mrp in all_mos:
                    # Optional auto-process component pickings if needed (excludes open batches)
                    self._process_mo_component_pickings(mrp, carryover_picking_ids)
                    mrp_to_mark_as_done |= mrp

                if mrp_to_mark_as_done:
                    pick_component = mrp_to_mark_as_done[0].check_pick_component_qty()
                    remain_comsumed = dict(pick_component)

                    done_mos = (
                        self.env["mrp.production"]
                        .browse(list(mrp_ids))
                        .filtered(lambda m: m.state == "done")
                    )

                    for done_mo in done_mos:
                        for mvr in done_mo.move_raw_ids:
                            if mvr.product_id.id not in pick_component:
                                continue
                            qty = mvr.quantity or mvr.product_uom_qty or (done_mo.product_qty if hasattr(done_mo, "product_qty") else 1.0)
                            remain_comsumed[mvr.product_id.id] = (
                                remain_comsumed.get(mvr.product_id.id, 0) - qty
                            )

                    mo_ready_to_done = self.env["mrp.production"]
                    for mo in mrp_to_mark_as_done:
                        checking_stock = []
                        temp_consumed = {}
                        for mvr in mo.move_raw_ids:
                            is_storable = (
                                getattr(mvr.product_id, "is_storable", False)
                                or mvr.product_id.type == "product"
                            )
                            if not is_storable:
                                checking_stock.append(True)
                                continue
                            qty = mvr.product_uom_qty or mvr.quantity or (mo.product_qty if hasattr(mo, "product_qty") else 1.0)
                            avail = remain_comsumed.get(mvr.product_id.id, 0) - temp_consumed.get(mvr.product_id.id, 0)
                            in_batch = mvr.product_id.id in pick_component
                            if not in_batch:
                                checking_stock.append(False)
                                continue
                            if qty <= avail and qty > 0:
                                temp_consumed[mvr.product_id.id] = temp_consumed.get(mvr.product_id.id, 0) + qty
                                checking_stock.append(True)
                            else:
                                checking_stock.append(False)

                        if all(checking_stock):
                            for pid, q in temp_consumed.items():
                                remain_comsumed[pid] = remain_comsumed.get(pid, 0) - q
                            mo_ready_to_done |= mo
                        else:
                            if mo.qty_producing > 0:
                                mo.qty_producing = 0
                            if hasattr(mo, "lot_producing_ids") and mo.lot_producing_ids:
                                mo.lot_producing_ids = [(5, 0, 0)]
                            if hasattr(mo, "lot_producing_id") and mo.lot_producing_id:
                                mo.lot_producing_id = False

                    if mo_ready_to_done:
                        lot_reference_pairs = []
                        for mo in mo_ready_to_done:
                            is_serial_mass = getattr(mo, "show_serial_mass_produce", False)
                            if is_serial_mass:
                                if mo.product_id.tracking in ("serial", "lot"):
                                    lot = (
                                        mo.lot_producing_ids[:1]
                                        if hasattr(mo, "lot_producing_ids")
                                        and mo.lot_producing_ids
                                        else getattr(mo, "lot_producing_id", False)
                                    )
                                    if not lot:
                                        if "stock.assign.serial" in self.env:
                                            wizard_assign_serial = self.env[
                                                "stock.assign.serial"
                                            ]
                                            next_serial = self.env[
                                                "stock.lot"
                                            ]._get_next_serial(mo.company_id, mo.product_id)
                                            if next_serial:
                                                wizard_vals = {
                                                    "production_id": mo.id,
                                                    "expected_qty": mo.product_qty,
                                                    "next_serial_number": next_serial,
                                                    "next_serial_count": mo.product_qty
                                                    - mo.qty_produced,
                                                }
                                                test_count = mo.product_qty - mo.qty_produced
                                                for i in range(int(test_count) - 1):
                                                    self.env["stock.lot"]._get_next_serial(
                                                        mo.company_id, mo.product_id
                                                    )
                                                execute = wizard_assign_serial.create(
                                                    wizard_vals
                                                )
                                                execute.with_context(
                                                    {"active_ids": mo.id}
                                                ).generate_serial_numbers_production()
                                                execute.with_context(
                                                    {"active_ids": mo.id}
                                                ).apply()
                                        else:
                                            mo.action_generate_serial()
                            else:
                                if mo.product_id.tracking == "serial":
                                    lot = (
                                        mo.lot_producing_ids[:1]
                                        if hasattr(mo, "lot_producing_ids")
                                        and mo.lot_producing_ids
                                        else getattr(mo, "lot_producing_id", False)
                                    )
                                    if not lot:
                                        try:
                                            mo.action_generate_serial()
                                        except Exception:
                                            pass
                                        fields_to_inv = [
                                            f
                                            for f in ["lot_producing_ids", "lot_producing_id"]
                                            if f in mo._fields
                                        ]
                                        if fields_to_inv:
                                            mo.invalidate_recordset(fields_to_inv)
                                        lot = (
                                            mo.lot_producing_ids[:1]
                                            if hasattr(mo, "lot_producing_ids")
                                            and mo.lot_producing_ids
                                            else getattr(mo, "lot_producing_id", False)
                                        )
                                    if not lot:
                                        next_sn = self.env["stock.lot"]._get_next_serial(
                                            mo.company_id, mo.product_id
                                        )
                                        lot = self.env["stock.lot"].create(
                                            {
                                                "name": next_sn
                                                or f"LOT-{mo.product_id.name[:5]}-01",
                                                "product_id": mo.product_id.id,
                                                "company_id": mo.company_id.id,
                                            }
                                        )
                                        if hasattr(mo, "lot_producing_ids"):
                                            mo.lot_producing_ids = lot
                                        if hasattr(mo, "lot_producing_id"):
                                            mo.lot_producing_id = lot
                                elif mo.product_id.tracking == "lot":
                                    lot = (
                                        mo.lot_producing_ids[:1]
                                        if hasattr(mo, "lot_producing_ids")
                                        and mo.lot_producing_ids
                                        else getattr(mo, "lot_producing_id", False)
                                    )
                                    if not lot:
                                        existing_lot = self.env["stock.lot"].search(
                                            [
                                                ("product_id", "=", mo.product_id.id),
                                                ("company_id", "=", mo.company_id.id),
                                            ],
                                            limit=1,
                                        )
                                        if existing_lot:
                                            lot = existing_lot
                                        else:
                                            next_sn = self.env["stock.lot"]._get_next_serial(
                                                mo.company_id, mo.product_id
                                            )
                                            lot = self.env["stock.lot"].create(
                                                {
                                                    "name": next_sn
                                                    or f"LOT-{mo.product_id.name[:5]}-01",
                                                    "product_id": mo.product_id.id,
                                                    "company_id": mo.company_id.id,
                                                }
                                            )
                                        if hasattr(mo, "lot_producing_ids"):
                                            mo.lot_producing_ids = lot
                                        if hasattr(mo, "lot_producing_id"):
                                            mo.lot_producing_id = lot

                            lot = (
                                mo.lot_producing_ids[:1]
                                if hasattr(mo, "lot_producing_ids")
                                and mo.lot_producing_ids
                                else getattr(mo, "lot_producing_id", False)
                            )
                            if lot:
                                lot_reference_pairs.append((lot.id, mo.name))

                        if lot_reference_pairs:
                            self.unlink_duplicate_finish_sml(lot_reference_pairs)

                        for mo in mo_ready_to_done:
                            mo._set_qty_producing()
                            for mvr in mo.move_raw_ids.filtered(
                                lambda m: m.state not in ("done", "cancel")
                            ):
                                if not mvr.quantity:
                                    mvr.quantity = mvr.product_uom_qty
                                mvr.picked = True
                                if mvr.move_line_ids:
                                    for sml in mvr.move_line_ids:
                                        if not sml.quantity:
                                            sml.quantity = (
                                                sml.reserved_uom_qty
                                                or mvr.product_uom_qty
                                            )
                                        sml.picked = True

                        try:
                            mo_ready_to_done.with_context(
                                skip_consumption=True, skip_backorder=True
                            ).button_mark_done()
                        except Exception as e:
                            _logger.warning("Auto Done MO button_mark_done error: %s", e)

                        still_open = mo_ready_to_done.filtered(
                            lambda m: m.state != "done"
                        )
                        if still_open:
                            for mo in still_open:
                                mo._set_qty_producing()
                                mo.move_raw_ids.filtered(
                                    lambda m: m.state not in ("done", "cancel")
                                ).write({
                                    "picked": True,
                                    "quantity": mo.product_qty,
                                })
                                try:
                                    mo.with_context(
                                        skip_consumption=True,
                                        skip_backorder=True,
                                        no_procurement=True,
                                    )._post_inventory(cancel_backorder=True)
                                    mo.write({
                                        "state": "done",
                                        "date_finished": fields.Datetime.now(),
                                        "is_locked": True,
                                    })
                                except Exception as e:
                                    _logger.warning("Auto Done MO force post inventory error for MO %s: %s", mo.name, e)

                # Ensure output is linked and reserved on sale delivery
                mrp_done = (
                    self.env["mrp.production"]
                    .browse(list(mrp_ids))
                    .filtered(lambda x: x.state == "done")
                )
                if mrp_done:
                    mrp_done[0]._ensure_mo_output_linked_to_delivery(sale, mrp_done)

                # Auto Print
                mrp_done = (
                    self.env["mrp.production"]
                    .browse(list(mrp_ids))
                    .filtered(lambda x: x.state == "done")
                )
                group = (
                    mrp_done.mapped("procurement_group_id")
                    if hasattr(mrp_done, "procurement_group_id")
                    and "procurement.group" in self.env
                    else False
                )
                if group:
                    moves = (
                        self.env["stock.move"]
                        .search([("group_id", "in", group.ids)])
                        .ids
                    )
                    pickings = (
                        self.env["stock.move"]
                        .search([("move_orig_ids", "in", moves)])
                        .mapped("picking_id")
                    )
                else:
                    moves = mrp_done.move_finished_ids.ids
                    pickings = (
                        self.env["stock.move"]
                        .search([("move_orig_ids", "in", moves)])
                        .mapped("picking_id")
                    )

                if not pickings and sale:
                    pickings = sale.picking_ids.filtered(
                        lambda a: a.state != "done"
                    )

                # ID hardcoded
                if "printnode.action.button" in self.env:
                    act = self.env["printnode.action.button"].browse(6)
                    if act.exists():
                        try:
                            printer, printer_bin = act._get_action_printer()
                            options = {"bin": printer_bin.name} if printer_bin else {}
                            printer.printnode_print(
                                act.report_id,
                                pickings.filtered(lambda a: a.state != "done"),
                                copies=act.number_of_copies,
                                options=options,
                            )
                        except Exception as e:
                            _logger.warning(
                                "Auto print via PrintNode action button failed: %s", e
                            )
        return res

    def _process_mo_component_pickings(self, mrp, carryover_picking_ids=None):
        for pc in mrp.picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel")
            # --- FIX (carryover / stock-out): never force-validate a transfer
            # that is sitting in an open (non-done) batch, e.g. a carried-over
            # backorder batch. Doing so would flip that batch to "done".
            and not (p.batch_id and p.batch_id.state != "done")
            and (not carryover_picking_ids or p.id not in carryover_picking_ids)
        ):
            pc.action_assign()
            for move in pc.move_ids:
                if not move.move_line_ids:
                    lot = self.env["stock.lot"].search(
                        [("product_id", "=", move.product_id.id)], limit=1
                    )
                    if not lot and move.product_id.tracking != "none":
                        lot = self.env["stock.lot"].create(
                            {
                                "name": f"LOT-{move.product_id.name[:5]}-01",
                                "product_id": move.product_id.id,
                                "company_id": pc.company_id.id,
                            }
                        )
                    self.env["stock.move.line"].create(
                        {
                            "picking_id": pc.id,
                            "move_id": move.id,
                            "product_id": move.product_id.id,
                            "product_uom_id": move.product_uom.id,
                            "quantity": move.product_uom_qty,
                            "lot_id": lot.id if lot else False,
                            "location_id": move.location_id.id,
                            "location_dest_id": move.location_dest_id.id,
                        }
                    )
                else:
                    for ml in move.move_line_ids:
                        qty = getattr(ml, "quantity", 0) or getattr(ml, "qty_done", 0)
                        if not qty:
                            if hasattr(ml, "quantity"):
                                ml.quantity = move.product_uom_qty
                            elif hasattr(ml, "qty_done"):
                                ml.qty_done = move.product_uom_qty
                        if move.product_id.tracking != "none" and not ml.lot_id:
                            lot = self.env["stock.lot"].search(
                                [("product_id", "=", move.product_id.id)], limit=1
                            )
                            if not lot:
                                lot = self.env["stock.lot"].create(
                                    {
                                        "name": f"LOT-{move.product_id.name[:5]}-01",
                                        "product_id": move.product_id.id,
                                        "company_id": pc.company_id.id,
                                    }
                                )
                            ml.lot_id = lot
            try:
                pc.button_validate()
            except Exception as e:
                _logger.warning(
                    "Auto validate component picking %s failed: %s", pc.name, e
                )

    def unlink_duplicate_finish_sml(self, lot_reference_pairs):
        if not lot_reference_pairs:
            return
        for lot_id, ref in lot_reference_pairs:
            smls = self.env["stock.move.line"].search(
                [
                    ("lot_id", "=", lot_id),
                    ("reference", "=", ref),
                    ("state", "!=", "done"),
                ]
            )
            if len(smls) > 1:
                smls_with_links = smls.filtered(
                    lambda ml: ml.move_id.move_dest_ids.picking_id
                    or ml.move_id.move_orig_ids.picking_id
                    or ml.picking_id
                )
                if smls_with_links:
                    smls_to_keep = smls_with_links[:1]
                else:
                    smls_with_qty = smls.filtered(lambda ml: ml.picked or ml.quantity > 0)
                    smls_to_keep = smls_with_qty[:1] if smls_with_qty else smls[:1]

                smls_to_unlink = (smls - smls_to_keep).filtered(
                    lambda ml: not (
                        ml.move_id.move_dest_ids.picking_id
                        or ml.move_id.move_orig_ids.picking_id
                        or ml.picking_id
                    )
                )
                if smls_to_unlink:
                    smls_to_unlink.unlink()
