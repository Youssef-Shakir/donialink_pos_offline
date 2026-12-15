import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PosData } from "@point_of_sale/app/models/data_service";
import { CashMovePopup } from "@point_of_sale/app/navbar/cash_move_popup/cash_move_popup";

/**
 * Cash in / cash out only with the server answering.
 *
 * Odoo queues a cash in/out that can't reach the server and still says "Successfully made a
 * cash out". That queue lives only in memory and is sent again when the server answers:
 * - every try the cashier made while offline is recorded (one cash out became 9);
 * - after an app restart the cash move is gone, and if the register is closed first it is
 *   written into the old, closed session: the current session's cash count misses it.
 *
 * So a cash move is never queued: it is recorded at once or not at all, and the cashier is told.
 */

const CASH_METHOD = "try_cash_in_out";

patch(PosData.prototype, {
    async call(model, method, args = [], kwargs = {}, queue = false) {
        if (model === "pos.session" && method === CASH_METHOD) {
            queue = false;
        }
        return await super.call(model, method, args, kwargs, queue);
    },
});

function notRecorded(pos) {
    pos.dialog.add(AlertDialog, {
        title: _t("Cash in/out needs internet"),
        body: _t(
            "The Odoo server can't be reached, so this cash in/out was NOT recorded. Do it again when the connection is back."
        ),
    });
}

function notConfirmed(pos) {
    pos.dialog.add(AlertDialog, {
        title: _t("Cash in/out not confirmed"),
        body: _t(
            "The connection dropped while sending this cash in/out. When the connection is back, check the cash in/out list of this session before doing it again."
        ),
    });
}

patch(CashMovePopup.prototype, {
    async confirm() {
        if (this.dlBusy) {
            return; // second tap / Enter while the first one is still being sent
        }
        this.dlBusy = true;
        try {
            const monitor = this.pos.donialinkOffline;
            if (monitor) {
                if (!(await monitor.ping())) {
                    monitor.setOffline();
                    notRecorded(this.pos);
                    return;
                }
                monitor.setOnline();
            }
            try {
                return await super.confirm(...arguments);
            } catch (error) {
                if (error instanceof ConnectionLostError) {
                    notConfirmed(this.pos);
                    return;
                }
                throw error;
            }
        } finally {
            this.dlBusy = false;
        }
    },
});
