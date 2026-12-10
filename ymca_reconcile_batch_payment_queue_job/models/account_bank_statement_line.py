# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging
from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    fal_is_reconciling_queue = fields.Boolean(
        string="Reconciling in Queue",
        default=False,
        copy=False,
        help="Technical field indicating that this bank statement line is being reconciled via background job queue.",
    )

    # Cluedoo Super
    def set_batch_payment_bank_statement_line(self, batch_payment_id):
        self.ensure_one()
        # Allow bypassing queue job if explicitly specified in context
        if self.env.context.get("skip_queue_job"):
            return super().set_batch_payment_bank_statement_line(batch_payment_id)

        batch_payment = self.env["account.batch.payment"].browse(batch_payment_id)
        if not batch_payment.exists():
            raise UserError(_("The selected batch payment does not exist."))

        if self.fal_is_reconciling_queue:
            raise UserError(
                _(
                    "This bank statement line (%s) is already being reconciled in the background queue.",
                    self.payment_ref or self.name or str(self.id),
                )
            )

        if batch_payment.fal_is_reconciling_queue:
            raise UserError(
                _(
                    "Batch payment %s is already being reconciled in the background queue.",
                    batch_payment.name,
                )
            )

        # Set flags to prevent duplicate operations while queue job is pending
        self.write({"fal_is_reconciling_queue": True})
        batch_payment.write({"fal_is_reconciling_queue": True})

        # Post log note on chatter of both records
        enqueue_msg = _(
            "Batch payment %(batch)s reconciliation has been queued for background processing by %(user)s.",
            batch=batch_payment.name,
            user=self.env.user.name,
        )
        self.move_id.message_post(body=enqueue_msg)
        batch_payment.message_post(body=enqueue_msg)

        # Enqueue job to background worker
        job_description = _(
            "Reconcile Batch Payment %(batch)s with Statement Line %(line)s",
            batch=batch_payment.name,
            line=self.payment_ref or self.name or str(self.id),
        )
        job = self.with_delay(
            description=job_description,
        )._job_reconcile_batch_payment(batch_payment.id, user_id=self.env.user.id)

        job_record = job.db_record() if hasattr(job, "db_record") else None
        return {
            "queued": True,
            "job_id": job_record.id if job_record else None,
        }

    def _job_reconcile_batch_payment(self, batch_payment_id, user_id=None):
        """Asynchronously executes batch payment reconciliation in the background worker."""
        self.ensure_one()
        batch_payment = self.env["account.batch.payment"].browse(batch_payment_id)
        user = self.env["res.users"].sudo().browse(user_id) if user_id else self.env.user

        try:
            # Execute standard reconciliation logic with skip_queue_job=True
            super(
                AccountBankStatementLine, self.with_context(skip_queue_job=True)
            ).set_batch_payment_bank_statement_line(batch_payment_id)

            success_msg = _(
                "Batch payment %(batch)s has been successfully reconciled with statement line %(line)s.",
                batch=batch_payment.name,
                line=self.payment_ref or self.name or "",
            )
            self.move_id.message_post(body=success_msg)
            batch_payment.message_post(body=success_msg)

            # Send webclient notification via bus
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
            _logger.exception(
                "Error during background batch payment reconciliation for batch %s",
                batch_payment.name,
            )
            error_msg = _(
                "Failed to reconcile batch payment %(batch)s with statement line %(line)s: %(error)s",
                batch=batch_payment.name,
                line=self.payment_ref or self.name or "",
                error=str(e),
            )
            # Use an isolated database cursor to commit flag reset, chatter note, and bus notification
            # so that user is informed even when this job transaction rolls back.
            try:
                with self.env.registry.cursor() as error_cr:
                    err_env = self.env(cr=error_cr)
                    err_self = err_env["account.bank.statement.line"].browse(self.id)
                    err_batch = err_env["account.batch.payment"].browse(batch_payment.id)
                    err_self.write({"fal_is_reconciling_queue": False})
                    err_batch.write({"fal_is_reconciling_queue": False})
                    err_self.move_id.message_post(body=error_msg)
                    err_batch.message_post(body=error_msg)
                    if user:
                        err_user = err_env["res.users"].browse(user.id)
                        err_user._bus_send(
                            "simple_notification",
                            {
                                "type": "danger",
                                "title": _("Reconciliation Failed"),
                                "message": error_msg,
                                "sticky": True,
                            },
                        )
                    error_cr.commit()
            except Exception as cr_err:
                _logger.exception("Failed to persist error state in new cursor: %s", cr_err)
            raise
        else:
            # On successful completion, reset reconciling flags
            self.write({"fal_is_reconciling_queue": False})
            batch_payment.write({"fal_is_reconciling_queue": False})

    # Cluedoo Super
    def delete_reconciled_line(self, move_line_ids):
        self.ensure_one()
        if self.fal_is_reconciling_queue:
            raise UserError(
                _(
                    "This bank statement line is currently being reconciled in the background. Please wait until the process completes."
                )
            )
        return super().delete_reconciled_line(move_line_ids)

    # Cluedoo Super
    def set_line_bank_statement_line(self, lines):
        self.ensure_one()
        # Allow bypassing queue job if explicitly specified in context
        if self.env.context.get("skip_queue_job"):
            return super().set_line_bank_statement_line(lines)

        if self.fal_is_reconciling_queue:
            raise UserError(
                _(
                    "This bank statement line (%s) is already being reconciled in the background queue.",
                    self.payment_ref or self.name or str(self.id),
                )
            )

        # Normalize line IDs
        if isinstance(lines, models.BaseModel):
            move_lines_ids = lines.ids
        elif isinstance(lines, (int, str)):
            move_lines_ids = [int(lines)]
        elif isinstance(lines, (list, tuple)):
            move_lines_ids = [int(x) for x in lines if x]
        else:
            move_lines_ids = []

        threshold = int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("fal_reconcile_statement_lines_threshold", 5)
        )

        # If below threshold and not forced, execute synchronously
        if len(move_lines_ids) < threshold and not self.env.context.get("force_queue_job"):
            return super().set_line_bank_statement_line(lines)

        # Set flag to prevent duplicate operations while queue job is pending
        self.write({"fal_is_reconciling_queue": True})

        enqueue_msg = _(
            "Reconciliation with %(count)s journal item(s) has been queued for background processing by %(user)s.",
            count=len(move_lines_ids),
            user=self.env.user.name,
        )
        self.move_id.message_post(body=enqueue_msg)

        job_description = _(
            "Reconcile Statement Line %(line)s with %(count)s Journal Item(s)",
            line=self.payment_ref or self.name or str(self.id),
            count=len(move_lines_ids),
        )
        job = self.with_delay(
            description=job_description,
        )._job_reconcile_statement_lines(move_lines_ids, user_id=self.env.user.id)

        job_record = job.db_record() if hasattr(job, "db_record") else None
        return {
            "queued": True,
            "job_id": job_record.id if job_record else None,
        }

    def _job_reconcile_statement_lines(self, move_lines_ids, user_id=None):
        """Asynchronously executes statement line reconciliation with journal items in the background worker."""
        self.ensure_one()
        user = self.env["res.users"].sudo().browse(user_id) if user_id else self.env.user

        try:
            super(
                AccountBankStatementLine, self.with_context(skip_queue_job=True)
            ).set_line_bank_statement_line(move_lines_ids)

            success_msg = _(
                "Statement line %(line)s has been successfully reconciled with %(count)s journal item(s).",
                line=self.payment_ref or self.name or "",
                count=len(move_lines_ids),
            )
            self.move_id.message_post(body=success_msg)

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
            _logger.exception(
                "Error during background journal items reconciliation for statement line %s",
                self.payment_ref or self.name or str(self.id),
            )
            error_msg = _(
                "Failed to reconcile statement line %(line)s with %(count)s journal item(s): %(error)s",
                line=self.payment_ref or self.name or "",
                count=len(move_lines_ids),
                error=str(e),
            )
            try:
                with self.env.registry.cursor() as error_cr:
                    err_env = self.env(cr=error_cr)
                    err_self = err_env["account.bank.statement.line"].browse(self.id)
                    err_self.write({"fal_is_reconciling_queue": False})
                    err_self.move_id.message_post(body=error_msg)
                    if user:
                        err_user = err_env["res.users"].browse(user.id)
                        err_user._bus_send(
                            "simple_notification",
                            {
                                "type": "danger",
                                "title": _("Reconciliation Failed"),
                                "message": error_msg,
                                "sticky": True,
                            },
                        )
                    error_cr.commit()
            except Exception as cr_err:
                _logger.exception("Failed to persist error state in new cursor: %s", cr_err)
            raise
        else:
            self.write({"fal_is_reconciling_queue": False})
