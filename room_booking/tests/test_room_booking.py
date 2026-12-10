# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase
from odoo.exceptions import ValidationError, UserError
from odoo import fields
from datetime import timedelta


class TestRoomBooking(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass(cls)
        # Sample base64 image 1x1
        cls.dummy_photo = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkWPjfDwAEfQG3XF621AAAAABJRU5ErkJggg=='

        # Setup Master Ruangan
        cls.room_aster = cls.env['room.master'].create({
            'name': 'Ruang Aster',
            'room_type': 'small_meeting',
            'location': '1A',
            'photo': cls.dummy_photo,
            'capacity': 8,
            'description': 'Meeting Room Kecil dengan Smart TV',
        })

        cls.room_bougenville = cls.env['room.master'].create({
            'name': 'Ruang Bougenville',
            'room_type': 'large_meeting',
            'location': '1B',
            'photo': cls.dummy_photo,
            'capacity': 30,
            'description': 'Meeting Room Besar dengan Proyektor',
        })

    def test_01_create_master_ruangan(self):
        """Test membuat Master Ruangan dan validasi field mandatory"""
        self.assertTrue(self.room_aster.id)
        self.assertEqual(self.room_aster.name, 'Ruang Aster')
        self.assertEqual(self.room_aster.room_type, 'small_meeting')
        self.assertEqual(self.room_aster.location, '1A')
        self.assertEqual(self.room_aster.capacity, 8)

    def test_02_validation_unique_room_name(self):
        """Validation: Nama Ruangan tidak boleh sama"""
        with self.assertRaises(ValidationError):
            self.env['room.master'].create({
                'name': 'Ruang Aster',  # Duplikat
                'room_type': 'hall',
                'location': '2A',
                'photo': self.dummy_photo,
                'capacity': 50,
            })

        # Test case-insensitive duplicate
        with self.assertRaises(ValidationError):
            self.env['room.master'].create({
                'name': 'ruang aster',  # Duplikat case-insensitive
                'room_type': 'hall',
                'location': '2A',
                'photo': self.dummy_photo,
                'capacity': 50,
            })

    def test_03_validation_room_capacity_positive(self):
        """Validation: Kapasitas Ruangan harus lebih dari 0"""
        with self.assertRaises(ValidationError):
            self.env['room.master'].create({
                'name': 'Ruang Cempaka',
                'room_type': 'small_meeting',
                'location': '1C',
                'photo': self.dummy_photo,
                'capacity': 0,
            })

    def test_04_create_booking_number_sequence(self):
        """Test pembuatan nomor pemesanan otomatis: [tipe pemesanan]/[tipe ruangan]/[tanggal]/[sequence]"""
        today = fields.Date.today()
        today_str = today.strftime('%Y%m%d')

        booking = self.env['room.booking'].create({
            'booking_name': 'Rapat Strategis Q4',
            'room_id': self.room_aster.id,
            'booking_date': today,
            'booking_type': 'internal',
            'note': 'Siapkan mic wireless',
        })

        # Format yang diharapkan: INT/MRK/YYYYMMDD/XXXX
        self.assertTrue(booking.name.startswith(f"INT/MRK/{today_str}/"))
        self.assertEqual(booking.state, 'draft')

    def test_05_validation_unique_booking_name(self):
        """Validation: Nama Pemesanan tidak boleh sama pada tanggal yang sama, tetapi boleh jika beda tanggal"""
        today = fields.Date.today()
        date_1 = today + timedelta(days=2)
        date_2 = today + timedelta(days=3)

        self.env['room.booking'].create({
            'booking_name': 'Workshop Desain Grafis',
            'room_id': self.room_aster.id,
            'booking_date': date_1,
            'booking_type': 'internal',
        })

        # 1. Mencoba membuat dengan nama yang sama persis pada TANGGAL YANG SAMA (date_1) harus gagal
        with self.assertRaises(ValidationError):
            self.env['room.booking'].create({
                'booking_name': 'Workshop Desain Grafis',
                'room_id': self.room_bougenville.id,
                'booking_date': date_1,
                'booking_type': 'external',
            })

        # 2. Mencoba membuat dengan huruf kecil/besar (case-insensitive) pada TANGGAL YANG SAMA (date_1) harus gagal
        with self.assertRaises(ValidationError):
            self.env['room.booking'].create({
                'booking_name': 'workshop desain grafis',
                'room_id': self.room_bougenville.id,
                'booking_date': date_1,
                'booking_type': 'external',
            })

        # 3. Membuat dengan nama yang SAMA persis tetapi pada TANGGAL BERBEDA (date_2) harus BERHASIL
        booking_diff_date = self.env['room.booking'].create({
            'booking_name': 'Workshop Desain Grafis',
            'room_id': self.room_bougenville.id,
            'booking_date': date_2,
            'booking_type': 'external',
        })
        self.assertTrue(booking_diff_date.id)

    def test_06_validation_unique_room_and_date(self):
        """Validation: Tidak Boleh memesan ruangan dan tanggal pemesanan yang sama"""
        target_date = fields.Date.today() + timedelta(days=5)

        # Pemesanan pertama berhasil
        self.env['room.booking'].create({
            'booking_name': 'Townhall Divisi Sales',
            'room_id': self.room_bougenville.id,
            'booking_date': target_date,
            'booking_type': 'internal',
        })

        # Pemesanan kedua pada ruangan yang SAMA dan tanggal yang SAMA harus ditolak
        with self.assertRaises(ValidationError):
            self.env['room.booking'].create({
                'booking_name': 'Presentasi Vendor Eksternal',
                'room_id': self.room_bougenville.id,
                'booking_date': target_date,
                'booking_type': 'external',
            })

        # Tetapi pemesanan pada ruangan BERBEDA di tanggal yang sama diperbolehkan
        booking_diff_room = self.env['room.booking'].create({
            'booking_name': 'Presentasi Vendor Eksternal',
            'room_id': self.room_aster.id,
            'booking_date': target_date,
            'booking_type': 'external',
        })
        self.assertTrue(booking_diff_room.id)

        # Dan pemesanan pada ruangan yang SAMA di tanggal BERBEDA juga diperbolehkan
        booking_diff_date = self.env['room.booking'].create({
            'booking_name': 'Townhall Lanjutan',
            'room_id': self.room_bougenville.id,
            'booking_date': target_date + timedelta(days=1),
            'booking_type': 'internal',
        })
        self.assertTrue(booking_diff_date.id)

    def test_07_workflow_status_pemesanan(self):
        """Test alur button: Draft -> On Going -> Done"""
        date_target = fields.Date.today() + timedelta(days=10)
        booking = self.env['room.booking'].create({
            'booking_name': 'Rapat Kerja Tahunan',
            'room_id': self.room_aster.id,
            'booking_date': date_target,
            'booking_type': 'internal',
        })

        # 1. Default status harus Draft
        self.assertEqual(booking.state, 'draft')

        # 2. Klik Proses Pemesanan -> status berubah ke On Going
        booking.action_process()
        self.assertEqual(booking.state, 'on_going')

        # 3. Klik Selesai -> status berubah ke Done
        booking.action_done()
        self.assertEqual(booking.state, 'done')

        # 4. Record yang berstatus Done tidak boleh dihapus (unlink restriction)
        with self.assertRaises(UserError):
            booking.unlink()

        # 5. Reset ke Draft lalu hapus berhasil
        booking.action_draft()
        self.assertEqual(booking.state, 'draft')
        booking_id = booking.id
        booking.unlink()
        self.assertFalse(self.env['room.booking'].search([('id', '=', booking_id)]))
