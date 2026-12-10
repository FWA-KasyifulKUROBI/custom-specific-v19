# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

from odoo import api, fields, models, _


class AccountReconcileWizard(models.TransientModel):
    _inherit = "account.reconcile.wizard"

    # Cluedoo Super
    @api.model
    def default_get(self, fields_list):
        """Filter out already reconciled move lines to avoid UserError."""
        if self.env.context.get("active_model") == "account.move.line" and self.env.context.get("active_ids"):
            amls = self.env["account.move.line"].browse(self.env.context["active_ids"])
            unreconciled_amls = amls.filtered(lambda l: not l.reconciled and (l.balance or l.amount_currency))
            if unreconciled_amls and len(unreconciled_amls) != len(amls):
                self = self.with_context(active_ids=unreconciled_amls.ids)
        return super().default_get(fields_list)

    def _fal_create_draft_write_off(self):
        """Create write-off move in draft state so it is only posted when the queue job succeeds."""
        self.ensure_one()
        partners = self.move_line_ids.partner_id
        partner = partners if len(partners) == 1 else None
        write_off_vals = {
            "journal_id": self.journal_id.id,
            "company_id": self.company_id.id,
            "date": self._get_date_after_lock_date() or self.date,
            "move_type": "entry",
            "checked": not self.to_check,
            "line_ids": self._create_write_off_lines(partner=partner),
        }
        write_off_move = self.env["account.move"].with_context(
            skip_invoice_sync=True,
            skip_invoice_line_sync=True,
        ).create(write_off_vals)
        return write_off_move

    # Cluedoo Super
    def reconcile(self):
        """Extends wizard reconcile to offload large reconciliations to queue_job."""
        threshold = int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("fal_reconcile_move_lines_threshold", 5)
        )
        move_lines_to_reconcile = self.move_line_ids._origin.filtered(lambda l: not l.reconciled)
        if len(move_lines_to_reconcile) < threshold or self.env.context.get("skip_queue_job"):
            return super().reconcile()

        do_transfer = self.is_transfer_required
        do_write_off = self.edit_mode or (self.is_write_off_required and not self.allow_partials)

        if do_transfer:
            transfer_move = self.create_transfer()
            lines_to_transfer = move_lines_to_reconcile.filtered(
                lambda line: line.account_id == self.transfer_from_account_id
            )
            transfer_line_from = transfer_move.line_ids.filtered(
                lambda line: line.account_id == self.transfer_from_account_id
            )
            transfer_line_to = transfer_move.line_ids.filtered(
                lambda line: line.account_id == self.reco_account_id
            )
            (lines_to_transfer + transfer_line_from).reconcile()
            move_lines_to_reconcile = move_lines_to_reconcile - lines_to_transfer + transfer_line_to

        write_off_move = self.env["account.move"]
        write_off_line_id = False
        if do_write_off:
            write_off_move = self._fal_create_draft_write_off()
            write_off_line_to_reconcile = write_off_move.line_ids[0]
            write_off_line_id = write_off_line_to_reconcile.id
            move_lines_to_reconcile += write_off_line_to_reconcile

        job_description = _("Reconcile %(count)s Journal Item(s)", count=len(move_lines_to_reconcile))
        job = move_lines_to_reconcile.with_delay(
            description=job_description,
        )._job_reconcile_move_lines(
            user_id=self.env.user.id,
            write_off_line_id=write_off_line_id,
        )

        job_record = job.db_record() if hasattr(job, "db_record") else None
        if job_record and write_off_move:
            job_record.sudo().write({"fal_write_off_move_id": write_off_move.id})
        action = self.env.ref(
            "ymca_reconcile_batch_payment_queue_job.fal_action_queue_job_batch_payment",
            raise_if_not_found=False,
        )
        action_id = action.id if action else ""

        if job_record and job_record.id:
            job_label = _("[View Job in Queue #%s]") % job_record.id
            job_url = (
                f"/odoo/action-{action_id}/{job_record.id}"
                if action_id
                else f"/odoo/queue.job/{job_record.id}"
            )
        else:
            job_label = _("[View Reconciliation Jobs]")
            job_url = (
                f"/odoo/action-{action_id}"
                if action_id
                else "/odoo/action-queue_job.action_queue_job"
            )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Reconciliation in Progress"),
                "message": _(
                    "Reconciliation of %(count)s journal item(s) is running in the background. %(link)s\nYou will receive a notification once it is completed.",
                    count=len(move_lines_to_reconcile),
                    link="%s",
                ),
                "type": "warning",
                "sticky": True,
                "links": [
                    {
                        "label": job_label,
                        "url": job_url,
                    }
                ],
            },
        }
