# -*- coding: utf-8 -*-
# Part of Odoo - Cluedoo Edition. Ask Falinwa / Cluedoo representative for full copyright and licensing details.

import logging
import time
import traceback
from odoo import api, fields, models
from odoo.addons.queue_job.job import Job

_logger = logging.getLogger(__name__)

RECONCILIATION_JOB_METHODS = {
    "_job_reconcile_move_lines",
    "_job_action_reconcile_bank_statement_lines",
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

    # Cluedoo Super
    def button_cancelled(self):
        """Synchronize linked write-off journal entry to 'cancel' when job is cancelled."""
        res = super().button_cancelled()
        for job in self.filtered(lambda j: j.state == "cancelled"):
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
            AND method_name IN ('_job_reconcile_move_lines', '_job_action_reconcile_bank_statement_lines', '_job_reconcile_batch_payment')
            AND (date_started IS NULL OR date_started < (now() AT TIME ZONE 'UTC') - interval '3 minutes')
            """
        )
        self.env["queue.job"].flush_model()
        return super()._acquire_one_job()

    # Cluedoo Super
    def _process(self, commit=False):
        """Execute the job. If this is a reconciliation job, use selective flushing to prevent timeout.
        For all other jobs, delegate directly to super()._process to ensure other modules are untouched.
        """
        self.ensure_one()
        # Guard: If this job does NOT belong to our reconciliation module, call super() immediately!
        if self.method_name not in RECONCILIATION_JOB_METHODS and not self.fal_write_off_move_id:
            return super()._process(commit=commit)

        # Specialized processing ONLY for reconciliation jobs of this module:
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
