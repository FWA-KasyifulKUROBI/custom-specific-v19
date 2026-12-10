# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class RoomBooking(models.Model):
    _name = 'room.booking'
    _description = 'Pemesanan Ruangan'
    _order = 'booking_date desc, name desc, id desc'

    # Mapping kode untuk pembuatan Nomor Pemesanan
    BOOKING_TYPE_CODES = {
        'internal': 'INT',
        'external': 'EXT',
    }

    ROOM_TYPE_CODES = {
        'small_meeting': 'MRK',
        'large_meeting': 'MRB',
        'hall': 'AUL',
    }

    # 1. Nomor Pemesanan - Mandatory (tipe pemesanan, tipe ruangan, tanggal serta sequence)
    name = fields.Char(
        string='Nomor Pemesanan',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('Draft'),
        help='Nomor unik pemesanan: [Tipe Pemesanan]/[Tipe Ruangan]/[Tanggal]/[Sequence]'
    )

    # 2. Ruangan (refer to master ruangan) - Mandatory
    room_id = fields.Many2one(
        'room.master',
        string='Ruangan',
        required=True,
        ondelete='restrict',
        tracking=True,
        help='Ruangan yang dipesan dari Master Ruangan'
    )

    # 3. Nama Pemesanan - Mandatory & Unique
    booking_name = fields.Char(
        string='Nama Pemesanan',
        required=True,
        tracking=True,
        help='Nama kegiatan atau pemesan ruangan'
    )

    # 4. Tanggal Pemesanan - Mandatory
    booking_date = fields.Date(
        string='Tanggal Pemesanan',
        required=True,
        default=fields.Date.context_today,
        tracking=True,
        help='Tanggal pelaksanaan pemesanan ruangan'
    )

    # Tipe Pemesanan (digunakan dalam pembentukan nomor pemesanan)
    booking_type = fields.Selection([
        ('internal', 'Internal'),
        ('external', 'Eksternal'),
    ], string='Tipe Pemesanan', default='internal', required=True, tracking=True,
       help='Kategori pemesanan untuk internal perusahaan atau eksternal')

    # 5. Status Pemesanan - Default Draft (Draft -> On Going -> Done)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('on_going', 'On Going'),
        ('done', 'Done'),
    ], string='Status Pemesanan', default='draft', required=True, copy=False, tracking=True,
       help='Status alur proses pemesanan ruangan')

    # 6. Catatan Pemesanan
    note = fields.Text(
        string='Catatan Pemesanan',
        help='Catatan atau instruksi tambahan untuk pemesanan ini'
    )

    # Field Terkait dari Master Ruangan untuk Informasi & Tampilan
    room_type = fields.Selection(
        related='room_id.room_type',
        string='Tipe Ruangan',
        readonly=True,
        store=True,
        help='Tipe dari ruangan yang dipilih'
    )
    location = fields.Selection(
        related='room_id.location',
        string='Lokasi Ruangan',
        readonly=True,
        help='Lokasi lantai/ruangan dari ruangan yang dipilih'
    )
    capacity = fields.Integer(
        related='room_id.capacity',
        string='Kapasitas Ruangan',
        readonly=True,
        help='Kapasitas orang dari ruangan yang dipilih'
    )
    photo = fields.Image(
        related='room_id.photo',
        string='Foto Ruangan',
        readonly=True,
        help='Foto visual dari ruangan yang dipilih'
    )

    _sql_constraints = [
        ('unique_room_booking_date', 'UNIQUE(room_id, booking_date)',
         'Tidak Boleh memesan ruangan dan tanggal pemesanan yang sama!'),
        ('unique_booking_name_date', 'UNIQUE(booking_name, booking_date)',
         'Nama Pemesanan tidak boleh sama pada tanggal yang sama!'),
        ('unique_booking_number', 'UNIQUE(name)',
         'Nomor Pemesanan harus unik!'),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('Draft')) in (_('Draft'), 'Draft', '/', 'New', False):
                # 1. Tipe Pemesanan Code
                b_type = vals.get('booking_type', 'internal')
                code_type = self.BOOKING_TYPE_CODES.get(b_type, str(b_type).upper()[:3])

                # 2. Tipe Ruangan Code
                room_id = vals.get('room_id')
                room = self.env['room.master'].browse(room_id) if room_id else False
                code_room = self.ROOM_TYPE_CODES.get(room.room_type if room else '', 'ROOM')

                # 3. Tanggal Pemesanan Code
                b_date = vals.get('booking_date')
                if isinstance(b_date, str):
                    try:
                        date_val = fields.Date.from_string(b_date)
                        date_str = date_val.strftime('%Y%m%d')
                    except Exception:
                        date_str = b_date.replace('-', '')
                elif b_date:
                    date_str = b_date.strftime('%Y%m%d')
                else:
                    date_str = fields.Date.today().strftime('%Y%m%d')

                # 4. Sequence Code
                seq = self.env['ir.sequence'].next_by_code('room.booking') or '0001'

                # Format Nomor Pemesanan: [tipe pemesanan]/[tipe ruangan]/[tanggal]/[sequence]
                vals['name'] = f"{code_type}/{code_room}/{date_str}/{seq}"

        return super().create(vals_list)

    # 3. Validation: Tidak Boleh memesan ruangan dan tanggal pemesanan yang sama.
    @api.constrains('room_id', 'booking_date')
    def _check_unique_room_booking_date(self):
        for record in self:
            if record.room_id and record.booking_date:
                duplicate = self.search([
                    ('id', '!=', record.id),
                    ('room_id', '=', record.room_id.id),
                    ('booking_date', '=', record.booking_date),
                ], limit=1)
                if duplicate:
                    formatted_date = (
                        record.booking_date.strftime('%d/%m/%Y')
                        if hasattr(record.booking_date, 'strftime')
                        else str(record.booking_date)
                    )
                    raise ValidationError(
                        _(
                            "Tidak Boleh memesan ruangan dan tanggal pemesanan yang sama!\n\n"
                            "Ruangan: '%(room)s'\n"
                            "Tanggal: %(date)s\n\n"
                            "Sudah ada pemesanan sebelumnya:\n"
                            "- Nomor Pemesanan: %(number)s\n"
                            "- Nama Pemesanan: %(name)s\n"
                            "- Status: %(state)s"
                        ) % {
                            'room': record.room_id.name,
                            'date': formatted_date,
                            'number': duplicate.name,
                            'name': duplicate.booking_name,
                            'state': dict(self._fields['state'].selection).get(duplicate.state),
                        }
                    )

    # 3. Validation: Nama Pemesanan tidak boleh sama pada tanggal yang sama
    @api.constrains('booking_name', 'booking_date')
    def _check_unique_booking_name(self):
        for record in self:
            if record.booking_name and record.booking_date:
                duplicate = self.search([
                    ('id', '!=', record.id),
                    ('booking_name', '=ilike', record.booking_name.strip()),
                    ('booking_date', '=', record.booking_date),
                ], limit=1)
                if duplicate:
                    formatted_date = (
                        record.booking_date.strftime('%d/%m/%Y')
                        if hasattr(record.booking_date, 'strftime')
                        else str(record.booking_date)
                    )
                    raise ValidationError(
                        _(
                            "Nama Pemesanan '%(name)s' sudah digunakan pada tanggal %(date)s!\n"
                            "Nama Pemesanan tidak boleh sama pada tanggal yang sama."
                        ) % {
                            'name': record.booking_name.strip(),
                            'date': formatted_date,
                        }
                    )

    # 2. View Actions: Button Proses Pemesanan untuk Update status Draft ke On Going, dan Update ke Status Done
    def action_process(self):
        """Update status dari Draft ke On Going"""
        for record in self:
            if record.state != 'draft':
                raise UserError(_("Pemesanan hanya dapat diproses ke On Going dari status Draft!"))

            # Verifikasi ulang ketersediaan ruangan pada tanggal pemesanan
            duplicate = self.search([
                ('id', '!=', record.id),
                ('room_id', '=', record.room_id.id),
                ('booking_date', '=', record.booking_date),
            ], limit=1)
            if duplicate:
                raise ValidationError(
                    _(
                        "Tidak dapat memproses! Ruangan '%(room)s' sudah dipesan untuk tanggal %(date)s oleh: %(number)s - %(name)s."
                    ) % {
                        'room': record.room_id.name,
                        'date': record.booking_date,
                        'number': duplicate.name,
                        'name': duplicate.booking_name,
                    }
                )

            record.state = 'on_going'

    def action_done(self):
        """Update status dari On Going ke Done"""
        for record in self:
            if record.state != 'on_going':
                raise UserError(_("Pemesanan hanya dapat diubah ke Done dari status On Going!"))
            record.state = 'done'

    def action_draft(self):
        """Reset status kembali ke Draft"""
        for record in self:
            record.state = 'draft'

    def unlink(self):
        """Mencegah penghapusan pemesanan yang sedang berjalan atau sudah selesai"""
        for record in self:
            if record.state in ('on_going', 'done'):
                state_label = dict(self._fields['state'].selection).get(record.state)
                raise UserError(
                    _("Pemesanan '%(number)s' dengan status '%(state)s' tidak dapat dihapus! "
                      "Hanya pemesanan berstatus Draft yang dapat dihapus.")
                    % {'number': record.name, 'state': state_label}
                )
        return super().unlink()
