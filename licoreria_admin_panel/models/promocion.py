from odoo import api, fields, models  # type: ignore


class LicoreriaPromocion(models.Model):
    _name = 'licoreria.promocion'
    _description = 'Promoción, Descuento o Actividad de Licorería'
    _order = 'id desc'

    name = fields.Char(string='Nombre de Promoción o Actividad', required=True)
    descripcion = fields.Text(string='Detalle o Condiciones')
    imagen_promocion = fields.Image(string='Foto de la Promoción', max_width=1280, max_height=720)

    tipo_descuento = fields.Selection([
        ('mitad_precio', 'Mitad de Precio (50%)'),
        ('porcentaje', 'Porcentaje de Descuento (%)'),
        ('precio_fijo', 'Precio Promocional Fijo (Bs.)'),
        ('nxm', '2x1 / 3x1 (Lleva N y Paga M)'),
    ], string='Tipo de Promoción', default='mitad_precio', required=True)

    porcentaje_descuento = fields.Float(string='Descuento (%)', default=50.0)

    # Opcional para promociones tipo 2x1, 3x1, etc.
    cantidad_lleva = fields.Integer(string='Lleva (N)', default=2)
    cantidad_paga = fields.Integer(string='Paga (M)', default=1)

    # Opcional: Compra esto y llévate esto de regalo + producto asignado
    tiene_regalo = fields.Boolean(string='Incluye Regalo (Compra y Llévate)', default=False)
    producto_regalo_id = fields.Many2one(
        'product.template',
        string='Producto de Regalo',
        ondelete='set null',
    )
    producto_asignado_id = fields.Many2one(
        'product.template',
        string='Producto Asignado',
        ondelete='set null',
    )
    cantidad_regalo = fields.Float(string='Cantidad de Regalo', default=1.0)

    fecha_inicio = fields.Datetime(string='Fecha y Hora de Inicio', required=True, default=fields.Datetime.now)
    fecha_fin = fields.Datetime(string='Fecha y Hora de Fin', required=True)

    activa = fields.Boolean(string='Activa', default=True)
    estado = fields.Selection([
        ('programada', 'Programada'),
        ('activa', 'Activa'),
        ('agotada', 'Finalizada por Agotamiento'),
        ('finalizada', 'Finalizada'),
    ], string='Estado', compute='_compute_estado', store=True)

    linea_ids = fields.One2many(
        'licoreria.promocion.linea',
        'promocion_id',
        string='Productos en Promoción',
    )

    @api.depends(
        'activa',
        'fecha_inicio',
        'fecha_fin',
        'linea_ids.cantidad_asignada',
        'linea_ids.cantidad_usada',
        'linea_ids.product_id.qty_available',
        'tiene_regalo',
        'producto_regalo_id.qty_available',
        'cantidad_regalo',
    )
    def _compute_estado(self):
        ahora = fields.Datetime.now()
        for promo in self:
            if not promo.activa:
                if promo.estado not in ('agotada', 'finalizada'):
                    promo.estado = 'finalizada'
                continue

            if promo.fecha_fin and ahora >= promo.fecha_fin:
                promo.estado = 'finalizada'
                continue

            sin_stock = False
            for linea in promo.linea_ids:
                restante_promo = max(0.0, (linea.cantidad_asignada or 0.0) - (linea.cantidad_usada or 0.0))
                stock_real = max(0.0, linea.product_id.qty_available or 0.0)
                if restante_promo <= 0.0 or stock_real <= 0.0:
                    sin_stock = True
                    break

            if not sin_stock and promo.tiene_regalo and promo.producto_regalo_id:
                stock_regalo = max(0.0, promo.producto_regalo_id.qty_available or 0.0)
                req_regalo = max(1.0, promo.cantidad_regalo or 1.0)
                if stock_regalo < req_regalo:
                    sin_stock = True

            if promo.linea_ids and sin_stock:
                promo.estado = 'agotada'
                continue

            if promo.fecha_inicio and ahora < promo.fecha_inicio:
                promo.estado = 'programada'
            else:
                promo.estado = 'activa'

    def verificar_vigencia_y_stock(self):
        """Evalúa fechas, cupo promocional, regalo opcional y stock real; desactiva al agotarse o vencer."""
        ahora = fields.Datetime.now()
        for promo in self:
            if not promo.activa:
                continue

            vencida = bool(promo.fecha_fin and ahora >= promo.fecha_fin)
            agotada = False

            for linea in promo.linea_ids:
                asignada = linea.cantidad_asignada or 0.0
                usada = linea.cantidad_usada or 0.0
                stock_real = linea.product_id.qty_available or 0.0

                if asignada > 0 and usada >= asignada:
                    agotada = True
                    break
                if stock_real <= 0.0:
                    agotada = True
                    break

            if not agotada and promo.tiene_regalo and promo.producto_regalo_id:
                stock_regalo = promo.producto_regalo_id.qty_available or 0.0
                req_regalo = max(1.0, promo.cantidad_regalo or 1.0)
                if stock_regalo < req_regalo:
                    agotada = True

            if vencida:
                promo.write({'activa': False, 'estado': 'finalizada'})
            elif agotada:
                promo.write({'activa': False, 'estado': 'agotada'})
            else:
                nuevo_estado = 'programada' if (promo.fecha_inicio and ahora < promo.fecha_inicio) else 'activa'
                if promo.estado != nuevo_estado:
                    promo.write({'estado': nuevo_estado})

    def accion_finalizar(self):
        for promo in self:
            promo.write({'activa': False, 'estado': 'finalizada'})


class LicoreriaPromocionLinea(models.Model):
    _name = 'licoreria.promocion.linea'
    _description = 'Producto incluido en una Promoción'
    _order = 'id asc'

    promocion_id = fields.Many2one(
        'licoreria.promocion',
        string='Promoción',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        'product.template',
        string='Producto',
        required=True,
        ondelete='cascade',
    )
    cantidad_asignada = fields.Float(string='Cantidad en Promoción', default=1.0, required=True)
    cantidad_usada = fields.Float(string='Cantidad Consumida', default=0.0)
    cantidad_disponible = fields.Float(
        string='Unidades Restantes',
        compute='_compute_cantidades',
        store=True,
    )
    precio_normal = fields.Float(string='Precio Normal (Bs.)', compute='_compute_precios', store=True)
    precio_promocion = fields.Float(string='Precio Promoción (Bs.)', compute='_compute_precios', store=True)

    @api.depends('cantidad_asignada', 'cantidad_usada', 'product_id.qty_available')
    def _compute_cantidades(self):
        for linea in self:
            restante_promo = max(0.0, (linea.cantidad_asignada or 0.0) - (linea.cantidad_usada or 0.0))
            stock_real = max(0.0, linea.product_id.qty_available or 0.0)
            linea.cantidad_disponible = min(restante_promo, stock_real)

    @api.depends(
        'product_id.list_price',
        'promocion_id.tipo_descuento',
        'promocion_id.porcentaje_descuento',
        'promocion_id.cantidad_lleva',
        'promocion_id.cantidad_paga',
    )
    def _compute_precios(self):
        for linea in self:
            precio_base = linea.product_id.list_price or 0.0
            linea.precio_normal = precio_base
            promo = linea.promocion_id
            if not promo:
                linea.precio_promocion = precio_base
                continue

            if promo.tipo_descuento == 'mitad_precio':
                linea.precio_promocion = round(precio_base * 0.5, 2)
            elif promo.tipo_descuento == 'porcentaje':
                pct = max(0.0, min(100.0, promo.porcentaje_descuento or 0.0))
                linea.precio_promocion = round(precio_base * (1.0 - pct / 100.0), 2)
            elif promo.tipo_descuento == 'nxm':
                lleva = max(1, promo.cantidad_lleva or 2)
                paga = max(1, min(lleva, promo.cantidad_paga or 1))
                linea.precio_promocion = round(precio_base * (paga / float(lleva)), 2)
            elif promo.tipo_descuento == 'precio_fijo':
                if not linea.precio_promocion:
                    linea.precio_promocion = precio_base
            else:
                linea.precio_promocion = precio_base


class SaleOrderPromoHook(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        res = super().action_confirm()
        PromoLinea = self.env['licoreria.promocion.linea'].sudo()
        for order in self:
            for line in order.order_line:
                tmpl = line.product_id.product_tmpl_id
                if not tmpl:
                    continue
                lineas_promo = PromoLinea.search([
                    ('product_id', '=', tmpl.id),
                    ('promocion_id.activa', '=', True),
                ])
                for pl in lineas_promo:
                    nueva_usada = (pl.cantidad_usada or 0.0) + (line.product_uom_qty or 0.0)
                    pl.write({'cantidad_usada': nueva_usada})
                    pl.promocion_id.verificar_vigencia_y_stock()
        return res