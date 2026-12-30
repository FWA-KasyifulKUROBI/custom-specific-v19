/**
 * GME LOG - Barcode checks at the scan.
 *
 * On transfers of company GME LOG that have a demand (moves with a demand
 * quantity, e.g. created from a dotation / sale order):
 *   1. a product that is not in the transfer's demand is refused at the scan
 *      (the line is not added);
 *   2. scanning more units of a product than its demand is refused at the scan;
 *   3. a new SN on a chip product that doesn't start with E0 is refused at the scan;
 *   4. products without chip get a temporary SN at each scan of the product,
 *      or at each +1 on a line without SN (real SN on save);
 *   5. an SN of another product, or attributed to another employee, is refused at the scan.
 *      Exception: if the SN of the other product was never used (no move, no
 *      stock), a stock manager can confirm to archive it and use the SN here.
 *
 *   6. on receipts whose operation type uses no serial numbers (Create New and
 *      Use Existing unticked, "No SN" receptions), lines of an SN article are
 *      not grouped on one card: each line has its own card, as for an untracked
 *      (NOSN) article. So after a Put In Pack, the remaining quantity is a new
 *      card and the next parcel doesn't go into the first one.
 *
 * Transfers without demand (e.g. manual receipts) are not affected by 1 and 2.
 * The server-side automated actions of this module stay as a safety net
 * (form view, imports, anything that bypasses the Barcode app).
 */
import BarcodePickingModel from "@stock_barcode/models/barcode_picking_model";
import { patch } from "@web/core/utils/patch";
import { user } from "@web/core/user";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

// ID of company GME LOG (res.company).
const GME_COMPANY_IDS = [3];
// Categories of products without an SN chip (their subcategories included).
// 1645, 1648, 1649, 1653, 1660 = ATR - EPI (bottes, ceinture, chaussure, lunette, gants), added 22/12/2026.
// 1487 = SBC - EPI / KIT DE VOYAGE, added 22/12/2026.
const NO_CHIP_CATEG_IDS = [563, 568, 560, 682, 567, 562, 680, 684, 1484, 1475, 1645, 1648, 1649, 1653, 1660, 1487];
// Temporary SN given at the scan to products without chip; replaced on save
// by the automated action "Create new SN for products without chip".
// Real SN = next number of the product's own sequence (Custom Lot/Serial), as for Airbus V9.
const TEMP_SN_PREFIX = "NC-TMP-";
// Group allowed to archive an unused SN of another product from the scan.
const GME_ARCHIVE_SN_GROUP = "stock.group_stock_manager";

function isFr() {
    return (user.lang || "").startsWith("fr");
}

patch(BarcodePickingModel.prototype, {
    /**
     * No SN receptions: don't group the lines of an SN article on one card.
     * Grouped, the card keeps the parcel's line selected: +qty goes onto the
     * packed line and Put In Pack then puts the first parcel inside a new one.
     */
    lineCannotBeGrouped(line) {
        if (this.record?.picking_type_code === "incoming" && !this.useTrackingNumber) {
            return true;
        }
        return super.lineCannotBeGrouped(...arguments);
    },

    /**
     * Demand of the transfer by product, in the product's UoM:
     * { productId: quantity }. Returns false when the check must not apply.
     */
    _gmeDemandByProduct() {
        if (!this.record || !GME_COMPANY_IDS.includes(this.record.company_id)) {
            return false;
        }
        const demand = {};
        let hasDemand = false;
        for (const moveId of this.record.move_ids || []) {
            const move = this.cache.getRecord("stock.move", moveId);
            if (!move || typeof move.product_uom_qty !== "number" || move.product_uom_qty <= 0) {
                continue;
            }
            const product = this.cache.getRecord("product.product", move.product_id);
            const qty = this._gmeConvert(move.product_uom_qty, move.product_uom, product?.uom_id);
            demand[move.product_id] = (demand[move.product_id] || 0) + qty;
            hasDemand = true;
        }
        return hasDemand ? demand : false;
    },

    _gmeConvert(quantity, fromUom, toUom) {
        const fromId = typeof fromUom === "object" ? fromUom?.id : fromUom;
        const toId = typeof toUom === "object" ? toUom?.id : toUom;
        if (!quantity || !fromId || !toId || fromId === toId) {
            return quantity || 0;
        }
        const from = this.cache.getRecord("uom.uom", fromId);
        const to = this.cache.getRecord("uom.uom", toId);
        if (!from?.factor || !to?.factor) {
            return quantity;
        }
        return (quantity * from.factor) / to.factor;
    },

    /** Quantity already scanned for a product on this transfer, in the product's UoM. */
    _gmeQtyDone(product) {
        let done = 0;
        for (const line of this.currentState.lines) {
            if (line.product_id?.id !== product.id) {
                continue;
            }
            done += this._gmeConvert(line.qty_done || 0, line.product_uom_id, product.uom_id);
        }
        return done;
    },

    _gmeProductLabel(product) {
        return (product.code ? `[${product.code}] ` : "") + product.display_name;
    },

    /**
     * Returns true if adding `addQty` (in `uom`) of `product` must be refused,
     * and shows the error notification.
     */
    _gmeRefuse(product, addQty, uom) {
        const demand = this._gmeDemandByProduct();
        if (!demand || !product) {
            return false;
        }
        const name = this._gmeProductLabel(product);
        if (!(product.id in demand)) {
            const origin = this.record.origin;
            const message = isFr()
                ? origin
                    ? `Le produit ${name} ne fait pas partie de la commande ${origin} et ne peut pas être ajouté.`
                    : `Le produit ${name} ne fait pas partie de ce transfert et ne peut pas être ajouté.`
                : origin
                ? `${name} is not in the sale order ${origin} and can't be added.`
                : `${name} is not in this transfer and can't be added.`;
            this.notification(message, { type: "danger" });
            return true;
        }
        if (!addQty || addQty <= 0) {
            return false;
        }
        const added = this._gmeConvert(addQty, uom || product.uom_id, product.uom_id);
        const done = this._gmeQtyDone(product);
        const allowed = demand[product.id];
        const rounding = this.cache.getRecord("uom.uom", product.uom_id)?.rounding || 0.01;
        if (done + added > allowed + rounding / 2) {
            const message = isFr()
                ? `Quantité trop élevée pour ${name} : ${allowed} prévu(s) sur ce transfert, ${done} déjà scanné(s).`
                : `Too much quantity for ${name}: ${allowed} planned on this transfer, ${done} already scanned.`;
            this.notification(message, { type: "danger" });
            return true;
        }
        return false;
    },

    /** True if the product belongs to a no-chip category (result cached per product). */
    async _gmeIsNoChip(product) {
        this._gmeNoChipCache = this._gmeNoChipCache || {};
        if (!(product.id in this._gmeNoChipCache)) {
            const count = await this.orm.searchCount("product.product", [
                ["id", "=", product.id],
                ["categ_id", "child_of", NO_CHIP_CATEG_IDS],
            ]);
            this._gmeNoChipCache[product.id] = count > 0;
        }
        return this._gmeNoChipCache[product.id];
    },

    /** Temporary SN for a product without chip (renamed on save to the next SN of the product's sequence). */
    _gmeTempSn() {
        const unique = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
        return TEMP_SN_PREFIX + unique.toUpperCase();
    },

    async _parseBarcode(barcode, filters) {
        const result = await super._parseBarcode(...arguments);
        const product = result?.product;
        if (
            product &&
            product.tracking === "serial" &&
            !result.lot &&
            !result.lotName &&
            this.record &&
            GME_COMPANY_IDS.includes(this.record.company_id) &&
            this.canCreateNewLot &&
            (await this._gmeIsNoChip(product))
        ) {
            // No chip to scan: one scan of the product = one unit with a
            // temporary SN, replaced by the real SN when the line is saved.
            result.lotName = this._gmeTempSn();
        }
        return result;
    },

    /**
     * New SN on a chip product (not in the no-chip categories) must start with E0.
     * Returns true (and shows the error) if the SN must be refused.
     */
    async _gmeRefuseSn(product, lotName) {
        if (
            !product ||
            !lotName ||
            product.tracking === "none" ||
            !this.record ||
            !GME_COMPANY_IDS.includes(this.record.company_id) ||
            lotName.startsWith(TEMP_SN_PREFIX) ||
            lotName.toUpperCase().startsWith("E0")
        ) {
            return false;
        }
        if (await this._gmeIsNoChip(product)) {
            return false;
        }
        const name = this._gmeProductLabel(product);
        const message = isFr()
            ? `Numéro de série ${lotName} refusé pour ${name} : un numéro de puce doit commencer par E0.`
            : `Serial number ${lotName} refused for ${name}: a chip number must start with E0.`;
        this.notification(message, { type: "danger" });
        return true;
    },

    /**
     * SN of another product, or attributed to another employee: refused at the scan.
     * Returns true (and shows the error) if the SN must be refused.
     */
    async _gmeRefuseSnOwnership(product, sn, isNewSn = true) {
        if (
            !product ||
            !sn ||
            product.tracking === "none" ||
            !this.record ||
            !GME_COMPANY_IDS.includes(this.record.company_id) ||
            sn.startsWith(TEMP_SN_PREFIX)
        ) {
            return false;
        }
        const fr = isFr();
        // 1. Same SN already scanned on another product in this transfer.
        const otherLine = this.currentState.lines.find(
            (l) => l.product_id?.id !== product.id && this.getlotName(l) === sn
        );
        if (otherLine) {
            const otherName = this._gmeProductLabel(otherLine.product_id);
            this.notification(
                fr
                    ? `Le numéro de série ${sn} est déjà scanné pour ${otherName} sur ce transfert.`
                    : `Serial number ${sn} is already scanned for ${otherName} on this transfer.`,
                { type: "danger" }
            );
            return true;
        }
        // 2. Existing SNs with this name (any product).
        const lots = await this.orm.searchRead(
            "stock.lot",
            [
                ["name", "=", sn],
                ["company_id", "in", [this.record.company_id, false]],
            ],
            ["product_id", "x_studio_companion"]
        );
        // Only for a NEW SN: an existing lot on the line always belongs to the
        // line's product, so a same-named lot on another product doesn't block it.
        const otherLots = isNewSn
            ? lots.filter((l) => l.product_id && l.product_id[0] !== product.id)
            : [];
        if (otherLots.length && (await this._gmeRefuseOtherLots(product, sn, otherLots))) {
            return true;
        }
        // 2b. Same new SN typed on another product in another open transfer
        //     (not validated yet, so no lot exists in Odoo yet).
        const openLines = !isNewSn ? [] : await this.orm.searchRead(
            "stock.move.line",
            [
                ["lot_name", "=", sn],
                ["lot_id", "=", false],
                ["product_id", "!=", product.id],
                ["state", "not in", ["done", "cancel"]],
                ["company_id", "in", [this.record.company_id, false]],
            ],
            ["product_id", "reference"],
            { limit: 1 }
        );
        if (openLines.length) {
            const ol = openLines[0];
            this.notification(
                fr
                    ? `Le numéro de série ${sn} est déjà scanné pour ${ol.product_id[1]} sur le transfert ${ol.reference}.`
                    : `Serial number ${sn} is already scanned for ${ol.product_id[1]} on transfer ${ol.reference}.`,
                { type: "danger" }
            );
            return true;
        }
        // 3. SN attributed to another employee (not checked on receipts / returns).
        if (this.record.picking_type_code !== "incoming") {
            const lot = lots.find((l) => l.product_id && l.product_id[0] === product.id);
            const companion = lot?.x_studio_companion;
            const partner = this.record.partner_id;
            const partnerId = typeof partner === "object" ? partner?.id : partner;
            if (companion && companion[0] !== partnerId) {
                this.notification(
                    fr
                        ? `Le numéro de série ${sn} est attribué en compagnon à ${companion[1]} et ne peut pas être scanné ici.`
                        : `Serial number ${sn} is attributed to employee ${companion[1]} and can't be scanned here.`,
                    { type: "danger" }
                );
                return true;
            }
        }
        return false;
    },

    /** True if the lot has stock moves or stock on hand. */
    async _gmeLotIsUsed(lotId) {
        const moves = await this.orm.searchCount("stock.move.line", [["lot_id", "=", lotId]]);
        if (moves) {
            return true;
        }
        const quants = await this.orm.searchCount("stock.quant", [
            ["lot_id", "=", lotId],
            ["quantity", "!=", 0],
        ]);
        return quants > 0;
    },

    _gmeConfirm(title, body) {
        const dialog = this.dialogService || this.dialog;
        if (!dialog) {
            return Promise.resolve(false);
        }
        return new Promise((resolve) => {
            dialog.add(
                ConfirmationDialog,
                {
                    title,
                    body,
                    confirm: () => resolve(true),
                    cancel: () => resolve(false),
                },
                { onClose: () => resolve(false) }
            );
        });
    },

    /**
     * Same SN name exists on other product(s).
     * - If any of them was used (moves or stock): refused.
     * - If none was ever used: a stock manager can confirm to archive them and
     *   use the SN on this product; anyone else is refused.
     * Returns true if the SN must be refused.
     */
    async _gmeRefuseOtherLots(product, sn, otherLots) {
        const fr = isFr();
        const name = this._gmeProductLabel(product);
        for (const lot of otherLots) {
            if (await this._gmeLotIsUsed(lot.id)) {
                this.notification(
                    fr
                        ? `Le numéro de série ${sn} est déjà utilisé pour le produit ${lot.product_id[1]}.`
                        : `Serial number ${sn} is already used for ${lot.product_id[1]}.`,
                    { type: "danger" }
                );
                return true;
            }
        }
        const others = otherLots.map((l) => l.product_id[1]).join(", ");
        const canArchive = await user.hasGroup(GME_ARCHIVE_SN_GROUP);
        if (!canArchive || !(this.dialogService || this.dialog)) {
            this.notification(
                fr
                    ? `Le numéro de série ${sn} existe pour ${others} mais n'a jamais été utilisé (aucun mouvement, aucun stock). Demandez à un responsable de l'archiver.`
                    : `Serial number ${sn} exists for ${others} but was never used (no move, no stock). Ask a manager to archive it.`,
                { type: "danger" }
            );
            return true;
        }
        const ok = await this._gmeConfirm(
            fr ? "Numéro de série existant" : "Existing serial number",
            fr
                ? `Le numéro de série ${sn} existe pour ${others} mais n'a jamais été utilisé (aucun mouvement, aucun stock). Archiver ce numéro de série et l'utiliser pour ${name} ?`
                : `Serial number ${sn} exists for ${others} but was never used (no move, no stock). Archive it and use it for ${name}?`
        );
        if (!ok) {
            return true;
        }
        await this.orm.write(
            "stock.lot",
            otherLots.map((l) => l.id),
            { active: false }
        );
        this.notification(
            fr
                ? `Numéro de série ${sn} archivé pour ${others}.`
                : `Serial number ${sn} archived for ${others}.`,
            { type: "success" }
        );
        return false;
    },

    async createNewLine(params) {
        const fieldsParams = params?.fieldsParams || {};
        const product = fieldsParams.product_id;
        if (this._gmeRefuse(product, fieldsParams.qty_done, fieldsParams.uom || product?.uom_id)) {
            return false;
        }
        if (!fieldsParams.lot_id && (await this._gmeRefuseSn(product, fieldsParams.lot_name))) {
            return false;
        }
        const snC = fieldsParams.lot_name || fieldsParams.lot_id?.name;
        if (await this._gmeRefuseSnOwnership(product, snC, !fieldsParams.lot_id)) {
            return false;
        }
        return super.createNewLine(...arguments);
    },

    async updateLine(line, args) {
        const addQty = args?.qty_done;
        // Only the lines already on the transfer are checked here: new lines
        // are checked in createNewLine before they are created.
        const isExistingLine =
            line && this.currentState?.lines.some((l) => l.virtual_id === line.virtual_id);
        if (isExistingLine && addQty > 0) {
            const product = line.product_id || args.product_id;
            if (this._gmeRefuse(product, addQty, args.uom || line.product_uom_id)) {
                return;
            }
        }
        // +1 / +2 on a line of a product without chip: one temporary SN per
        // unit, as when the product barcode is scanned. The articles are
        // already picked with the batch, so at the affectation step the user
        // only clicks +1 (or +N), no scan needed. An SN product can't have
        // more than 1 unit per SN, so each unit goes on its own line: first
        // the clicked line if it has no SN yet, then the other lines of the
        // product without SN, then new lines.
        if (
            isExistingLine &&
            addQty > 0 &&
            !args.lot_id &&
            !args.lot_name &&
            this.record &&
            GME_COMPANY_IDS.includes(this.record.company_id) &&
            this.canCreateNewLot
        ) {
            const product = line.product_id || args.product_id;
            if (product?.tracking === "serial") {
                // The +1 button doesn't wait for this method before refreshing
                // the screen. When the category must first be read from the
                // server, the screen is refreshed again at the end (otherwise
                // the change only shows at the next click).
                const known = (this._gmeNoChipCache || {})[product.id];
                const noChip = known !== undefined ? known : await this._gmeIsNoChip(product);
                const refresh = () => {
                    if (typeof this.trigger === "function") {
                        this.trigger("update");
                    }
                };
                if (noChip) {
                    const hasNoSn = (l) => !l.lot_id && !l.lot_name && !(l.qty_done > 0);
                    const free = [];
                    if (hasNoSn(line)) {
                        free.push(line);
                    }
                    for (const l of this.currentState.lines) {
                        if (l !== line && l.product_id?.id === product.id && hasNoSn(l)) {
                            free.push(l);
                        }
                    }
                    const units = Math.max(1, Math.round(addQty));
                    for (let i = 0; i < units; i++) {
                        const target = free.shift();
                        if (target) {
                            await super.updateLine(target, { qty_done: 1, lot_name: this._gmeTempSn() });
                        } else {
                            await super.createNewLine({
                                fieldsParams: {
                                    product_id: product,
                                    qty_done: 1,
                                    lot_name: this._gmeTempSn(),
                                },
                            });
                        }
                    }
                    refresh();
                    return;
                }
                if (known === undefined) {
                    const res = await super.updateLine(...arguments);
                    refresh();
                    return res;
                }
            }
        }
        if (isExistingLine && args?.lot_name && !args.lot_id) {
            const product = line.product_id || args.product_id;
            if (await this._gmeRefuseSn(product, args.lot_name)) {
                return;
            }
        }
        const snU = args?.lot_name || (typeof args?.lot_id === "object" ? args.lot_id?.name : false);
        if (isExistingLine && snU) {
            const product = line.product_id || args.product_id;
            if (await this._gmeRefuseSnOwnership(product, snU, !args.lot_id)) {
                return;
            }
        }
        return super.updateLine(...arguments);
    },
});
