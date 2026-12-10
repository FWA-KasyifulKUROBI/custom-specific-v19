# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _, Command
from odoo.exceptions import UserError
from odoo.osv.expression import AND
from odoo.tools.float_utils import float_compare, float_is_zero, float_round
import logging

_logger = logging.getLogger(__name__)


class ManufacturingOrder(models.Model):
    _inherit = "mrp.production"

    def _get_mo_all_pickings(self):
        self.ensure_one()
        pickings = self.env["stock.picking"]
        if hasattr(self, "move_raw_ids"):
            pickings |= self.move_raw_ids.mapped("move_orig_ids.picking_id")
            pickings |= self.move_raw_ids.mapped("picking_id")
        return pickings.filtered(
            lambda p: p.picking_type_id.code != "outgoing"
            and p.location_dest_id.usage != "customer"
        )

    # Odoo Super Override => Auto Done Backorder MO
    def button_mark_done(self):
        res = super(ManufacturingOrder, self).button_mark_done()
        for r in self:
            if (
                "procurement.group" in self.env
                and hasattr(r, "procurement_group_id")
                and r.procurement_group_id
                and hasattr(r.procurement_group_id, "mrp_production_ids")
            ):
                sibling_mos = r.procurement_group_id.mrp_production_ids
            else:
                sale = getattr(r, "x_studio_dotation", False) or (
                    r.sale_line_id.order_id if r.sale_line_id else False
                )
                if sale:
                    if hasattr(self.env["mrp.production"], "x_studio_dotation"):
                        sibling_mos = self.env["mrp.production"].search(
                            [
                                "|",
                                ("x_studio_dotation", "=", sale.id),
                                ("sale_line_id.order_id", "=", sale.id),
                            ]
                        )
                    else:
                        sibling_mos = self.env["mrp.production"].search(
                            [("sale_line_id.order_id", "=", sale.id)]
                        )
                elif r.origin:
                    sibling_mos = self.env["mrp.production"].search(
                        [("origin", "like", r.origin)]
                    )
                else:
                    sibling_mos = r

            all_r_pickings = r._get_mo_all_pickings()
            if r.state == "done" and all_r_pickings.filtered(lambda a: a.batch_id):
                childs = sibling_mos.filtered(
                    lambda a: a.state in ("to_close", "confirmed")
                )
                childs_to_mark_as_done = self.env["mrp.production"]
                for child in childs:
                    if child.state != "done":
                        childs_to_mark_as_done |= child

                if childs_to_mark_as_done:
                    pick_component = r.check_pick_component_qty()
                    remain_comsumed = dict(pick_component)
                    done_mos = sibling_mos.filtered(lambda m: m.state == "done")
                    for done_mo in done_mos:
                        for mvr in done_mo.move_raw_ids:
                            if mvr.product_id.id not in pick_component:
                                continue
                            qty = mvr.quantity or mvr.product_uom_qty or (done_mo.product_qty if hasattr(done_mo, "product_qty") else 1.0)
                            remain_comsumed[mvr.product_id.id] = (
                                remain_comsumed.get(mvr.product_id.id, 0) - qty
                            )

                    child_ready_to_done = self.env["mrp.production"]
                    for child_mo in childs_to_mark_as_done:
                        checking_stock = []
                        temp_consumed = {}
                        for mvr in child_mo.move_raw_ids:
                            is_storable = (
                                getattr(mvr.product_id, "is_storable", False)
                                or mvr.product_id.type == "product"
                            )
                            if not is_storable:
                                checking_stock.append(True)
                                continue
                            qty = mvr.product_uom_qty or mvr.quantity or (child_mo.product_qty if hasattr(child_mo, "product_qty") else 1.0)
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
                            child_ready_to_done |= child_mo
                        else:
                            if child_mo.qty_producing > 0:
                                child_mo.qty_producing = 0
                            if hasattr(child_mo, "lot_producing_ids") and child_mo.lot_producing_ids:
                                child_mo.lot_producing_ids = [(5, 0, 0)]
                            if hasattr(child_mo, "lot_producing_id") and child_mo.lot_producing_id:
                                child_mo.lot_producing_id = False

                    if child_ready_to_done:
                        lot_reference_pairs = []
                        for child_mo in child_ready_to_done:
                            if child_mo.product_id.tracking == "serial":
                                lot = (
                                    child_mo.lot_producing_ids[:1]
                                    if hasattr(child_mo, "lot_producing_ids")
                                    and child_mo.lot_producing_ids
                                    else getattr(child_mo, "lot_producing_id", False)
                                )
                                if not lot:
                                    try:
                                        child_mo.action_generate_serial()
                                    except Exception:
                                        pass
                                    fields_to_inv = [
                                        f
                                        for f in ["lot_producing_ids", "lot_producing_id"]
                                        if f in child_mo._fields
                                    ]
                                    if fields_to_inv:
                                        child_mo.invalidate_recordset(fields_to_inv)
                                    lot = (
                                        child_mo.lot_producing_ids[:1]
                                        if hasattr(child_mo, "lot_producing_ids")
                                        and child_mo.lot_producing_ids
                                        else getattr(child_mo, "lot_producing_id", False)
                                    )
                                if not lot:
                                    next_sn = self.env["stock.lot"]._get_next_serial(
                                        child_mo.company_id, child_mo.product_id
                                    )
                                    lot = self.env["stock.lot"].create(
                                        {
                                            "name": next_sn
                                            or f"LOT-{child_mo.product_id.name[:5]}-01",
                                            "product_id": child_mo.product_id.id,
                                            "company_id": child_mo.company_id.id,
                                        }
                                    )
                                    if hasattr(child_mo, "lot_producing_ids"):
                                        child_mo.lot_producing_ids = lot
                                    if hasattr(child_mo, "lot_producing_id"):
                                        child_mo.lot_producing_id = lot
                            elif child_mo.product_id.tracking == "lot":
                                lot = (
                                    child_mo.lot_producing_ids[:1]
                                    if hasattr(child_mo, "lot_producing_ids")
                                    and child_mo.lot_producing_ids
                                    else getattr(child_mo, "lot_producing_id", False)
                                )
                                if not lot:
                                    existing_lot = self.env["stock.lot"].search(
                                        [
                                            ("product_id", "=", child_mo.product_id.id),
                                            ("company_id", "=", child_mo.company_id.id),
                                        ],
                                        limit=1,
                                    )
                                    if existing_lot:
                                        lot = existing_lot
                                    else:
                                        next_sn = self.env["stock.lot"]._get_next_serial(
                                            child_mo.company_id, child_mo.product_id
                                        )
                                        lot = self.env["stock.lot"].create(
                                            {
                                                "name": next_sn
                                                or f"LOT-{child_mo.product_id.name[:5]}-01",
                                                "product_id": child_mo.product_id.id,
                                                "company_id": child_mo.company_id.id,
                                            }
                                        )
                                    if hasattr(child_mo, "lot_producing_ids"):
                                        child_mo.lot_producing_ids = lot
                                    if hasattr(child_mo, "lot_producing_id"):
                                        child_mo.lot_producing_id = lot

                            lot = (
                                child_mo.lot_producing_ids[:1]
                                if hasattr(child_mo, "lot_producing_ids")
                                and child_mo.lot_producing_ids
                                else getattr(child_mo, "lot_producing_id", False)
                            )
                            if lot:
                                lot_reference_pairs.append((lot.id, child_mo.name))

                        if lot_reference_pairs:
                            self.unlink_duplicate_finish_sml(lot_reference_pairs)

                        for child_mo in child_ready_to_done:
                            child_mo._set_qty_producing()
                            for mvr in child_mo.move_raw_ids.filtered(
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
                            child_ready_to_done.with_context(
                                skip_consumption=True, skip_backorder=True
                            ).button_mark_done()
                        except Exception as e:
                            _logger.warning("Auto Done MO button_mark_done error: %s", e)

                        still_open = child_ready_to_done.filtered(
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

            sale = getattr(r, "x_studio_dotation", False) or (
                r.sale_line_id.order_id if r.sale_line_id else False
            )
            if sale:
                all_done = (sibling_mos | r).filtered(lambda m: m.state == "done")
                if all_done:
                    r._ensure_mo_output_linked_to_delivery(sale, all_done)
        return res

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

    def _get_backorder_mo_vals(self):
        res = super()._get_backorder_mo_vals()
        if hasattr(self, "x_studio_dotation") and self.x_studio_dotation:
            res["x_studio_dotation"] = self.x_studio_dotation.id
        return res

    def _split_productions(
        self, amounts=False, cancel_remaining_qty=False, set_consumed_qty=False
    ):
        productions = super()._split_productions(
            amounts=amounts,
            cancel_remaining_qty=cancel_remaining_qty,
            set_consumed_qty=set_consumed_qty,
        )
        return productions

    def _link_production_to_sale_delivery(self, sale, productions):
        if not sale or not productions:
            return
        try:
            candidate_moves = sale.picking_ids.move_ids.filtered(
                lambda m: m.product_id in productions.mapped("product_id")
                and m.state not in ("done", "cancel")
            )
            if not candidate_moves:
                return

            for production in productions:
                finish_moves = production.move_finished_ids.filtered(
                    lambda m: m.product_id == production.product_id
                    and m.state not in ("cancel",)
                )
                if not finish_moves:
                    continue

                target_moves = candidate_moves.filtered(
                    lambda m: m.product_id == production.product_id
                    and m.location_id == production.location_dest_id
                )
                if not target_moves:
                    target_moves = candidate_moves.filtered(
                        lambda m: m.product_id == production.product_id
                        and m.picking_type_id.code == "outgoing"
                    )
                if not target_moves:
                    target_moves = candidate_moves.filtered(
                        lambda m: m.product_id == production.product_id
                    )

                for dm in target_moves:
                    missing_fms = finish_moves - dm.move_orig_ids
                    if missing_fms:
                        dm.write({"move_orig_ids": [Command.link(fm.id) for fm in missing_fms]})
                    missing_dms = target_moves - finish_moves.mapped("move_dest_ids")
                    if missing_dms:
                        finish_moves.write({"move_dest_ids": [Command.link(d.id) for d in missing_dms]})
                    if dm.procure_method != "make_to_order":
                        dm.write({"procure_method": "make_to_order"})
        except Exception as e:
            _logger.warning("[Auto Done MO] _link_production_to_sale_delivery exception: %s", e)

    def _ensure_mo_output_linked_to_delivery(self, sale, done_mos):
        if not sale or not done_mos:
            return
        try:
            self._link_production_to_sale_delivery(sale, done_mos)

            produced_lots = (
                done_mos.mapped("lot_producing_ids")
                | done_mos.mapped("move_finished_ids.move_line_ids.lot_id")
            ).filtered(lambda l: bool(l))
            if not produced_lots:
                return

            candidate_moves = sale.picking_ids.move_ids.filtered(
                lambda m: m.product_id in done_mos.mapped("product_id")
                and m.state not in ("done", "cancel")
            )
            if not candidate_moves:
                return

            for mo in done_mos:
                mo_lots = (
                    mo.lot_producing_ids
                    | mo.move_finished_ids.move_line_ids.lot_id
                ).filtered(lambda l: bool(l))
                if not mo_lots:
                    continue

                target_moves = candidate_moves.filtered(
                    lambda m: m.product_id == mo.product_id
                    and m.location_id == mo.location_dest_id
                )
                if not target_moves:
                    target_moves = candidate_moves.filtered(
                        lambda m: m.product_id == mo.product_id
                        and m.picking_type_id.code == "outgoing"
                    )
                if not target_moves:
                    target_moves = candidate_moves.filtered(
                        lambda m: m.product_id == mo.product_id
                    )

                for dm in target_moves:
                    unrelated_smls = dm.move_line_ids.filtered(
                        lambda ml: ml.lot_id
                        and ml.lot_id not in produced_lots
                        and ml.state not in ("done", "cancel")
                    )
                    if unrelated_smls:
                        unrelated_smls.unlink()

                    try:
                        dm._action_assign()
                    except Exception as e:
                        _logger.warning("[Auto Done MO] _action_assign on move %s failed: %s", dm.display_name, e)

                    for lot in mo_lots:
                        already_reserved = dm.move_line_ids.filtered(
                            lambda ml: ml.lot_id == lot and ml.state not in ("cancel",)
                        )
                        if not already_reserved:
                            empty_sml = dm.move_line_ids.filtered(
                                lambda ml: not ml.lot_id and ml.state not in ("done", "cancel")
                            )
                            if empty_sml:
                                empty_sml[0].write({"lot_id": lot.id, "quantity": 1})
                            else:
                                self.env["stock.move.line"].create({
                                    "move_id": dm.id,
                                    "picking_id": dm.picking_id.id,
                                    "product_id": lot.product_id.id,
                                    "product_uom_id": lot.product_id.uom_id.id,
                                    "quantity": 1,
                                    "lot_id": lot.id,
                                    "location_id": dm.location_id.id,
                                    "location_dest_id": dm.location_dest_id.id,
                                    "picked": True,
                                })
                    dm._recompute_state()
        except Exception as e:
            _logger.warning("[Auto Done MO] _ensure_mo_output_linked_to_delivery exception: %s", e)

    def check_pick_component_qty(self):
        for mo in self:
            sale = getattr(mo, "x_studio_dotation", False) or (
                mo.sale_line_id.order_id if mo.sale_line_id else False
            )
            if not sale:
                return {}
            batches = self.env["stock.picking.batch"]
            if hasattr(sale, "fal_batch_ids") and sale.fal_batch_ids:
                batches |= sale.fal_batch_ids
            if hasattr(sale, "picking_ids"):
                batches |= sale.picking_ids.mapped("batch_id")
            if hasattr(self.env["stock.picking.batch"], "x_studio_sale_order_batch"):
                batches |= self.env["stock.picking.batch"].search(
                    [("x_studio_sale_order_batch", "=", sale.id)]
                )
            if hasattr(self.env["stock.picking.batch"], "sale_id"):
                batches |= self.env["stock.picking.batch"].search(
                    [("sale_id", "=", sale.id)]
                )
            batch_component_ids = batches.filtered(lambda a: a.state == "done")
            move_line_picking_component_ids = (
                batch_component_ids.move_line_ids
                | batch_component_ids.picking_ids.move_line_ids
            )
            product_and_quantity = {}
            for line in move_line_picking_component_ids:
                qty = getattr(line, "quantity", getattr(line, "qty_done", 0))
                if line.product_id and qty:
                    product_and_quantity[line.product_id.id] = (
                        product_and_quantity.get(line.product_id.id, 0) + qty
                    )
            for move in batch_component_ids.picking_ids.move_ids.filtered(
                lambda m: m.state == "done"
            ):
                if move.product_id and move.product_id.id not in product_and_quantity:
                    qty = getattr(move, "quantity", getattr(move, "product_uom_qty", 0))
                    product_and_quantity[move.product_id.id] = qty
            return product_and_quantity
