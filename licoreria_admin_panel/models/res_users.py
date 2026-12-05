from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    x_cargo_sistema = fields.Selection([
        ('admin', 'Administrador'),
        ('gerente', 'Gerente'),
        ('admin_ventas', 'Administrador de Ventas'),
        ('empleado', 'Vendedor / Empleado'),
        ('cliente', 'Cliente / Portal'),
    ], string='Cargo en el Sistema', default='cliente')

    # Permisos granulares asignados manualmente por el Administrador
    perm_dashboard = fields.Boolean(string='Acceso Resumen General', default=False)
    perm_ventas = fields.Boolean(string='Acceso Ventas y Pedidos', default=False)
    perm_stock = fields.Boolean(string='Acceso Productos y Stock', default=False)
    perm_catalogo = fields.Boolean(string='Acceso Catálogo Tienda', default=False)
    perm_promociones = fields.Boolean(string='Acceso Promociones', default=False)
    perm_balances = fields.Boolean(string='Acceso Ingresos y Balances', default=False)
    perm_clientes = fields.Boolean(string='Acceso Clientes (CRM)', default=False)
    perm_usuarios = fields.Boolean(string='Acceso Usuarios y Permisos', default=False)

    def tiene_acceso_admin(self):
        """Devuelve True si el usuario tiene al menos un módulo administrativo marcado."""
        self.ensure_one()
        return any([
            self.perm_dashboard,
            self.perm_ventas,
            self.perm_stock,
            self.perm_catalogo,
            self.perm_promociones,
            self.perm_balances,
            self.perm_clientes,
            self.perm_usuarios,
        ])