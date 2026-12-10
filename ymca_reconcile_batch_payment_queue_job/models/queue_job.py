# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging
import time
import traceback
from odoo import api, fields, models, _
from odoo.addons.queue_job.job import Job

_logger = logging.getLogger(__name__)

# Only direct move-line bulk reconciliation uses selective flushing + transaction.clear()
# to avoid recursive recomputations across unrelated models.
# Bank statement / batch payment reconciliation jobs must use super()._process()
# so full flush_all() persists statement lines, batch payment state, and queue flags.
SELECTIVE_FLUSH_JOB_METHODS = {
    "_job_reconcile_move_lines",
}

BANK_REC_JOB_METHODS = {
    "_job_reconcile_statement_lines",
    "_job_reconcile_batch_payment",
}

ALL_RECONCILIATION_JOB_METHODS = SELECTIVE_FLUSH_JOB_METHODS | BANK_REC_JOB_METHODS


class QueueJob(models.Model):
    _inherit = "queue.job"

    fal_write_off_move_id = fields.Many2one(
        comodel_name="account.move",
        string="Write-Off Journal Entry",
        readonly=True,
        copy=False,
        help="Write-off journal entry linked to this reconciliation job. "
        "Its state stays synchronized with the job lifecycle (Draft while pending, "
        "Posted when done, Cancelled when job is cancelled, Draft again on requeue).",
    )
    fal_is_reconciliation_job = fields.Boolean(
        string="Is Reconciliation Job",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_is_move_line_job = fields.Boolean(
        string="Is Move Line Reconciliation Job",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_is_bank_rec_job = fields.Boolean(
        string="Is Bank Reconciliation Job",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_reconciled_count = fields.Integer(
        string="Reconciled",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_unreconciled_count = fields.Integer(
        string="Unreconciled",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_statement_line_id = fields.Many2one(
        comodel_name="account.bank.statement.line",
        string="Statement Line",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_statement_line_status = fields.Char(
        string="Statement Line Status",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_batch_payment_id = fields.Many2one(
        comodel_name="account.batch.payment",
        string="Batch Payment",
        compute="_compute_fal_reconciliation_stats",
    )
    fal_batch_payment_status = fields.Char(
        string="Batch Payment Status",
        compute="_compute_fal_reconciliation_stats",
    )

    def _fal_get_move_line_ids(self):
        """Return list of account.move.line IDs linked to a move-line reconciliation job."""
        self.ensure_one()
        if self.method_name != "_job_reconcile_move_lines":
            return []
        try:
            records = self.records
            if records and records._name == "account.move.line":
                return list(records.ids)
        except Exception:
            _logger.warning(
                "[YMCA_QUEUE_JOB] Could not read move line records for job #%s",
                self.id,
                exc_info=True,
            )
        return []

    def _fal_get_bank_rec_targets(self):
        """Return (statement_line, batch_payment) recordsets linked to a bank/batch reconciliation job."""
        self.ensure_one()
        st_line = self.env["account.bank.statement.line"]
        batch = self.env["account.batch.payment"]
        if self.method_name not in BANK_REC_JOB_METHODS:
            return st_line, batch
        try:
            records = self.records
            if records and records._name == "account.bank.statement.line":
                st_line = records.sudo().exists()[:1]
        except Exception:
            _logger.warning(
                "[YMCA_QUEUE_JOB] Could not read statement line record for job #%s",
                self.id,
                exc_info=True,
            )
        if self.method_name == "_job_reconcile_batch_payment":
            try:
                args = self.args or ()
                batch_id = args[0] if args and isinstance(args[0], int) else False
                if batch_id:
                    batch = self.env["account.batch.payment"].sudo().browse(batch_id).exists()
            except Exception:
                _logger.warning(
                    "[YMCA_QUEUE_JOB] Could not read batch payment record for job #%s",
                    self.id,
                    exc_info=True,
                )
        return st_line, batch

    def _fal_get_move_line_counts(self):
        """Return (total, reconciled, unreconciled) counts for a move-line reconciliation job."""
        self.ensure_one()
        line_ids = self._fal_get_move_line_ids()
        if not line_ids:
            return 0, 0, 0
        grouped = self.env["account.move.line"].sudo()._read_group(
            [("id", "in", line_ids)],
            groupby=["reconciled"],
            aggregates=["__count"],
        )
        reconciled = 0
        unreconciled = 0
        for is_reconciled, count in grouped:
            if is_reconciled:
                reconciled += count
            else:
                unreconciled += count
        return reconciled + unreconciled, reconciled, unreconciled

    def _fal_get_reconciliation_summary(self):
        """Build a concise human-readable summary of actual reconciliation state in DB."""
        self.ensure_one()
        if self.method_name == "_job_reconcile_move_lines":
            total, rec_count, unrec_count = self._fal_get_move_line_counts()
            return _(
                "%(rec)s/%(total)s reconciled, %(unrec)s unreconciled",
                rec=rec_count,
                total=total,
                unrec=unrec_count,
            )
        if self.method_name in BANK_REC_JOB_METHODS:
            st_line, batch = self._fal_get_bank_rec_targets()
            parts = []
            if st_line:
                st_status = _("Reconciled") if st_line.is_reconciled else _("Unreconciled")
                parts.append(_("Statement Line #%(id)s: %(status)s", id=st_line.id, status=st_status))
            if batch:
                state_map = dict(batch._fields["state"]._description_selection(self.env))
                batch_state = state_map.get(batch.state, batch.state or "")
                parts.append(_("Batch Payment %(name)s: %(state)s", name=batch.name, state=batch_state))
            return ", ".join(parts) if parts else _("No linked statement line/batch payment found")
        return ""

    def _fal_post_chatter_note(self, message):
        """Post a short audit note in the job chatter without sending emails or subscribing."""
        self.ensure_one()
        if not message:
            return
        try:
            self.sudo().with_context(
                mail_create_nosubscribe=True,
                mail_notify_noemail=True,
            ).message_post(
                body=message,
                subtype_xmlid="mail.mt_note",
            )
        except Exception:
            _logger.warning(
                "[YMCA_QUEUE_JOB] Could not post chatter note on job #%s",
                self.id,
                exc_info=True,
            )

    @api.depends("method_name", "state", "date_done")
    def _compute_fal_reconciliation_stats(self):
        batch_state_map = dict(
            self.env["account.batch.payment"]._fields["state"]._description_selection(self.env)
        )
        for job in self:
            is_move_line = job.method_name == "_job_reconcile_move_lines"
            is_bank_rec = job.method_name in BANK_REC_JOB_METHODS
            job.fal_is_reconciliation_job = is_move_line or is_bank_rec
            job.fal_is_move_line_job = is_move_line
            job.fal_is_bank_rec_job = is_bank_rec
            job.fal_reconciled_count = 0
            job.fal_unreconciled_count = 0
            job.fal_statement_line_id = False
            job.fal_statement_line_status = False
            job.fal_batch_payment_id = False
            job.fal_batch_payment_status = False

            if is_move_line:
                _total, rec_count, unrec_count = job._fal_get_move_line_counts()
                job.fal_reconciled_count = rec_count
                job.fal_unreconciled_count = unrec_count
            elif is_bank_rec:
                st_line, batch = job._fal_get_bank_rec_targets()
                if st_line:
                    job.fal_statement_line_id = st_line.id
                    job.fal_statement_line_status = (
                        _("Reconciled") if st_line.is_reconciled else _("Unreconciled")
                    )
                if batch:
                    job.fal_batch_payment_id = batch.id
                    job.fal_batch_payment_status = batch_state_map.get(batch.state, batch.state or "")

    def action_fal_open_reconciled_lines(self):
        """Open list of journal items from this job that are already reconciled."""
        self.ensure_one()
        line_ids = self._fal_get_move_line_ids()
        return {
            "type": "ir.actions.act_window",
            "name": _("Reconciled Journal Items (Job #%s)", self.id),
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "domain": [("id", "in", line_ids), ("reconciled", "=", True)],
            "context": {"create": False},
        }

    def action_fal_open_unreconciled_lines(self):
        """Open list of journal items from this job that are still unreconciled."""
        self.ensure_one()
        line_ids = self._fal_get_move_line_ids()
        return {
            "type": "ir.actions.act_window",
            "name": _("Unreconciled Journal Items (Job #%s)", self.id),
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "domain": [("id", "in", line_ids), ("reconciled", "=", False)],
            "context": {"create": False},
        }

    def action_fal_open_statement_line(self):
        """Open the linked bank statement line record."""
        self.ensure_one()
        st_line, _batch = self._fal_get_bank_rec_targets()
        if not st_line:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Bank Statement Line"),
            "res_model": "account.bank.statement.line",
            "res_id": st_line.id,
            "view_mode": "form",
        }

    def action_fal_open_batch_payment(self):
        """Open the linked batch payment record."""
        self.ensure_one()
        _st_line, batch = self._fal_get_bank_rec_targets()
        if not batch:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Batch Payment"),
            "res_model": "account.batch.payment",
            "res_id": batch.id,
            "view_mode": "form",
        }

    def _fal_get_write_off_move(self):
        """Return the write-off account.move associated with this job, if any."""
        self.ensure_one()
        if self.fal_write_off_move_id:
            return self.fal_write_off_move_id
        write_off_line_id = (self.kwargs or {}).get("write_off_line_id")
        if write_off_line_id:
            line = self.env["account.move.line"].sudo().browse(write_off_line_id)
            if line.exists() and line.move_id:
                return line.move_id
        return self.env["account.move"]

    def _fal_reset_reconciling_queue_flags(self):
        """Reset fal_is_reconciling_queue on linked bank statement lines and batch payments."""
        st_lines_to_reset = self.env["account.bank.statement.line"]
        batches_to_reset = self.env["account.batch.payment"]

        for job in self:
            if job.method_name not in BANK_REC_JOB_METHODS:
                continue
            st_line, batch = job._fal_get_bank_rec_targets()
            if st_line and st_line.fal_is_reconciling_queue:
                st_lines_to_reset |= st_line
            if batch and batch.fal_is_reconciling_queue:
                batches_to_reset |= batch

        if st_lines_to_reset:
            st_lines_to_reset.write({"fal_is_reconciling_queue": False})
            self.env["account.bank.statement.line"].flush_model(["fal_is_reconciling_queue"])
            _logger.info(
                "[YMCA_QUEUE_JOB] Reset fal_is_reconciling_queue=False on bank statement line(s) %s for job(s) %s",
                st_lines_to_reset.ids,
                self.ids,
            )
        if batches_to_reset:
            batches_to_reset.write({"fal_is_reconciling_queue": False})
            self.env["account.batch.payment"].flush_model(["fal_is_reconciling_queue"])
            _logger.info(
                "[YMCA_QUEUE_JOB] Reset fal_is_reconciling_queue=False on batch payment(s) %s (%s) for job(s) %s",
                batches_to_reset.ids,
                batches_to_reset.mapped("name"),
                self.ids,
            )
        return bool(st_lines_to_reset or batches_to_reset)

    # Cluedoo Super
    def button_done(self):
        """Release queued locks, cancel orphaned draft write-offs, and record clear status on manual Set to 'Done'."""
        res = super().button_done()
        done_jobs = self.filtered(lambda j: j.state == "done")
        if done_jobs:
            _logger.info(
                "[YMCA_QUEUE_JOB] Manual Set to 'Done' on job(s) %s by user %s (id=%s)",
                done_jobs.ids,
                self.env.user.name,
                self.env.user.id,
            )
            for job in done_jobs:
                if job.method_name not in ALL_RECONCILIATION_JOB_METHODS and not job.fal_write_off_move_id:
                    continue
                unlocked = job._fal_reset_reconciling_queue_flags()
                write_off_cancelled = False
                move = job._fal_get_write_off_move()
                if move and move.exists():
                    move_sudo = move.sudo().with_company(move.company_id).with_context(
                        tracking_disable=True,
                        mail_create_nolog=True,
                        mail_notrack=True,
                    )
                    if move_sudo.state == "draft":
                        move_sudo.button_cancel()
                        write_off_cancelled = True
                        _logger.info(
                            "[YMCA_QUEUE_JOB] Auto-cancelled draft write-off move #%s (%s) on manual Done for job #%s",
                            move_sudo.id,
                            move_sudo.name,
                            job.id,
                        )
                summary = job._fal_get_reconciliation_summary()
                extras = []
                if unlocked:
                    extras.append(_("Queue lock released"))
                if write_off_cancelled:
                    extras.append(_("Draft write-off entry cancelled"))
                extra_suffix = f" ({', '.join(extras)})" if extras else ""
                result_msg = _(
                    "Manually set to done by %(user)s — NO reconciliation was executed by this job (Status: %(summary)s).%(extra)s",
                    user=self.env.user.name,
                    summary=summary,
                    extra=extra_suffix,
                )
                job.write({"result": result_msg})
                job._fal_post_chatter_note(result_msg)
            self.env["account.move"].flush_model(["state"])
        return res

    # Cluedoo Super
    def button_cancelled(self):
        """Synchronize linked write-off journal entry to 'cancel', release queue flags, and record status."""
        res = super().button_cancelled()
        cancelled_jobs = self.filtered(lambda j: j.state == "cancelled")
        if cancelled_jobs:
            _logger.info(
                "[YMCA_QUEUE_JOB] Cancelled job(s) %s by user %s (id=%s)",
                cancelled_jobs.ids,
                self.env.user.name,
                self.env.user.id,
            )
            for job in cancelled_jobs:
                if job.method_name not in ALL_RECONCILIATION_JOB_METHODS and not job.fal_write_off_move_id:
                    continue
                unlocked = job._fal_reset_reconciling_queue_flags()
                write_off_cancelled = False
                move = job._fal_get_write_off_move()
                if move and move.exists():
                    move_sudo = move.sudo().with_company(move.company_id).with_context(
                        tracking_disable=True,
                        mail_create_nolog=True,
                        mail_notrack=True,
                    )
                    if move_sudo.state == "draft":
                        move_sudo.button_cancel()
                        write_off_cancelled = True
                        _logger.info(
                            "[YMCA_QUEUE_JOB] Auto-cancelled draft write-off move #%s (%s) for cancelled job #%s",
                            move_sudo.id,
                            move_sudo.name,
                            job.id,
                        )
                    elif move_sudo.state == "posted":
                        if not any(move_sudo.line_ids.mapped("reconciled")):
                            try:
                                move_sudo.button_draft()
                                move_sudo.button_cancel()
                                write_off_cancelled = True
                                _logger.info(
                                    "[YMCA_QUEUE_JOB] Auto-cancelled posted write-off move #%s (%s) for cancelled job #%s",
                                    move_sudo.id,
                                    move_sudo.name,
                                    job.id,
                                )
                            except Exception:
                                _logger.warning(
                                    "[YMCA_QUEUE_JOB] Could not auto-cancel posted write-off move %s for cancelled job #%s",
                                    move_sudo.name,
                                    job.id,
                                    exc_info=True,
                                )
                summary = job._fal_get_reconciliation_summary()
                extras = []
                if unlocked:
                    extras.append(_("Queue lock released"))
                if write_off_cancelled:
                    extras.append(_("Write-off entry cancelled"))
                extra_suffix = f" ({', '.join(extras)})" if extras else ""
                result_msg = _(
                    "Cancelled by %(user)s — NO reconciliation was executed by this job (Status: %(summary)s).%(extra)s",
                    user=self.env.user.name,
                    summary=summary,
                    extra=extra_suffix,
                )
                job.write({"result": result_msg})
                job._fal_post_chatter_note(result_msg)
            self.env["account.move"].flush_model(["state"])
        return res

    # Cluedoo Super
    def requeue(self):
        """Synchronize linked write-off journal entry back to 'draft' and log retry in chatter on requeue."""
        res = super().requeue()
        requeued_jobs = self.filtered(
            lambda j: j.state == "pending"
            and (j.method_name in ALL_RECONCILIATION_JOB_METHODS or j.fal_write_off_move_id)
        )
        if requeued_jobs:
            _logger.info(
                "[YMCA_QUEUE_JOB] Requeued job(s) %s by user %s (id=%s)",
                requeued_jobs.ids,
                self.env.user.name,
                self.env.user.id,
            )
            for job in requeued_jobs:
                move = job._fal_get_write_off_move()
                if move and move.exists():
                    move_sudo = move.sudo().with_company(move.company_id).with_context(
                        tracking_disable=True,
                        mail_create_nolog=True,
                        mail_notrack=True,
                    )
                    if move_sudo.state == "cancel":
                        move_sudo.button_draft()
                        _logger.info(
                            "[YMCA_QUEUE_JOB] Reset cancelled write-off move #%s (%s) to draft on requeue for job #%s",
                            move_sudo.id,
                            move_sudo.name,
                            job.id,
                        )
                job._fal_post_chatter_note(
                    _("Job requeued by %(user)s for retry.", user=self.env.user.name)
                )
            self.env["account.move"].flush_model(["state"])
        return res

    # Cluedoo Super
    @api.model
    def _acquire_one_job(self):
        """Acquire the next job to be run with auto-recovery strictly for orphaned reconciliation jobs."""
        # Auto-recover ONLY orphaned reconciliation jobs from this module abandoned by worker restart/crash
        self.env.cr.execute(
            """
            UPDATE queue_job
            SET state = 'pending'
            WHERE state = 'started'
            AND method_name IN ('_job_reconcile_move_lines', '_job_reconcile_statement_lines', '_job_reconcile_batch_payment')
            AND (date_started IS NULL OR date_started < (now() AT TIME ZONE 'UTC') - interval '15 minutes')
            """
        )
        if self.env.cr.rowcount:
            _logger.warning(
                "[YMCA_QUEUE_JOB] Auto-recovered %s orphaned reconciliation job(s) stuck in 'started' > 15 minutes",
                self.env.cr.rowcount,
            )
        self.env["queue.job"].flush_model()
        return super()._acquire_one_job()

    @staticmethod
    def _fal_extract_error_summary(exc_message, exc_info):
        """Return a concise one-line error description from exc_message or exc_info traceback."""
        if exc_message:
            return exc_message.strip()
        if exc_info:
            lines = [line.strip() for line in exc_info.splitlines() if line.strip()]
            if lines:
                return lines[-1]
        return _("Unknown error")

    # Cluedoo Super
    def _process(self, commit=False):
        """Execute the job.
        - Bulk move-line reconciliation uses selective flushing to prevent timeout from unrelated recomputations.
        - Bank statement / batch payment reconciliation uses standard super()._process() so full flush_all()
          persists all statement line, batch payment, and accounting changes; resets queue flags on failure.
        - All other jobs delegate directly to super()._process().
        """
        self.ensure_one()

        if self.method_name in BANK_REC_JOB_METHODS:
            t_start = time.time()
            _logger.info(
                "[YMCA_QUEUE_JOB] Starting bank/batch reconciliation job #%s (method=%s, commit=%s) via standard full-flush _process",
                self.id,
                self.method_name,
                commit,
            )
            res = super()._process(commit=commit)
            elapsed = time.time() - t_start
            if self.state == "failed":
                _logger.warning(
                    "[YMCA_QUEUE_JOB] Bank/batch reconciliation job #%s (method=%s) ended in 'failed' after %.2fs; resetting queue flags",
                    self.id,
                    self.method_name,
                    elapsed,
                )
                unlocked = self._fal_reset_reconciling_queue_flags()
                summary = self._fal_get_reconciliation_summary()
                err_summary = self._fal_extract_error_summary(self.exc_message, self.exc_info)
                extra = _(" — Queue lock released") if unlocked else ""
                result_msg = _(
                    "Reconciliation FAILED after %(time).2fs: %(error)s (Status: %(summary)s%(extra)s).",
                    time=elapsed,
                    error=err_summary,
                    summary=summary,
                    extra=extra,
                )
                vals = {"result": result_msg}
                if not self.exc_message:
                    vals["exc_message"] = err_summary
                self.write(vals)
                self._fal_post_chatter_note(result_msg)
                if commit:
                    self.env.cr.commit()
            elif self.state == "done":
                summary = self._fal_get_reconciliation_summary()
                result_msg = _(
                    "Auto-reconciled successfully in %(time).2fs (%(summary)s).",
                    time=elapsed,
                    summary=summary,
                )
                self.write({"result": result_msg})
                self._fal_post_chatter_note(result_msg)
                if commit:
                    self.env.cr.commit()
                _logger.info(
                    "[YMCA_QUEUE_JOB] Completed bank/batch reconciliation job #%s (method=%s, state=%s) in %.2fs: %s",
                    self.id,
                    self.method_name,
                    self.state,
                    elapsed,
                    summary,
                )
            return res

        # Guard: If this job does NOT use selective-flush reconciliation, call super() immediately!
        if self.method_name not in SELECTIVE_FLUSH_JOB_METHODS and not self.fal_write_off_move_id:
            return super()._process(commit=commit)

        # Specialized processing ONLY for bulk move-line reconciliation jobs:
        _logger.info(
            "[YMCA_QUEUE_JOB] Starting selective-flush reconciliation job #%s (method=%s, write_off_move_id=%s)",
            self.id,
            self.method_name,
            self.fal_write_off_move_id.id if self.fal_write_off_move_id else False,
        )
        job = Job._load_from_db_record(self)
        job.set_started()
        self.write({
            "state": "started",
            "date_started": fields.Datetime.now(),
        })
        self.env["queue.job"].flush_model()
        if hasattr(self.env, "transaction") and self.env.transaction is not None:
            self.env.transaction.clear()
        self.env.cr.commit()

        t_start = time.time()
        try:
            # Perform the actual job execution directly without _FlushingSavepoint
            job.perform()
            exec_time = time.time() - t_start

            # Flush affected reconciliation models first so live summary reflects committed DB values
            self.env["account.move"].flush_model(["state", "name", "posted_before"])
            self.env["account.move.line"].flush_model(["matching_number", "reconciled"])
            self.env["account.partial.reconcile"].flush_model()

            summary = self._fal_get_reconciliation_summary()
            result_msg = _(
                "Auto-reconciled successfully in %(time).2fs (%(summary)s).",
                time=exec_time,
                summary=summary,
            )

            # Mark job done with clear result
            job.set_done(result=result_msg)
            self.write({
                "state": "done",
                "date_done": fields.Datetime.now(),
                "exec_time": exec_time,
                "result": result_msg,
                "exc_name": False,
                "exc_message": False,
                "exc_info": False,
            })
            self.env["queue.job"].flush_model()

            # Clear pending computations and dirty flags from memory
            # This prevents cr.commit() -> cr.flush() -> flush_all() from triggering cascading computations & automations
            if hasattr(self.env, "transaction") and self.env.transaction is not None:
                self.env.transaction.clear()
            self.env.cr.commit()

            # Post short audit note in a clean lightweight transaction after commit
            self._fal_post_chatter_note(result_msg)
            self.env.cr.commit()

            _logger.info(
                "[YMCA_QUEUE_JOB] Completed selective-flush reconciliation job #%s (method=%s) in %.2fs: %s",
                self.id,
                self.method_name,
                exec_time,
                summary,
            )
        except Exception as err:
            exec_time = time.time() - t_start
            exc_name = type(err).__name__
            exc_message = str(err)
            _logger.exception(
                "[YMCA_QUEUE_JOB] Selective-flush reconciliation job #%s (method=%s) failed after %.2fs: %s",
                self.id,
                self.method_name,
                exec_time,
                err,
            )
            # Clear failed in-memory dirty state before querying current DB summary and recording failure
            if hasattr(self.env, "transaction") and self.env.transaction is not None:
                self.env.transaction.clear()
            self.env.cr.rollback()

            summary = self._fal_get_reconciliation_summary()
            result_msg = _(
                "Reconciliation FAILED after %(time).2fs: %(error)s (Status: %(summary)s).",
                time=exec_time,
                error=exc_message,
                summary=summary,
            )
            self.write({
                "state": "failed",
                "exc_name": exc_name,
                "exc_message": exc_message,
                "exc_info": traceback.format_exc(),
                "result": result_msg,
                "exec_time": exec_time,
            })
            self.env["queue.job"].flush_model()
            if hasattr(self.env, "transaction") and self.env.transaction is not None:
                self.env.transaction.clear()
            self.env.cr.commit()

            self._fal_post_chatter_note(result_msg)
            self.env.cr.commit()
            raise


class QueueJobFunction(models.Model):
    _inherit = "queue.job.function"

    # Cluedoo Super
    def job_config(self, name):
        """Ensure JobConfig namedtuple type is preserved when returned from Redis ORM cache."""
        config = super().job_config(name)
        if isinstance(config, tuple) and not isinstance(config, self.JobConfig):
            if len(config) == len(self.JobConfig._fields):
                _logger.warning(
                    "[YMCA_QUEUE_JOB] Reconstructed JobConfig namedtuple from plain %s (len=%s) for '%s'",
                    type(config).__name__,
                    len(config),
                    name,
                )
                return self.JobConfig(*config)
            _logger.warning(
                "[YMCA_QUEUE_JOB] Unexpected JobConfig tuple len=%s (expected %s) for '%s'; falling back to default config",
                len(config),
                len(self.JobConfig._fields),
                name,
            )
            return self.job_default_config()
        return config
