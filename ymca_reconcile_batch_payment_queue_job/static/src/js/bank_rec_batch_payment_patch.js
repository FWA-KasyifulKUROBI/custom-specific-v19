/** @odoo-module **/

import { BankRecButtonList } from "@account_accountant/components/bank_reconciliation/button_list/button_list";
import { BankReconciliationService } from "@account_accountant/components/bank_reconciliation/bank_reconciliation_service";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { BankRecSelectCreateDialog } from "@account_accountant/components/bank_reconciliation/search_dialog/search_dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

patch(BankRecButtonList.prototype, {
    setup() {
        super.setup(...arguments);
        this.notification = useService("notification");
    },

    selectBatchPayment() {
        this.addDialog(SelectCreateDialog, {
            title: _t("Search: Batch Payment"),
            noCreate: true,
            multiSelect: false,
            resModel: "account.batch.payment",
            context: { search_default_journal_id: this.statementLineData.journal_id.id },
            domain: [
                ["state", "!=", "reconciled"],
                ["fal_is_reconciling_queue", "=", false],
            ],
            onSelected: async (batch) => {
                await this.onSelectBatchPayment(batch[0]);
            },
        });
    },

    async onSelectBatchPayment(batchPaymentId) {
        const res = await this.orm.call(
            "account.bank.statement.line",
            "set_batch_payment_bank_statement_line",
            [this.statementLineData.id, batchPaymentId]
        );
        const buttons = [];
        if (res && res.job_id) {
            buttons.push({
                name: _t("View Job in Queue"),
                icon: "fa-external-link",
                onClick: () => {
                    window.open(
                        `/odoo/queue.job/${res.job_id}`,
                        "_blank"
                    );
                },
            });
        }
        this.notification.add(
            _t("The batch payment reconciliation process is running in the background."),
            {
                title: _t("Reconciliation in Progress"),
                type: "warning",
                sticky: true,
                buttons: buttons,
            }
        );
        await this.bankReconciliation.updateHasAvailableBatchPayments(
            this.statementLineData.journal_id.id
        );
        this.props.statementLine.load();
        this.bankReconciliation.reloadChatter();
    },

    reconcileOnReconcileLine() {
        const context = {
            list_view_ref: "account_accountant.view_account_move_line_list_bank_rec_widget",
            search_view_ref: "account_accountant.view_account_move_line_search_bank_rec_widget",
            preferred_aml_value: -this.props.suspenseAccountLine.amount_currency,
            preferred_aml_currency_id: this.props.suspenseAccountLine.currency_id.id,
            ...(this.statementLineData.partner_id
                ? { search_default_partner_id: this.statementLineData.partner_id.id }
                : { search_default_posted: 1 }),
        };

        this.addDialog(
            BankRecSelectCreateDialog,
            {
                title: _t("Search: Journal Items to Match"),
                noCreate: true,
                domain: this.getReconcileButtonDomain(),
                resModel: "account.move.line",
                size: "xl",
                context: context,
                onSelected: async (moveLines) => {
                    const res = await this.orm.call(
                        "account.bank.statement.line",
                        "set_line_bank_statement_line",
                        [this.statementLineData.id, moveLines]
                    );
                    if (res && res.queued) {
                        const buttons = [];
                        if (res.job_id) {
                            buttons.push({
                                name: _t("View Job in Queue"),
                                icon: "fa-external-link",
                                onClick: () => {
                                    window.open(
                                        `/odoo/queue.job/${res.job_id}`,
                                        "_blank"
                                    );
                                },
                            });
                        }
                        this.notification.add(
                            _t("The reconciliation process for %(count)s journal items is running in the background.", {
                                count: moveLines.length,
                            }),
                            {
                                title: _t("Reconciliation in Progress"),
                                type: "warning",
                                sticky: true,
                                buttons: buttons,
                            }
                        );
                    }
                    await this.bankReconciliation.computeReconcileLineCountPerPartnerId(
                        this.env.model.root.records
                    );
                    this.props.statementLine.load();
                    this.bankReconciliation.reloadChatter();
                    this.restoreFocus();
                },
                suspenseAccountLine: this.props.suspenseAccountLine,
                reference: this.statementLineData.payment_ref,
                date: this.statementLineData.date,
            },
            {
                onClose: () => {
                    this.restoreFocus();
                },
            }
        );
    },

    get buttons() {
        if (this.statementLineData && this.statementLineData.fal_is_reconciling_queue) {
            return {};
        }
        return super.buttons;
    },
});

patch(BankReconciliationService.prototype, {
    async updateHasAvailableBatchPayments(journalId) {
        this.hasAvailableBatchPayments.value = !!(await this.orm.searchCount(
            "account.batch.payment",
            [
                ["state", "!=", "reconciled"],
                ["fal_is_reconciling_queue", "=", false],
                ["journal_id", "=", journalId],
            ],
            {
                limit: 1,
            }
        ));
    },
});
