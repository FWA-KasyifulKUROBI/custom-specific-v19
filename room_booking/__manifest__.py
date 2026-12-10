# -*- coding: utf-8 -*-
{
    'name': 'Room Booking',
    'version': '19.0.1.0.0',
    'category': 'Facility Management',
    'summary': 'Modul Pengelolaan Master Ruangan dan Pemesanan Ruangan',
    'description': """
Modul Odoo 19: Manajemen Master Ruangan dan Pemesanan Ruangan
============================================================

Fitur Utama:
------------
1. Master Ruangan:
   - Nama Ruangan (Mandatory & Unique)
   - Tipe Ruangan (Meeting Room Kecil, Meeting Room Besar, Aula - Mandatory)
   - Lokasi Ruangan (1A, 1B, 1C, 2A, 2B, 2C - Mandatory)
   - Foto Ruangan (Mandatory)
   - Kapasitas Ruangan (Mandatory & Positive)
   - Keterangan Ruangan
   - Tampilan Grid (Kanban) dan List

2. Pemesanan Ruangan:
   - Nomor Pemesanan otomatis dengan format: [Tipe Pemesanan]/[Tipe Ruangan]/[Tanggal]/[Sequence]
   - Ruangan (Relasi Many2one ke Master Ruangan - Mandatory)
   - Nama Pemesanan (Mandatory & Unique)
   - Tanggal Pemesanan (Mandatory)
   - Status Pemesanan (Draft, On Going, Done - Default Draft)
   - Catatan Pemesanan
   - Tombol alur proses pemesanan (Draft -> On Going -> Done)

3. Validasi & Handler:
   - Tidak boleh memesan ruangan dan tanggal pemesanan yang sama (Python & SQL Constraint)
   - Nama Pemesanan tidak boleh sama pada tanggal yang sama (Python & SQL Constraint)
   - Nama Ruangan tidak boleh sama (Python & SQL Constraint)
    """,
    'author': 'Senior System Engineer',
    'website': 'https://www.falinwa.com',
    'license': 'OPL-1',
    'depends': ['base'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'views/room_master_views.xml',
        'views/room_booking_views.xml',
        'views/menu_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
