import { patch } from "@web/core/utils/patch";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { PosOrderLineRefund } from "@point_of_sale/app/models/pos_order_line_refund";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";

/**
 * Refunds offline. The ticket screen keeps the lines to refund in the refunded order's
 * uiState.lineToRefund as PosOrderLineRefund objects, and each one holds all the POS records
 * (`models`). Odoo saves the uiState of every order not on the server yet with JSON.stringify,
 * so refunding an order paid offline failed with "cyclic object value" / "circular structure".
 * Online the refunded order is already on the server and isn't saved, so it never showed.
 *
 * Save only the plain fields, and make PosOrderLineRefund objects again when the order is
 * read back from the device.
 */
patch(PosOrder.prototype, {
    serializeState() {
        const state = super.serializeState(...arguments);
        const lineToRefund = {};
        for (const [uuid, detail] of Object.entries(state.lineToRefund || {})) {
            lineToRefund[uuid] = {
                uuid: detail.uuid,
                line_uuid: detail.line_uuid,
                destination_order_uuid: detail.destination_order_uuid,
                qty: detail.qty,
            };
        }
        return { ...state, lineToRefund };
    },

    setupState(vals) {
        super.setupState(...arguments);
        const lineToRefund = {};
        for (const [uuid, detail] of Object.entries(this.uiState?.lineToRefund || {})) {
            lineToRefund[uuid] =
                detail instanceof PosOrderLineRefund ? detail : new PosOrderLineRefund(detail, this.models);
        }
        this.uiState.lineToRefund = lineToRefund;
    },
});

/**
 * Refunding an order paid offline: its lines only have local ids ("pos.order.line_24") and
 * Odoo sends the refund line's refunded_orderline_id as the number in it (24), which is some
 * other, unrelated line on the server (another shop's: "top-secret records", and the refund
 * never syncs). Send the original line's uuid too; the server links the refund by it.
 */
patch(PosOrderline.prototype, {
    serialize(options = {}) {
        const data = super.serialize(...arguments);
        const refunded = this.refunded_orderline_id;
        if (options.orm && refunded?.uuid) {
            data.dl_refunded_line_uuid = refunded.uuid;
        }
        return data;
    },
});
