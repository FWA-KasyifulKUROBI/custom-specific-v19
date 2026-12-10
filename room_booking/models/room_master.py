# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class RoomMaster(models.Model):
    _name = 'room.master'
    _description = 'Master Ruangan'
    _order = 'name asc'

    # 1. Nama Ruangan - Mandatory & Unique
    name = fields.Char(
        string='Nama Ruangan',
        required=True,
        tracking=True,
        help='Nama unik untuk ruangan'
    )

    # 2. Tipe Ruangan - Mandatory (Meeting Room Kecil, Meeting Room Besar, Aula)
    room_type = fields.Selection([
        ('small_meeting', 'Meeting Room Kecil'),
        ('large_meeting', 'Meeting Room Besar'),
        ('hall', 'Aula'),
    ], string='Tipe Ruangan', required=True, default='small_meeting', tracking=True,
       help='Kategori tipe ruangan')

    # 3. Lokasi Ruangan - Mandatory (1A, 1B, 1C, 2A, 2B, 2C)
    location = fields.Selection([
        ('1A', '1A'),
        ('1B', '1B'),
        ('1C', '1C'),
        ('2A', '2A'),
        ('2B', '2B'),
        ('2C', '2C'),
    ], string='Lokasi Ruangan', required=True, default='1A', tracking=True,
       help='Lokasi fisik atau nomor lantai/ruangan')

    # 4. Foto Ruangan - Mandatory
    photo = fields.Image(
        string='Foto Ruangan',
        required=True,
        max_width=1920,
        max_height=1920,
        help='Foto visual ruangan'
    )

    # 5. Kapasitas Ruangan - Mandatory
    capacity = fields.Integer(
        string='Kapasitas Ruangan',
        required=True,
        default=10,
        tracking=True,
        help='Kapasitas maksimum orang di dalam ruangan'
    )

    # 6. Keterangan
    description = fields.Text(
        string='Keterangan',
        help='Informasi tambahan mengenai fasilitas dan keterangan ruangan'
    )

    # Status Aktif & Relasi Pemesanan
    active = fields.Boolean(
        string='Aktif',
        default=True
    )
    booking_ids = fields.One2many(
        'room.booking',
        'room_id',
        string='Daftar Pemesanan'
    )
    booking_count = fields.Integer(
        string='Total Pemesanan',
        compute='_compute_booking_count'
    )

    _sql_constraints = [
        ('unique_room_name', 'UNIQUE(name)', 'Nama Ruangan sudah ada! Nama Ruangan tidak boleh sama.'),
    ]

    @api.depends('booking_ids')
    def _compute_booking_count(self):
        for record in self:
            record.booking_count = len(record.booking_ids)

    # Validation: Nama Ruangan tidak boleh sama
    @api.constrains('name')
    def _check_unique_room_name(self):
        for record in self:
            if record.name:
                duplicate = self.search([
                    ('id', '!=', record.id),
                    ('name', '=ilike', record.name.strip()),
                ], limit=1)
                if duplicate:
                    raise ValidationError(
                        _("Nama Ruangan '%(name)s' sudah ada! Nama Ruangan tidak boleh sama.")
                        % {'name': record.name.strip()}
                    )

    # Validation: Kapasitas harus > 0
    @api.constrains('capacity')
    def _check_capacity(self):
        for record in self:
            if record.capacity <= 0:
                raise ValidationError(_("Kapasitas Ruangan harus lebih dari 0!"))

    def action_view_bookings(self):
        """Membuka daftar pemesanan untuk ruangan ini"""
        self.ensure_one()
        return {
            'name': _('Pemesanan Ruangan: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'room.booking',
            'view_mode': 'list,form',
            'domain': [('room_id', '=', self.id)],
            'context': {
                'default_room_id': self.id,
            },
        }
