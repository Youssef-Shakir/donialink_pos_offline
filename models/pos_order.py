import logging

from odoo import _, api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PosOrder(models.Model):
    _inherit = 'pos.order'

    @api.model
    def sync_from_ui(self, orders):
        """An order made on a device whose session was deleted on the server meanwhile.

        Odoo moves orders of a *closed* session to the open session of the same point of sale,
        but a *deleted* session makes sync_from_ui fail with "Record does not exist" at every
        try: the order never reaches the server and the device can't close its register.
        Give such an order the open session of its point of sale, like Odoo does for closed ones.
        Done here, before _process_order: other modules (pos_online_payment) read the session
        in their own _process_order before ours would run.
        """
        for order in orders:
            self._dl_fix_deleted_session(order)
            self._dl_fix_refunded_lines(order)
        return super().sync_from_ui(orders)

    @api.model
    def _dl_fix_refunded_lines(self, order):
        """Refund of an order paid offline: the device sends the local id of the refunded line
        ("pos.order.line_24" -> 24), which on the server is some other, unrelated line, often of
        another company ("top-secret records" at every try, the refund never syncs).

        The POS also sends the refunded line's uuid (dl_refunded_line_uuid): link by uuid. Without
        it (orders made before this fix), keep the id only if it really looks like the original:
        same product, same company, sold before the refund. Otherwise the refund is saved without
        the link rather than not at all.
        """
        Line = self.env['pos.order.line'].sudo()
        company = False
        if order.get('session_id'):
            company = self.env['pos.session'].sudo().browse(order['session_id']).exists().config_id.company_id
        for command in order.get('lines') or []:
            if not (isinstance(command, (list, tuple)) and len(command) == 3 and command[0] in (0, 1)
                    and isinstance(command[2], dict)):
                continue
            vals = command[2]
            line_uuid = vals.pop('dl_refunded_line_uuid', False)
            refunded_id = vals.get('refunded_orderline_id')
            if not refunded_id and not line_uuid:
                continue
            refunded = Line.browse()
            if line_uuid:
                refunded = Line.search([('uuid', '=', line_uuid)], limit=1)
            if not refunded and refunded_id:
                candidate = Line.browse(refunded_id).exists()
                if (candidate and candidate.product_id.id == vals.get('product_id')
                        and (not company or candidate.company_id == company)
                        and (not order.get('date_order') or str(candidate.order_id.date_order) <= str(order['date_order']))):
                    refunded = candidate
            if refunded and company and refunded.company_id != company:
                refunded = Line.browse()
            if refunded.id != refunded_id:
                _logger.warning(
                    "Order %s: refund line %s pointed to order line %s; %s",
                    order.get('name'), vals.get('uuid'), refunded_id,
                    f"linked to order line {refunded.id} ({refunded.order_id.pos_reference})" if refunded
                    else "the original line isn't on the server, saved without the link",
                )
            vals['refunded_orderline_id'] = refunded.id or False

    @api.model
    def _dl_fix_deleted_session(self, order):
        session_id = order.get('session_id')
        if session_id and not self.env['pos.session'].browse(session_id).exists():
            config_id = order.get('config_id') or self.env.context.get('config_id')
            open_session = self.env['pos.session'].search([
                ('state', 'not in', ('closed', 'closing_control')),
                ('config_id', '=', config_id),
            ], limit=1) if config_id else self.env['pos.session']
            if not open_session:
                raise UserError(_(
                    "The session of order %(order)s no longer exists and this point of sale has no "
                    "open session. Open a session to save the order.", order=order.get('name'),
                ))
            _logger.warning(
                "Session ID %s no longer exists but received order %s (total: %s); saving it in open session %s",
                session_id, order.get('name'), order.get('amount_total'), open_session.name,
            )
            order['session_id'] = open_session.id
