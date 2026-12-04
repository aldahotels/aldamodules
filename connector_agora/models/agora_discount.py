# © 2026 Alexandra Suarez <saya.alex20@gmail.com> (Aldamodules)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import json
import logging

from odoo import _, models

_logger = logging.getLogger(__name__)


class AgoraImporter(models.AbstractModel):
    """Apply remaining Agora discounts to Odoo lines.

    Handles line discounts and proportionally distributes ticket
    cash discounts.

    Uses consistent VAT bases; leaves undiscounted lines unchanged.
    """

    _inherit = "agora.importer"

    def _parse_agora_api_invoice(self, raw):
        invoice_data = super()._parse_agora_api_invoice(raw)
        # The base import builds one line per Agora line, in the same order.
        lines = iter(invoice_data["lines"])
        for item in raw.get("InvoiceItems", []):
            cash_factor = self._agora_cash_discount_factor(item)
            for agora_line, line_vals in zip(
                item.get("Lines", []), lines, strict=False
            ):
                discount = self._agora_line_discount(agora_line, cash_factor)
                if discount:
                    line_vals["discount"] = discount
        return invoice_data

    @staticmethod
    def _agora_cash_discount_factor(item):
        """Factor left after the ticket cash discount (1.0 when there is none).

        Agora applies it after the ticket DiscountRate:
        ticket gross = sum(TotalAmount) * (1 - DiscountRate) - CashDiscount.
        """
        discounts = item.get("Discounts") or {}
        cash = abs(float(discounts.get("CashDiscount") or 0))
        if not cash:
            return 1.0
        rate = float(discounts.get("DiscountRate") or 0)
        base = abs(
            sum(float(line.get("TotalAmount") or 0) for line in item.get("Lines", []))
            * (1 - rate)
        )
        return 1 - cash / base if base else 1.0

    @staticmethod
    def _agora_line_discount(line, cash_factor):
        """Odoo discount (%) so the line ends at TotalAmount * cash_factor."""
        has_line_discount = float(line.get("DiscountRate") or 0) or float(
            line.get("CashDiscount") or 0
        )
        if not has_line_discount and cash_factor == 1.0:
            return 0.0
        unit = line.get("UnitPrice") or line.get("PrecioUnit") or line.get("unit_price")
        gross = float(unit or 0) * float(line.get("Quantity") or 0)
        if not gross or line.get("TotalAmount") is None:
            return 0.0
        return (1 - float(line["TotalAmount"]) / gross * cash_factor) * 100


class AgoraAccountMove(models.Model):
    _inherit = "agora.account.move"

    def import_invoice_data(self, backend, invoice_data):
        is_new = not self.search_count(
            [
                ("backend_id", "=", backend.id),
                ("agora_invoice_id", "=", invoice_data["agora_invoice_id"]),
            ]
        )
        agora_move = super().import_invoice_data(backend, invoice_data)
        if not is_new:
            return agora_move
        discounts = [line.get("discount", 0.0) for line in invoice_data["lines"]]
        if any(discounts):
            # Lines are created in invoice_data order.
            move_lines = agora_move.odoo_id.invoice_line_ids.sorted("id")
            for move_line, discount in zip(move_lines, discounts, strict=True):
                if discount:
                    move_line.discount = discount
        self._agora_check_gross_amount(agora_move, invoice_data)
        return agora_move

    def _agora_check_gross_amount(self, agora_move, invoice_data):
        """Warn (without blocking) when the total differs from Agora's."""
        try:
            raw = json.loads(invoice_data.get("raw_data") or "{}")
        except ValueError:
            return
        gross = (raw.get("Totals") or {}).get("GrossAmount")
        if gross is None:
            return
        move = agora_move.odoo_id
        gross = abs(float(gross))
        if move.currency_id.compare_amounts(move.amount_total, gross):
            message = _(
                "Agora invoice %(invoice)s: Odoo total %(odoo)s does not match "
                "Agora GrossAmount %(agora)s.",
                invoice=invoice_data["agora_invoice_id"],
                odoo=move.amount_total,
                agora=gross,
            )
            _logger.warning(message)
            move.message_post(body=message)
