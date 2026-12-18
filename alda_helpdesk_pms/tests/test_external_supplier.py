# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.tests import Form, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestExternalSupplier(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.supplier = cls.env["res.partner"].create(
            {"name": "Test Repairs", "is_company": True, "supplier_rank": 1}
        )
        cls.team = cls.env["helpdesk.team"].create({"name": "Test Maintenance"})
        cls.ticket = cls.env["helpdesk.ticket"].create(
            {"name": "Broken boiler", "team_id": cls.team.id}
        )

    def test_supplier_cleared_when_not_external(self):
        with Form(self.ticket) as form:
            form.company_external_id = True
            form.external_supplier_id = self.supplier
        self.assertEqual(self.ticket.external_supplier_id, self.supplier)
        with Form(self.ticket) as form:
            form.company_external_id = False
        self.assertFalse(self.ticket.external_supplier_id)

    def test_supplier_created_from_ticket_is_selectable(self):
        Ticket = self.env["helpdesk.ticket"]
        arch = etree.fromstring(Ticket.get_view(view_type="form")["arch"])
        node = arch.xpath("//field[@name='external_supplier_id']")[0]
        supplier = (
            self.env["res.partner"]
            .with_context(**safe_eval(node.get("context")))
            .create({"name": "New Repairs"})
        )
        domain = safe_eval(Ticket._fields["external_supplier_id"].domain)
        self.assertTrue(supplier.is_company)
        self.assertTrue(supplier.filtered_domain(domain))
