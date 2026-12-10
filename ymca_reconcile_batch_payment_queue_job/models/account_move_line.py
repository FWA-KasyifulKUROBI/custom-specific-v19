# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging
import time
from odoo import fields, models, _

_logger = logging.getLogger(__name__)


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    # Cluedoo Super
    def action_reconcile(self):
        """Extends action_reconcile to offload large batch reconciliations to queue_job."""
        lines = self.filtered(lambda x: not x.reconciled and (x.balance or x.amount_currency))
        if not lines:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Already Reconciled"),
                    "message": _("All selected journal items are already reconciled."),
                    "type": "warning",
                    "sticky": False,
                },
            }

        threshold = int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("fal_reconcile_move_lines_threshold", 5)
        )

        wizard = self.env["account.reconcile.wizard"].with_context(
            active_model="account.move.line",
            active_ids=lines.ids,
        ).new({})

        # If a write-off is required or partials are forced, the wizard must open for user input
        if wizard.is_write_off_required or wizard.force_partials:
            return wizard._action_open_wizard()

        # If lines count is large and skip_queue_job is not requested, offload to background
        if len(lines) >= threshold and not self.env.context.get("skip_queue_job"):
            job_description = _("Reconcile %(count)s Journal Item(s)", count=len(lines))
            job = lines.with_delay(
                description=job_description,
            )._job_reconcile_move_lines(user_id=self.env.user.id)

            job_record = job.db_record() if hasattr(job, "db_record") else None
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
                        count=len(lines),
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

        return super().action_reconcile()

    def _job_reconcile_move_lines(self, user_id=None, write_off_line_id=None):
        """Asynchronously executes move line reconciliation in the background worker."""
        t_start = time.time()
        user = self.env["res.users"].sudo().browse(user_id) if user_id else self.env.user
        try:
            write_off_line = (
                self.env["account.move.line"].browse(write_off_line_id)
                if write_off_line_id
                else self.env["account.move.line"]
            )
            if write_off_line and write_off_line.exists():
                write_off_move = write_off_line.move_id
                if write_off_move:
                    move_in_company = write_off_move.with_company(write_off_move.company_id).with_context(
                        skip_sale_additional_info=True,
                        tracking_disable=True,
                        mail_create_nolog=True,
                        mail_notrack=True,
                    )
                    if move_in_company.state == "cancel":
                        move_in_company.button_draft()
                    if move_in_company.state == "draft":
                        move_in_company.action_post()

                all_lines = (self | write_off_line).filtered(lambda l: not l.reconciled)
                amls_plan = [[all_lines, write_off_line]]
            else:
                all_lines = self.filtered(lambda l: not l.reconciled)
                amls_plan = [all_lines]

            if all_lines:
                self.env["account.move.line"].with_context(
                    skip_queue_job=True,
                    skip_sale_additional_info=True,
                    tracking_disable=True,
                    mail_create_nolog=True,
                    mail_create_nosubscribe=True,
                    mail_notrack=True,
                )._reconcile_plan(amls_plan)

            # Only flush the reconciliation tables directly.
            # Avoid env.flush_all() which triggers recursive recomputations and automations on unrelated models.
            self.env["account.move"].flush_model(["state", "name", "posted_before"])
            self.env["account.move.line"].flush_model(["matching_number", "reconciled"])
            self.env["account.partial.reconcile"].flush_model()

            total_duration = time.time() - t_start

            success_msg = _(
                "Successfully reconciled %(count)s journal item(s) in %(time).1fs.",
                count=len(self),
                time=total_duration,
            )
            if user:
                user._bus_send(
                    "simple_notification",
                    {
                        "type": "success",
                        "title": _("Reconciliation Completed"),
                        "message": success_msg,
                        "sticky": False,
                    },
                )
        except Exception as e:
            _logger.exception("Background reconciliation failed: %s", e)
            error_msg = _(
                "Failed to reconcile %(count)s journal item(s): %(error)s",
                count=len(self),
                error=str(e),
            )
            if user:
                user._bus_send(
                    "simple_notification",
                    {
                        "type": "danger",
                        "title": _("Reconciliation Failed"),
                        "message": error_msg,
                        "sticky": True,
                    },
                )
            raise
