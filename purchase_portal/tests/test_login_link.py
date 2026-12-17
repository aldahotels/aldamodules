# Copyright 2026 Commit [Sun]
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The purchase portal no longer logs anybody in from a link."""
from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestLoginLink(HttpCase):
    def test_the_login_by_token_link_is_gone(self):
        partner = self.env["res.partner"].create({"name": "Supplier"})
        partner.signup_prepare()
        response = self.url_open(
            "/portal_purchase_login_by_token/%d?signup_token=%s"
            % (self.env.user.id, partner.signup_token)
        )
        self.assertEqual(response.status_code, 404)
