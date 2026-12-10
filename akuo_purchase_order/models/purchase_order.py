# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    fal_budget = fields.Boolean(
        string="Budget",
        copy=True,
        help="To differentiate if this PO is under budget or not "
             "(used in Approval rule).",
    )

    fal_analytic_account_of_cost_center = fields.Many2one(
        "account.analytic.account",
        string="Cost Center",
        compute="_compute_fal_aa_of_cost_center",
        store=True,
        readonly=True,
        help="Analytic account on the Cost Center plan, taken from the "
             "analytic distribution of the first PO line (used in approval).",
    )

    fal_analytic_account_of_activity = fields.Many2one(
        "account.analytic.account",
        string="Activity",
        compute="_compute_fal_aa_of_activity",
        store=True,
        readonly=True,
        help="Analytic account on the Activity plan, taken from the "
             "analytic distribution of the first PO line (used in approval).",
    )

    fal_analytic_account_of_temporary_project = fields.Many2one(
        "account.analytic.account",
        string="Temporary Project",
        compute="_compute_fal_aa_of_temporary_project",
        store=True,
        readonly=True,
        help="Analytic account on the Temporary Project plan, taken from "
             "the analytic distribution of the first PO line (used in approval).",
    )

    fal_business_opportunity = fields.Many2one(
        "account.analytic.account",
        string="Business Opportunity",
        compute="_compute_fal_business_opportunity",
        store=True,
        readonly=True,
        help="Analytic account on the Business Opportunity plan, taken "
             "from the analytic distribution of the first PO line.",
    )

    def _get_first_line_aa_for_root_plan(self, root_plan_id):
        """Return the analytic account on the given root plan, picked from
        the analytic distribution of the first PO line.

        Replaces the old chain of intermediate Studio fields
        (first PO line -> first analytic distribution -> first analytic
        accounts -> per-plan analytic account) with a single lookup.
        """
        self.ensure_one()
        first_line = self.order_line[:1]
        if not first_line:
            return self.env["account.analytic.account"]
        distribution = first_line.analytic_distribution or {}
        AnalyticAccount = self.env["account.analytic.account"]
        for account_ids in distribution.keys():
            accounts = (
                account_ids.split(",") if "," in account_ids else [account_ids]
            )
            for account in accounts:
                aa = AnalyticAccount.browse(int(account))
                if aa.root_plan_id.id == root_plan_id:
                    return aa
        return AnalyticAccount

    @api.depends("order_line", "order_line.analytic_distribution")
    def _compute_fal_aa_of_cost_center(self):
        # root_plan_id == 1 matches the Cost Center plan in AKUO
        for record in self:
            record.fal_analytic_account_of_cost_center = (
                record._get_first_line_aa_for_root_plan(1)
            )

    @api.depends("order_line", "order_line.analytic_distribution")
    def _compute_fal_aa_of_activity(self):
        # root_plan_id == 4 matches the Activity plan in AKUO
        for record in self:
            record.fal_analytic_account_of_activity = (
                record._get_first_line_aa_for_root_plan(4)
            )

    @api.depends("order_line", "order_line.analytic_distribution")
    def _compute_fal_aa_of_temporary_project(self):
        # root_plan_id == 3 matches the Temporary Project plan in AKUO
        for record in self:
            record.fal_analytic_account_of_temporary_project = (
                record._get_first_line_aa_for_root_plan(3)
            )

    @api.depends("order_line", "order_line.analytic_distribution")
    def _compute_fal_business_opportunity(self):
        # root_plan_id == 2 matches the Business Opportunity plan in AKUO
        for record in self:
            record.fal_business_opportunity = (
                record._get_first_line_aa_for_root_plan(2)
            )
