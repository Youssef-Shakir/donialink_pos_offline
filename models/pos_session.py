import logging

from odoo import _, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PosSession(models.Model):
    _inherit = 'pos.session'

    def try_cash_in_out(self, _type, amount, reason, extras):
        """A cash in/out sent for a session that is closed (or being closed) already.

        Odoo queues a cash in/out made while offline and sends it later, with the session of
        that moment. Sent after the register was closed, it was written into the closed
        session: the current session's cash count missed it. Record it in the open session of
        the same point of sale instead, like Odoo does for orders of a closed session.
        """
        sessions = self.env['pos.session']
        for session in self:
            if session.state not in ('closed', 'closing_control'):
                sessions |= session
                continue
            open_session = self.search([
                ('config_id', '=', session.config_id.id),
                ('state', 'not in', ('closed', 'closing_control')),
            ], limit=1)
            if not open_session:
                raise UserError(_(
                    "Session %(session)s is closed and %(pos)s has no open session. Open a session "
                    "to record this cash in/out.", session=session.name, pos=session.config_id.name,
                ))
            _logger.warning(
                "Cash %s of %s (%s) sent for closed session %s; recorded in open session %s",
                _type, amount, reason, session.name, open_session.name,
            )
            sessions |= open_session
        return super(PosSession, sessions).try_cash_in_out(_type, amount, reason, extras)
