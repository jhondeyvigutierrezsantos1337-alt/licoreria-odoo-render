from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    x_en_promocion = fields.Boolean(string='En Promoción / Actividad', default=False)
    x_promo_titulo = fields.Char(string='Título de Promoción o Actividad')
    x_promo_descuento = fields.Float(string='Descuento (%)', default=0.0)
    x_promo_precio = fields.Float(string='Precio Promocional (Bs.)', default=0.0)
    x_promo_detalle = fields.Char(string='Detalle o Vigencia')