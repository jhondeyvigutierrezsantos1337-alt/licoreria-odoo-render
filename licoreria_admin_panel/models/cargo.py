from odoo import api, fields, models


class LicoreriaCargo(models.Model):
    _name = 'licoreria.cargo'
    _description = 'Cargo del Sistema - Licorería'
    _order = 'sequence, name'

    name = fields.Char(string='Nombre del Cargo', required=True)
    code = fields.Char(string='Código Interno', required=True, index=True)
    sequence = fields.Integer(string='Orden', default=10)
    is_system = fields.Boolean(string='Cargo Base', default=False)
    active = fields.Boolean(string='Activo', default=True)

    _sql_constraints = [
        ('licoreria_cargo_code_uniq', 'unique(code)', 'El código interno del cargo ya existe.'),
    ]

    @api.model
    def _slugify_code(self, name):
        base = ''.join(ch.lower() if ch.isalnum() else '_' for ch in (name or '').strip())
        base = '_'.join(part for part in base.split('_') if part)
        return base[:40] or 'cargo_personalizado'

    @api.model
    def ensure_default_cargos(self):
        IrConfig = self.env['ir.config_parameter'].sudo()
        seeded = IrConfig.get_param('licoreria_admin_panel.default_cargos_seeded')
        existing_any = self.with_context(active_test=False).search([], limit=1)

        if not seeded and not existing_any:
            defaults = [
                ('admin', 'Administrador', 10, True),
                ('gerente', 'Gerente', 20, True),
                ('admin_ventas', 'Administrador de Ventas', 30, True),
                ('empleado', 'Vendedor / Empleado (Solo Tienda Web)', 40, True),
            ]
            for code, name, seq, is_sys in defaults:
                self.create({
                    'code': code,
                    'name': name,
                    'sequence': seq,
                    'is_system': is_sys,
                    'active': True,
                })
            IrConfig.set_param('licoreria_admin_panel.default_cargos_seeded', '1')
        elif not seeded and existing_any:
            IrConfig.set_param('licoreria_admin_panel.default_cargos_seeded', '1')

        return self.search([('active', '=', True)], order='sequence, name')

    @api.model
    def crear_cargo(self, name):
        clean_name = (name or '').strip()
        if not clean_name:
            return False

        self.ensure_default_cargos()
        base_code = self._slugify_code(clean_name)
        code = base_code
        counter = 1
        while self.with_context(active_test=False).search([('code', '=', code)], limit=1):
            counter += 1
            code = f"{base_code}_{counter}"

        return self.create({
            'name': clean_name,
            'code': code,
            'sequence': 50,
            'is_system': False,
            'active': True,
        })

    def eliminar_cargo(self, fallback_code='empleado'):
        self.ensure_one()
        code_a_borrar = self.code

        Users = self.env['res.users'].sudo().with_context(active_test=False)
        usuarios_con_cargo = Users.search([('x_cargo_sistema', '=', code_a_borrar)])
        if usuarios_con_cargo:
            otro_cargo = self.search(
                [('id', '!=', self.id), ('active', '=', True)],
                order='sequence, id',
                limit=1,
            )
            destino = otro_cargo.code if otro_cargo else fallback_code
            usuarios_con_cargo.write({'x_cargo_sistema': destino})

        return self.unlink()