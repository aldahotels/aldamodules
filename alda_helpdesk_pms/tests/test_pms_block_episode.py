# Copyright 2025 Consultores Hoteleros Integrales Alda Hotels
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.pms.tests.common import TestPms


@tagged("post_install", "-at_install")
class TestPmsBlockEpisode(TestPms):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.company_ids |= cls.company1
        cls.today = fields.Date.today()
        cls.Episode = cls.env["pms.block.episode"]
        cls.room_type = cls.env["pms.room.type"].create(
            {
                "name": "Overnight Test",
                "default_code": "OVN_Test",
                "pms_property_ids": [cls.pms_property1.id],
                "class_id": cls.room_type_class1.id,
                "overnight_room": True,
            }
        )
        cls.room1, cls.room2 = cls.env["pms.room"].create(
            [
                {
                    "name": name,
                    "pms_property_id": cls.pms_property1.id,
                    "room_type_id": cls.room_type.id,
                    "capacity": 2,
                }
                for name in ("101", "102")
            ]
        )
        cls.reason, cls.other_reason = cls.env["room.closure.reason"].create(
            [{"name": "Avería"}, {"name": "Other"}]
        )
        cls.channel = cls.env["pms.sale.channel"].create(
            {"name": "Direct", "channel_type": "direct"}
        )
        cls.partner = cls.env["res.partner"].create({"name": "Test Partner"})
        cls.team = cls.env["helpdesk.team"].create({"name": "Test Team"})

    def _day(self, days):
        return self.today + timedelta(days=days)

    def _block(self, start, end):
        """Put room1 out of service on the nights [start, end), from today."""
        reservation = self.env["pms.reservation"].create(
            {
                "checkin": self._day(start),
                "checkout": self._day(end),
                "pms_property_id": self.pms_property1.id,
                "partner_id": self.partner.id,
                "room_type_id": self.room_type.id,
                "preferred_room_id": self.room1.id,
                "pricelist_id": self.pricelist1.id,
                "sale_channel_origin_id": self.channel.id,
                "reservation_type": "out",
                "closure_reason_id": self.reason.id,
            }
        )
        reservation.action_confirm()
        return reservation

    def _ticket(self, room):
        return (
            self.env["helpdesk.ticket"]
            .with_context(
                allowed_company_ids=self.company1.ids,
                allowed_pms_property_ids=self.pms_property1.ids,
            )
            .create(
                {
                    "name": "Test Ticket",
                    "team_id": self.team.id,
                    "pms_property_id": self.pms_property1.id,
                    "pms_room_id": room.id,
                }
            )
        )

    def _reconcile(self, day=0):
        """Reconcile as of the given day and return the episodes of room1."""
        self.Episode._reconcile_block_episodes(self._day(day))
        return self.Episode.search(
            [("room_id", "=", self.room1.id)], order="date_start"
        )

    def test_open_episode_links_tickets_once(self):
        reservation = self._block(-1, 3)
        tickets = self._ticket(self.room1) | self._ticket(self.room1)
        other_ticket = self._ticket(self.room2)
        episode = self._reconcile()
        self.assertRecordValues(
            episode,
            [
                {
                    "state": "open",
                    "date_start": self._day(-1),
                    "date_end": False,
                    "pms_property_id": self.pms_property1.id,
                    "closure_reason_name": "Avería",
                    "origin_reservation_id": reservation.id,
                }
            ],
        )
        self.assertEqual(episode.ticket_ids, tickets)
        self.assertFalse(other_ticket.block_episode_ids)
        self.assertEqual(self._reconcile(), episode)

    def test_gap_splits_episodes(self):
        self._block(-5, -2)
        self._reconcile(-3)
        self._block(-1, 1)
        self.assertRecordValues(
            self._reconcile(),
            [
                {"state": "closed", "date_end": self._day(-2), "duration_days": 3},
                {"state": "open", "date_end": False, "duration_days": 0},
            ],
        )

    def test_cancelled_block_closes_episode_and_keeps_tickets(self):
        reservation = self._block(-1, 2)
        ticket = self._ticket(self.room1)
        self._reconcile()
        reservation.action_cancel()
        episode = self._reconcile(1)
        self.assertEqual(episode.state, "closed")
        self.assertEqual(
            episode.date_end, episode.last_observed_date + timedelta(days=1)
        )
        self.assertEqual(episode.ticket_ids, ticket)

    def test_episode_survives_reservation_deletion(self):
        reservation = self._block(-1, 2)
        episode = self._reconcile()
        reservation.unlink()
        self.assertEqual(self._reconcile(), episode)
        self.assertEqual(episode.state, "open")
        self.assertFalse(episode.origin_reservation_id)

    def test_retroactive_shortening_keeps_history(self):
        reservation = self._block(-3, 2)
        episode = self._reconcile(-1)
        last_observed = episode.last_observed_date
        reservation.checkout = self._day(-1)
        self._reconcile(-1)
        self.assertEqual(episode.last_observed_date, last_observed)
        self.assertIn(
            "modificación retroactiva", "".join(episode.message_ids.mapped("body"))
        )

    def test_unique_episode_per_room_and_start(self):
        self._block(-1, 2)
        episode = self._reconcile()
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            episode.copy({"date_end": self.today})

    def test_ticket_classification_follows_room_block(self):
        ticket = self._ticket(self.room1)
        self.assertEqual(ticket.block_classification, "common")
        reservation = self._block(0, 2)
        self.assertEqual(ticket.block_classification, "confirmed")
        ticket.pms_room_id = self.room2
        self.assertEqual(ticket.block_classification, "common")
        ticket.pms_room_id = self.room1
        self.assertEqual(ticket.block_classification, "confirmed")
        self.assertTrue(ticket.is_room_blocked)
        self.assertEqual(ticket.room_closure_reason_id, self.reason)
        reservation.closure_reason_id = self.other_reason
        self.assertEqual(ticket.block_classification, "common")
        reservation.closure_reason_id = self.reason
        self.assertEqual(ticket.block_classification, "confirmed")
        reservation.action_cancel()
        self.assertEqual(ticket.block_classification, "common")
