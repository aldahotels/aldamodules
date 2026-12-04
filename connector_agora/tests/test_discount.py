# © 2026 Alexandra Suarez <saya.alex20@gmail.com> (Aldamodules)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from .common import AgoraCommon


@tagged("post_install", "-at_install")
class TestAgoraDiscount(AgoraCommon):
    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.tax_included, cls.tax_excluded = cls.env["account.tax"].create(
            [
                {
                    "name": f"Agora 10% included={included}",
                    "amount": 10.0,
                    "type_tax_use": "sale",
                    "price_include": included,
                    "company_id": cls.company.id,
                }
                for included in (True, False)
            ]
        )
        cls.tax_mapping.tax_id = cls.tax_included

    def _import(self, lines, gross, discounts=None, number=1, doc_type=None):
        """Import an invoice; lines are (quantity, unit_price, rate, total)."""
        doc_type = doc_type or ("BasicRefund" if gross < 0 else "BasicInvoice")
        raw = self._raw_invoice("FS807", number, doc_type)
        raw["Totals"] = {"GrossAmount": gross}
        raw["InvoiceItems"] = [
            {
                "Discounts": discounts or {},
                "Lines": [
                    {
                        "Quantity": qty,
                        "UnitPrice": unit,
                        "DiscountRate": rate,
                        "TotalAmount": total,
                        "VatRate": 0.10,
                    }
                    for qty, unit, rate, total in lines
                ],
            }
        ]
        data = self.backend._parse_agora_api_invoice(raw)
        return (
            self.env["agora.account.move"].import_invoice_data(self.backend, data)
        ).odoo_id

    def test_discounts_match_gross_amount(self):
        # (lines, ticket Discounts, GrossAmount, expected Odoo discount %)
        cases = [
            # Real invoice FC239/3375: 100% line discount
            ([(2, 16.0, 1.0, 0.0), (2, 1.8, 1.0, 0.0)], {}, 0.0, [100, 100]),
            ([(2, 10.0, 0.25, 15.0)], {}, 15.0, [25]),
            # Line 50% + ticket 10% are not applied twice: (5 + 20) * 0.9
            (
                [(1, 10.0, 0.5, 5.0), (1, 20.0, 0.0, 20.0)],
                {"DiscountRate": 0.1},
                22.5,
                [50, 0],
            ),
            # Ticket cash discount 3.30 spread over 33.00
            (
                [(1, 11.0, 0.0, 11.0), (1, 22.0, 0.0, 22.0)],
                {"CashDiscount": 3.3},
                29.7,
                [10, 10],
            ),
            ([(-2, 10.0, 0.25, -15.0)], {}, -15.0, [25]),  # refund
            ([(2, 1.5, 0.0, 3.0)], {}, 3.0, [0]),  # no discount: unchanged
        ]
        for number, (lines, discounts, gross, expected) in enumerate(cases, 1):
            with self.subTest(case=number):
                move = self._import(lines, gross, discounts, number)
                self.assertEqual(move.invoice_line_ids.mapped("discount"), expected)
                self.assertAlmostEqual(move.amount_total, abs(gross), places=2)

    def test_discount_vat_excluded(self):
        self.tax_mapping.tax_id = self.tax_excluded
        move = self._import([(2, 10.0, 0.25, 15.0)], 16.5, doc_type="StandardInvoice")
        self.assertEqual(move.invoice_line_ids.discount, 25)
        self.assertAlmostEqual(move.amount_total, 16.5, places=2)

    def test_gross_mismatch_posts_warning(self):
        move = self._import([(1, 10.0, 0.0, 10.0)], 12.0)
        self.assertIn("GrossAmount", "".join(move.message_ids.mapped("body")))
