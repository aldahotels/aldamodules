# Copyright 2026 Commit [Sun]
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The signup token of an invitation never opens an account."""
from odoo import Command
from odoo.exceptions import AccessDenied
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestLoginByToken(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.portal_user = users.create(
            {
                "name": "Supplier",
                "login": "supplier@example.org",
                "password": "a-long-enough-passphrase",
                "groups_id": [Command.set([cls.env.ref("base.group_portal").id])],
            }
        )
        cls.internal_user = users.create(
            {
                "name": "Employee",
                "login": "employee@example.org",
                "groups_id": [Command.set([cls.env.ref("base.group_user").id])],
            }
        )
        (cls.portal_user | cls.internal_user).partner_id.signup_prepare()

    def _log_in(self, user, password):
        user.with_user(user)._check_credentials(password, {"interactive": True})

    def test_a_portal_user_does_not_log_in_with_its_token(self):
        with self.assertRaises(AccessDenied):
            self._log_in(self.portal_user, self.portal_user.signup_token)

    def test_an_internal_user_does_not_either(self):
        with self.assertRaises(AccessDenied):
            self._log_in(self.internal_user, self.internal_user.signup_token)

    def test_the_password_still_works(self):
        self._log_in(self.portal_user, "a-long-enough-passphrase")
