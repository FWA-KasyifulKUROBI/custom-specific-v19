# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging
import time
import traceback
from odoo import api, fields, models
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
            try:
                records = job.records
                if records and records._name == "account.bank.statement.line":
                    st_lines_to_reset |= records.sudo().exists().filtered("fal_is_reconciling_queue")
            except Exception:
                _logger.warning(
                    "Could not inspect statement line records for job #%s while resetting queue flag",
                    job.id,
                    exc_info=True,
                )

            if job.method_name == "_job_reconcile_batch_payment":
                try:
                    args = job.args or ()
                    batch_id = args[0] if args and isinstance(args[0], int) else False
                    if batch_id:
                        batch = self.env["account.batch.payment"].sudo().browse(batch_id).exists()
                        if batch and batch.fal_is_reconciling_queue:
                            batches_to_reset |= batch
                except Exception:
                    _logger.warning(
                        "Could not inspect batch payment for job #%s while resetting queue flag",
                        job.id,
                        exc_info=True,
                    )

        if st_lines_to_reset:
            st_lines_to_reset.write({"fal_is_reconciling_queue": False})
            self.env["account.bank.statement.line"].flush_model(["fal_is_reconciling_queue"])
        if batches_to_reset:
            batches_to_reset.write({"fal_is_reconciling_queue": False})
            self.env["account.batch.payment"].flush_model(["fal_is_reconciling_queue"])

    # Cluedoo Super
    def button_done(self):
        """Release queued locks and cancel orphaned draft write-off entries on manual Set to 'Done'."""
        res = super().button_done()
        done_jobs = self.filtered(lambda j: j.state == "done")
        if done_jobs:
            done_jobs._fal_reset_reconciling_queue_flags()
            for job in done_jobs:
                move = job._fal_get_write_off_move()
                if not move or not move.exists():
                    continue
                move_sudo = move.sudo().with_company(move.company_id).with_context(
                    tracking_disable=True,
                    mail_create_nolog=True,
                    mail_notrack=True,
                )
                if move_sudo.state == "draft":
                    move_sudo.button_cancel()
            self.env["account.move"].flush_model(["state"])
        return res

    # Cluedoo Super
    def button_cancelled(self):
        """Synchronize linked write-off journal entry to 'cancel' and release queue flags when job is cancelled."""
        res = super().button_cancelled()
        cancelled_jobs = self.filtered(lambda j: j.state == "cancelled")
        if cancelled_jobs:
            cancelled_jobs._fal_reset_reconciling_queue_flags()
            for job in cancelled_jobs:
                move = job._fal_get_write_off_move()
                if not move or not move.exists():
                    continue
                move_sudo = move.sudo().with_company(move.company_id).with_context(
                    tracking_disable=True,
                    mail_create_nolog=True,
                    mail_notrack=True,
                )
                if move_sudo.state == "draft":
                    move_sudo.button_cancel()
                elif move_sudo.state == "posted":
                    if not any(move_sudo.line_ids.mapped("reconciled")):
                        try:
                            move_sudo.button_draft()
                            move_sudo.button_cancel()
                        except Exception:
                            _logger.warning(
                                "Could not auto-cancel posted write-off move %s for cancelled job #%s",
                                move_sudo.name,
                                job.id,
                                exc_info=True,
                            )
            self.env["account.move"].flush_model(["state"])
        return res

    # Cluedoo Super
    def requeue(self):
        """Synchronize linked write-off journal entry back to 'draft' when job is requeued."""
        res = super().requeue()
        for job in self.filtered(lambda j: j.state == "pending"):
            move = job._fal_get_write_off_move()
            if not move or not move.exists():
                continue
            move_sudo = move.sudo().with_company(move.company_id).with_context(
                tracking_disable=True,
                mail_create_nolog=True,
                mail_notrack=True,
            )
            if move_sudo.state == "cancel":
                move_sudo.button_draft()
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
        self.env["queue.job"].flush_model()
        return super()._acquire_one_job()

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
            res = super()._process(commit=commit)
            if self.state == "failed":
                self._fal_reset_reconciling_queue_flags()
                if commit:
                    self.env.cr.commit()
            return res

        # Guard: If this job does NOT use selective-flush reconciliation, call super() immediately!
        if self.method_name not in SELECTIVE_FLUSH_JOB_METHODS and not self.fal_write_off_move_id:
            return super()._process(commit=commit)

        # Specialized processing ONLY for bulk move-line reconciliation jobs:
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

            # Mark job done
            job.set_done()
            self.write({
                "state": "done",
                "date_done": fields.Datetime.now(),
                "exec_time": exec_time,
            })

            # Explicitly flush affected models directly to the database
            self.env["account.move"].flush_model(["state", "name", "posted_before"])
            self.env["account.move.line"].flush_model(["matching_number", "reconciled"])
            self.env["account.partial.reconcile"].flush_model()
            self.env["queue.job"].flush_model()

            # Clear pending computations and dirty flags from memory
            # This prevents cr.commit() -> cr.flush() -> flush_all() from triggering cascading computations & automations
            if hasattr(self.env, "transaction") and self.env.transaction is not None:
                self.env.transaction.clear()
            self.env.cr.commit()
        except Exception as err:
            exec_time = time.time() - t_start
            _logger.exception("Reconciliation Job #%s failed: %s", self.id, err)
            self.write({
                "state": "failed",
                "exc_info": traceback.format_exc(),
                "exec_time": exec_time,
            })
            self.env["queue.job"].flush_model()
            if hasattr(self.env, "transaction") and self.env.transaction is not None:
                self.env.transaction.clear()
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
                return self.JobConfig(*config)
            return self.job_default_config()
        return config
