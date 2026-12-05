import base64
import json
from datetime import datetime, timedelta

from odoo import fields, http  # type: ignore
from odoo.http import request  # type: ignore


class LicoreriaAdminController(http.Controller):

    SYSTEM_CATEGORY_NAMES = {'all', 'deliveries', 'expenses', 'saleable'}
    PERM_FIELDS_ALL = (
        'perm_dashboard',
        'perm_ventas',
        'perm_stock',
        'perm_catalogo',
        'perm_promociones',
        'perm_balances',
        'perm_clientes',
        'perm_usuarios',
    )

    def _user_has_catalogo_perm(self, user):
        if 'perm_catalogo' in user._fields:
            return bool(user.perm_catalogo)
        return bool(user.perm_stock or user.perm_dashboard)

    def _user_has_any_admin_perm(self, user):
        for fname in self.PERM_FIELDS_ALL:
            if fname in user._fields and getattr(user, fname, False):
                return True
        return False

    def _sin_usuarios_con_permisos(self):
        root_user = request.env.ref('base.user_root', raise_if_not_found=False)
        root_id = root_user.id if root_user else 0
        Users = request.env['res.users'].sudo()
        activos = Users.search([('active', '=', True)])
        for u in activos:
            if u.id == root_id or u.has_group('base.group_system'):
                continue
            if self._user_has_any_admin_perm(u):
                return False
        return True

    def _requires_tutorial_onboarding(self):
        return self._sin_usuarios_con_permisos()

    def _has_perm(self, perm_field):
        user = request.env.user.sudo()
        if user.id == request.env.ref('base.user_root').id or user.has_group('base.group_system'):
            return True
        if perm_field == 'perm_catalogo':
            return self._user_has_catalogo_perm(user)
        if perm_field and getattr(user, perm_field, False):
            return True
        return False

    def _redirect_unauthorized(self):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        user = request.env.user.sudo()
        if user.perm_dashboard:
            return request.redirect('/admin/dashboard')
        if user.perm_ventas:
            return request.redirect('/admin/ventas')
        if user.perm_stock:
            return request.redirect('/admin/productos')
        if self._user_has_catalogo_perm(user):
            return request.redirect('/admin/catalogo')
        if user.perm_promociones:
            return request.redirect('/admin/promociones')
        if user.perm_balances:
            return request.redirect('/admin/balances')
        if user.perm_clientes:
            return request.redirect('/admin/clientes')
        if user.perm_usuarios:
            return request.redirect('/admin/usuarios')
        return request.redirect('/shop')

    def _get_uploaded_image_b64(self, kw, field_name):
        file_storage = kw.get(field_name)
        if not file_storage and hasattr(request.httprequest, 'files'):
            file_storage = request.httprequest.files.get(field_name)
        if file_storage and getattr(file_storage, 'filename', ''):
            content = file_storage.read()
            if content:
                return base64.b64encode(content)
        return False

    def _get_product_image_b64(self, kw):
        return self._get_uploaded_image_b64(kw, 'image_file')

    def _resolve_category_id(self, categ_name, exclude_ids=None):
        Category = request.env['product.category'].sudo()
        clean_name = (categ_name or '').strip()
        if clean_name:
            categ = Category.search([('name', '=ilike', clean_name)], limit=1)
            if not categ:
                categ = Category.create({'name': clean_name})
            return categ.id

        domain = [('id', 'not in', list(exclude_ids))] if exclude_ids else []
        fallback = Category.search(domain, order='id asc', limit=1)
        return fallback.id if fallback else False

    def _parse_dt(self, raw_val, fallback=None):
        raw_str = (raw_val or '').strip()
        if not raw_str:
            return fallback
        for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
            try:
                return datetime.strptime(raw_str, fmt)
            except ValueError:
                continue
        return fallback

    def _to_html_dt(self, dt_val):
        if not dt_val:
            return ''
        if isinstance(dt_val, str):
            dt_val = fields.Datetime.from_string(dt_val)
        return dt_val.strftime('%Y-%m-%dT%H:%M')

    def _sync_product_promo_flags(self, affected_products=None):
        Product = request.env['product.template'].sudo()
        PromoLinea = request.env['licoreria.promocion.linea'].sudo()

        targets = affected_products if affected_products is not None else Product.search([])
        for prod in targets:
            lineas_activas = PromoLinea.search([
                ('product_id', '=', prod.id),
                ('promocion_id.activa', '=', True),
                ('promocion_id.estado', '=', 'activa'),
            ])
            if lineas_activas:
                pl = lineas_activas[0]
                promo = pl.promocion_id
                if promo.tipo_descuento == 'mitad_precio':
                    pct = 50.0
                elif promo.tipo_descuento == 'nxm':
                    lleva = max(1, promo.cantidad_lleva or 2)
                    paga = max(1, min(lleva, promo.cantidad_paga or 1))
                    pct = round((1.0 - (paga / float(lleva))) * 100.0, 2)
                else:
                    pct = promo.porcentaje_descuento or 0.0

                detalle_partes = []
                if promo.tipo_descuento == 'nxm':
                    detalle_partes.append(f"{promo.cantidad_lleva or 2}x{promo.cantidad_paga or 1}")
                if promo.tiene_regalo and promo.producto_regalo_id:
                    detalle_partes.append(
                        f"Regalo: {int(promo.cantidad_regalo or 1)}x {promo.producto_regalo_id.name}"
                    )
                if getattr(promo, 'producto_asignado_id', False):
                    detalle_partes.append(f"Asignado: {promo.producto_asignado_id.name}")
                if promo.descripcion:
                    detalle_partes.append(promo.descripcion)

                prod.write({
                    'x_en_promocion': True,
                    'x_promo_titulo': promo.name,
                    'x_promo_descuento': pct,
                    'x_promo_precio': pl.precio_promocion,
                    'x_promo_detalle': ' | '.join(detalle_partes),
                })
            else:
                prod.write({
                    'x_en_promocion': False,
                    'x_promo_titulo': False,
                    'x_promo_descuento': 0.0,
                    'x_promo_precio': 0.0,
                    'x_promo_detalle': False,
                })

    def _build_lineas_vals_from_request(self, kw, tipo_descuento, porcentaje_descuento, cantidad_lleva=2, cantidad_paga=1):
        httprequest = request.httprequest
        selected_ids = []
        if hasattr(httprequest, 'form'):
            raw_list = httprequest.form.getlist('product_ids')
            for val in raw_list:
                try:
                    pid = int(val)
                    if pid > 0 and pid not in selected_ids:
                        selected_ids.append(pid)
                except (ValueError, TypeError):
                    continue

        if not selected_ids and kw.get('product_ids'):
            raw_single = str(kw.get('product_ids'))
            for part in raw_single.split(','):
                try:
                    pid = int(part.strip())
                    if pid > 0 and pid not in selected_ids:
                        selected_ids.append(pid)
                except (ValueError, TypeError):
                    continue

        Product = request.env['product.template'].sudo()
        lineas_vals = []
        lleva = max(1, int(cantidad_lleva or 2))
        paga = max(1, min(lleva, int(cantidad_paga or 1)))

        for pid in selected_ids:
            prod = Product.browse(pid)
            if not prod.exists():
                continue

            raw_qty = (kw.get(f'promo_qty_{pid}') or kw.get('cantidad_asignada') or '1').strip().replace(',', '.')
            raw_price = (kw.get(f'promo_price_{pid}') or '0').strip().replace(',', '.')
            try:
                qty_promo = max(1.0, float(raw_qty))
            except ValueError:
                qty_promo = 1.0
            try:
                precio_fijo = max(0.0, float(raw_price))
            except ValueError:
                precio_fijo = 0.0

            precio_base = prod.list_price or 0.0
            if tipo_descuento == 'mitad_precio':
                precio_promo = round(precio_base * 0.5, 2)
            elif tipo_descuento == 'porcentaje':
                pct = max(0.0, min(100.0, porcentaje_descuento or 0.0))
                precio_promo = round(precio_base * (1.0 - pct / 100.0), 2)
            elif tipo_descuento == 'nxm':
                precio_promo = round(precio_base * (paga / float(lleva)), 2)
            else:
                precio_promo = precio_fijo if precio_fijo > 0 else precio_base

            lineas_vals.append((0, 0, {
                'product_id': prod.id,
                'cantidad_asignada': qty_promo,
                'cantidad_usada': 0.0,
                'precio_normal': precio_base,
                'precio_promocion': precio_promo,
            }))

        return lineas_vals, Product.browse(selected_ids)

    def _extract_promo_extras_from_kw(self, kw, existing_promo=None):
        tipo_descuento = (kw.get('tipo_descuento') or (existing_promo.tipo_descuento if existing_promo else 'mitad_precio') or 'mitad_precio').strip()
        if tipo_descuento not in ('mitad_precio', 'porcentaje', 'precio_fijo', 'nxm'):
            tipo_descuento = 'mitad_precio'

        try:
            porcentaje_descuento = float((kw.get('porcentaje_descuento') or (existing_promo.porcentaje_descuento if existing_promo else 50.0) or 50.0).strip().replace(',', '.'))
        except (ValueError, AttributeError):
            porcentaje_descuento = 50.0

        try:
            cantidad_lleva = max(2, int((kw.get('cantidad_lleva') or (existing_promo.cantidad_lleva if existing_promo else 2) or 2)))
        except (ValueError, TypeError):
            cantidad_lleva = 2

        try:
            cantidad_paga = max(1, min(cantidad_lleva, int((kw.get('cantidad_paga') or (existing_promo.cantidad_paga if existing_promo else 1) or 1))))
        except (ValueError, TypeError):
            cantidad_paga = 1

        tiene_regalo = bool(kw.get('tiene_regalo'))
        raw_regalo_id = (kw.get('producto_regalo_id') or '').strip()
        producto_regalo_id = False
        if tiene_regalo and raw_regalo_id:
            try:
                rid = int(raw_regalo_id)
                if rid > 0 and request.env['product.template'].sudo().browse(rid).exists():
                    producto_regalo_id = rid
            except (ValueError, TypeError):
                producto_regalo_id = False

        raw_asignado_id = (kw.get('producto_asignado_id') or '').strip()
        producto_asignado_id = False
        if tiene_regalo and raw_asignado_id:
            try:
                aid = int(raw_asignado_id)
                if aid > 0 and request.env['product.template'].sudo().browse(aid).exists():
                    producto_asignado_id = aid
            except (ValueError, TypeError):
                producto_asignado_id = False

        if not producto_regalo_id:
            tiene_regalo = False

        try:
            cantidad_regalo = max(1.0, float((kw.get('cantidad_regalo') or '1').strip().replace(',', '.')))
        except ValueError:
            cantidad_regalo = 1.0

        return {
            'tipo_descuento': tipo_descuento,
            'porcentaje_descuento': 50.0 if tipo_descuento == 'mitad_precio' else porcentaje_descuento,
            'cantidad_lleva': cantidad_lleva,
            'cantidad_paga': cantidad_paga,
            'tiene_regalo': tiene_regalo,
            'producto_regalo_id': producto_regalo_id,
            'producto_asignado_id': producto_asignado_id if tiene_regalo else False,
            'cantidad_regalo': cantidad_regalo if tiene_regalo else 1.0,
        }

    # --- TUTORIAL AUTOMÁTICO CUANDO NO HAY USUARIOS CON PERMISOS ---

    @http.route(['/admin/tutorial'], type='http', auth='user', website=False, sitemap=False)
    def admin_tutorial(self, **kw):
        if not self._requires_tutorial_onboarding():
            return self._redirect_unauthorized()

        cargos, cargo_map = self._get_cargos_data()
        return request.render('licoreria_admin_panel.admin_tutorial_page', {
            'cargos': cargos,
            'cargo_map': cargo_map,
        })

    @http.route(['/admin/tutorial/crear-admin'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_tutorial_create_user(self, **kw):
        if not self._requires_tutorial_onboarding():
            return self._redirect_unauthorized()

        name = (kw.get('name') or '').strip()
        login = (kw.get('login') or '').strip().lower()
        password = (kw.get('password') or '').strip()
        cargos, cargo_map = self._get_cargos_data()
        cargo = (kw.get('x_cargo_sistema') or '').strip()
        if cargo not in cargo_map:
            cargo = 'admin' if 'admin' in cargo_map else (cargos[0].code if cargos else 'empleado')

        perms = self._extract_perms_from_kw(kw)
        if not any(perms.values()):
            perms = {f: True for f in self.PERM_FIELDS_ALL if f in request.env['res.users']._fields}

        if name and login and password:
            Users = request.env['res.users'].sudo().with_context(active_test=False)
            existing = Users.search([('login', '=ilike', login)], limit=1)
            vals = {
                'name': name,
                'login': login,
                'email': login,
                'password': password,
                'x_cargo_sistema': cargo,
                'active': True,
                **perms,
            }
            if existing:
                existing.write(vals)
                self._sync_internal_group(existing, perms)
            else:
                new_user = Users.create(vals)
                self._sync_internal_group(new_user, perms)

            try:
                request.session.authenticate(request.db, login, password)
            except Exception:
                pass

        return request.redirect('/admin/dashboard')

    @http.route(['/admin/dashboard'], type='http', auth='user', website=False, sitemap=False)
    def admin_dashboard(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_dashboard'):
            return self._redirect_unauthorized()

        SaleOrder = request.env['sale.order'].sudo()
        Product = request.env['product.template'].sudo()
        Partner = request.env['res.partner'].sudo()

        total_ventas = SaleOrder.search_count([('state', 'in', ('sale', 'done'))])
        total_clientes = Partner.search_count([('customer_rank', '>', 0)])

        todos_productos = Product.search([('sale_ok', '=', True)])
        productos_stock_bajo = [p for p in todos_productos if (p.qty_available or 0.0) < 10]
        total_stock_bajo = len(productos_stock_bajo)

        pedidos_recientes = SaleOrder.search([('state', 'in', ('sale', 'done'))], limit=5, order='date_order desc')

        return request.render('licoreria_admin_panel.admin_dashboard_page', {
            'total_ventas': total_ventas,
            'total_stock_bajo': total_stock_bajo,
            'productos_stock_bajo': productos_stock_bajo,
            'total_clientes': total_clientes,
            'pedidos_recientes': pedidos_recientes,
        })

    @http.route(['/admin/ventas', '/admin/pedidos'], type='http', auth='user', website=False, sitemap=False)
    def admin_sales(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_ventas'):
            return self._redirect_unauthorized()

        pedidos = request.env['sale.order'].sudo().search([], order='date_order desc')
        return request.render('licoreria_admin_panel.admin_sales_page', {'pedidos': pedidos})

    @http.route(['/admin/productos'], type='http', auth='user', website=False, sitemap=False)
    def admin_products(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        Product = request.env['product.template'].sudo()
        Category = request.env['product.category'].sudo()

        productos = Product.search([('sale_ok', '=', True)], order='name asc')
        categorias = Category.search([], order='name asc, id asc').filtered(
            lambda c: (c.name or '').strip().lower() not in self.SYSTEM_CATEGORY_NAMES
        )

        grupos_por_cat = {c.id: [] for c in categorias}
        sin_categoria = []

        for prod in productos:
            es_sistema = (prod.categ_id.name or '').strip().lower() in self.SYSTEM_CATEGORY_NAMES
            if prod.categ_id and not es_sistema and prod.categ_id.id in grupos_por_cat:
                grupos_por_cat[prod.categ_id.id].append(prod)
            else:
                sin_categoria.append(prod)

        grupos_categorias = []
        for cat in categorias:
            grupos_categorias.append({
                'id': cat.id,
                'name': cat.name,
                'es_sin_categoria': False,
                'productos': grupos_por_cat[cat.id],
            })

        if sin_categoria:
            grupos_categorias.append({
                'id': 0,
                'name': 'Sin categoría',
                'es_sin_categoria': True,
                'productos': sin_categoria,
            })

        return request.render('licoreria_admin_panel.admin_products_page', {
            'productos': productos,
            'categorias': categorias,
            'grupos_categorias': grupos_categorias,
        })

    @http.route(['/admin/catalogo'], type='http', auth='user', website=False, sitemap=False)
    def admin_catalog_visibility(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_catalogo'):
            return self._redirect_unauthorized()

        Product = request.env['product.template'].sudo()
        Category = request.env['product.category'].sudo()

        productos = Product.search([('sale_ok', '=', True)], order='name asc')
        categorias = Category.search([], order='name asc').filtered(
            lambda c: (c.name or '').strip().lower() not in self.SYSTEM_CATEGORY_NAMES
        )

        secciones_catalogo = []
        for cat in categorias:
            prods_cat = productos.filtered(lambda p: p.categ_id.id == cat.id)
            visibles_count = len(prods_cat.filtered(lambda p: bool(p.is_published)))
            secciones_catalogo.append({
                'id': cat.id,
                'name': cat.name,
                'productos': prods_cat,
                'total': len(prods_cat),
                'visibles': visibles_count,
                'todos_visibles': len(prods_cat) > 0 and visibles_count == len(prods_cat),
            })

        prods_sin_cat = productos.filtered(
            lambda p: not p.categ_id or (p.categ_id.name or '').strip().lower() in self.SYSTEM_CATEGORY_NAMES
        )
        if prods_sin_cat:
            visibles_sc = len(prods_sin_cat.filtered(lambda p: bool(p.is_published)))
            secciones_catalogo.append({
                'id': 0,
                'name': 'Sin categoría',
                'productos': prods_sin_cat,
                'total': len(prods_sin_cat),
                'visibles': visibles_sc,
                'todos_visibles': len(prods_sin_cat) > 0 and visibles_sc == len(prods_sin_cat),
            })

        return request.render('licoreria_admin_panel.admin_catalog_page', {
            'secciones_catalogo': secciones_catalogo,
            'total_productos': len(productos),
            'total_visibles': len(productos.filtered(lambda p: bool(p.is_published))),
        })

    @http.route(['/admin/catalogo/guardar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_catalog_save(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_catalogo'):
            return self._redirect_unauthorized()

        Product = request.env['product.template'].sudo()
        productos = Product.search([('sale_ok', '=', True)])

        visible_ids = set()
        if hasattr(request.httprequest, 'form'):
            for raw_id in request.httprequest.form.getlist('visible_product_ids'):
                try:
                    pid = int(raw_id)
                    if pid > 0:
                        visible_ids.add(pid)
                except (ValueError, TypeError):
                    continue

        for prod in productos:
            should_publish = prod.id in visible_ids
            if bool(prod.is_published) != should_publish:
                prod.write({'is_published': should_publish})

        return request.redirect('/admin/catalogo?guardado=1')

    @http.route(['/admin/promociones'], type='http', auth='user', website=False, sitemap=False)
    def admin_promotions(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_promociones'):
            return self._redirect_unauthorized()

        Promo = request.env['licoreria.promocion'].sudo()
        Product = request.env['product.template'].sudo()

        promociones = Promo.search([])
        promociones.verificar_vigencia_y_stock()
        self._sync_product_promo_flags()

        todos_productos = Product.search([('sale_ok', '=', True)], order='name asc')
        ahora_str = datetime.utcnow().strftime('%Y-%m-%dT%H:%M')

        return request.render('licoreria_admin_panel.admin_promotions_page', {
            'promociones': promociones,
            'todos_productos': todos_productos,
            'ahora_str': ahora_str,
            'to_html_dt': self._to_html_dt,
        })

    @http.route(['/admin/promociones/crear'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_promotion_create(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_promociones'):
            return self._redirect_unauthorized()

        name = (kw.get('name') or '').strip()
        descripcion = (kw.get('descripcion') or '').strip()
        extras = self._extract_promo_extras_from_kw(kw)

        ahora = datetime.utcnow()
        fecha_inicio = self._parse_dt(kw.get('fecha_inicio'), fallback=ahora)
        fecha_fin = self._parse_dt(kw.get('fecha_fin'), fallback=ahora)

        lineas_vals, selected_prods = self._build_lineas_vals_from_request(
            kw,
            extras['tipo_descuento'],
            extras['porcentaje_descuento'],
            extras['cantidad_lleva'],
            extras['cantidad_paga'],
        )

        if name and lineas_vals:
            vals = {
                'name': name,
                'descripcion': descripcion,
                'fecha_inicio': fecha_inicio,
                'fecha_fin': fecha_fin,
                'activa': True,
                'linea_ids': lineas_vals,
                **extras,
            }
            img_b64 = self._get_uploaded_image_b64(kw, 'imagen_promocion')
            if img_b64:
                vals['imagen_promocion'] = img_b64

            promo = request.env['licoreria.promocion'].sudo().create(vals)
            promo.verificar_vigencia_y_stock()
            self._sync_product_promo_flags(selected_prods)

        return request.redirect('/admin/promociones')

    @http.route(['/admin/promociones/editar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_promotion_edit(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_promociones'):
            return self._redirect_unauthorized()

        try:
            promo_id = int(kw.get('promo_id') or 0)
        except ValueError:
            return request.redirect('/admin/promociones')

        promo = request.env['licoreria.promocion'].sudo().browse(promo_id)
        if promo.exists():
            prev_prods = promo.linea_ids.mapped('product_id')
            name = (kw.get('name') or promo.name or '').strip()
            descripcion = (kw.get('descripcion') or '').strip()
            extras = self._extract_promo_extras_from_kw(kw, existing_promo=promo)

            fecha_inicio = self._parse_dt(kw.get('fecha_inicio'), fallback=promo.fecha_inicio)
            fecha_fin = self._parse_dt(kw.get('fecha_fin'), fallback=promo.fecha_fin)

            lineas_vals, new_prods = self._build_lineas_vals_from_request(
                kw,
                extras['tipo_descuento'],
                extras['porcentaje_descuento'],
                extras['cantidad_lleva'],
                extras['cantidad_paga'],
            )

            vals = {
                'name': name,
                'descripcion': descripcion,
                'fecha_inicio': fecha_inicio,
                'fecha_fin': fecha_fin,
                'activa': True,
                **extras,
            }
            img_b64 = self._get_uploaded_image_b64(kw, 'imagen_promocion')
            if img_b64:
                vals['imagen_promocion'] = img_b64

            if lineas_vals:
                vals['linea_ids'] = [(5, 0, 0)] + lineas_vals

            promo.write(vals)
            promo.verificar_vigencia_y_stock()
            self._sync_product_promo_flags(prev_prods | new_prods)

        return request.redirect('/admin/promociones')

    @http.route(['/admin/promociones/finalizar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_promotion_finish(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_promociones'):
            return self._redirect_unauthorized()

        try:
            promo_id = int(kw.get('promo_id') or 0)
        except (ValueError, TypeError):
            return request.redirect('/admin/promociones')

        promo = request.env['licoreria.promocion'].sudo().browse(promo_id)
        if promo.exists():
            prods = promo.linea_ids.mapped('product_id')
            promo.accion_finalizar()
            self._sync_product_promo_flags(prods)

        return request.redirect('/admin/promociones')

    @http.route(['/admin/promociones/eliminar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_promotion_delete(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_promociones'):
            return self._redirect_unauthorized()

        try:
            promo_id = int(kw.get('promo_id') or 0)
        except (ValueError, TypeError):
            return request.redirect('/admin/promociones')

        promo = request.env['licoreria.promocion'].sudo().browse(promo_id)
        if promo.exists():
            prods = promo.linea_ids.mapped('product_id')
            promo.unlink()
            self._sync_product_promo_flags(prods)

        return request.redirect('/admin/promociones')

    @http.route(['/admin/productos/crear'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_product_create(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        name = (kw.get('name') or '').strip()
        raw_price = (kw.get('lst_price') or kw.get('list_price') or '0').strip().replace(',', '.')
        raw_cost = (kw.get('standard_price') or '0').strip().replace(',', '.')
        raw_stock = (kw.get('initial_stock') or '0').strip().replace(',', '.')
        description = (kw.get('description_sale') or '').strip()
        categ_name = (kw.get('category_name') or kw.get('new_category_name') or '').strip()

        try:
            lst_price = float(raw_price)
            cost_price = float(raw_cost)
            initial_stock = float(raw_stock)
        except ValueError:
            return request.redirect('/admin/productos')

        if name:
            categ_id = self._resolve_category_id(categ_name)

            ProductModel = request.env['product.template'].sudo()
            vals = {
                'name': name,
                'list_price': lst_price,
                'standard_price': cost_price,
                'description_sale': description,
                'sale_ok': True,
                'purchase_ok': True,
                'is_published': True,
                'type': 'consu',
            }
            if categ_id:
                vals['categ_id'] = categ_id
            if 'is_storable' in ProductModel._fields:
                vals['is_storable'] = True

            img_b64 = self._get_product_image_b64(kw)
            if img_b64:
                vals['image_1920'] = img_b64

            nuevo_prod = ProductModel.create(vals)
            if initial_stock > 0 and nuevo_prod.product_variant_id:
                warehouse = request.env['stock.warehouse'].sudo().search(
                    [('company_id', '=', request.env.company.id)], limit=1
                )
                if warehouse and warehouse.lot_stock_id:
                    request.env['stock.quant'].sudo().create({
                        'product_id': nuevo_prod.product_variant_id.id,
                        'location_id': warehouse.lot_stock_id.id,
                        'inventory_quantity': initial_stock,
                    }).action_apply_inventory()

        return request.redirect('/admin/productos')

    @http.route(['/admin/productos/editar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_product_edit(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        try:
            product_id = int(kw.get('product_id') or 0)
            lst_price = float((kw.get('lst_price') or '0').strip().replace(',', '.'))
            cost_price = float((kw.get('standard_price') or '0').strip().replace(',', '.'))
        except ValueError:
            return request.redirect('/admin/productos')

        name = (kw.get('name') or '').strip()
        description = (kw.get('description_sale') or '').strip()
        categ_name = (kw.get('category_name') or kw.get('new_category_name') or '').strip()

        product = request.env['product.template'].sudo().browse(product_id)
        if product.exists() and name:
            categ_id = self._resolve_category_id(categ_name)

            vals = {
                'name': name,
                'list_price': lst_price,
                'standard_price': cost_price,
                'description_sale': description,
            }
            if categ_id:
                vals['categ_id'] = categ_id

            img_b64 = self._get_product_image_b64(kw)
            if img_b64:
                vals['image_1920'] = img_b64

            product.write(vals)

        return request.redirect('/admin/productos')

    @http.route(['/admin/productos/categoria/eliminar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_category_delete(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        try:
            categ_id = int(kw.get('categ_id') or 0)
        except (ValueError, TypeError):
            return request.redirect('/admin/productos')

        if categ_id > 0:
            Category = request.env['product.category'].sudo()
            Product = request.env['product.template'].sudo().with_context(active_test=False)
            categ = Category.browse(categ_id)
            if categ.exists():
                fallback_id = self._resolve_category_id('', exclude_ids={categ.id})
                prods_en_categ = Product.search([('categ_id', '=', categ.id)])
                if prods_en_categ and fallback_id:
                    prods_en_categ.write({'categ_id': fallback_id})
                try:
                    with request.env.cr.savepoint():
                        categ.unlink()
                except Exception:
                    pass

        return request.redirect('/admin/productos')

    @http.route(['/admin/productos/eliminar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_product_delete(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        try:
            product_id = int(kw.get('product_id') or 0)
        except (ValueError, TypeError):
            return request.redirect('/admin/productos')

        if product_id > 0:
            product = request.env['product.template'].sudo().browse(product_id)
            if product.exists():
                try:
                    with request.env.cr.savepoint():
                        product.unlink()
                except Exception:
                    try:
                        with request.env.cr.savepoint():
                            vals = {'active': False}
                            if 'is_published' in product._fields:
                                vals['is_published'] = False
                            product.write(vals)
                    except Exception:
                        pass

        return request.redirect('/admin/productos')

    @http.route(['/admin/productos/actualizar-stock'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_update_stock(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_stock'):
            return self._redirect_unauthorized()

        raw_id = (kw.get('product_id') or '0').strip()
        raw_qty = (kw.get('qty_to_add') or '0').strip().replace(',', '.')

        try:
            product_id = int(float(raw_id))
            cantidad_a_sumar = float(raw_qty)
        except ValueError:
            return request.redirect('/admin/productos')

        if product_id and cantidad_a_sumar > 0:
            product = request.env['product.template'].sudo().browse(product_id)
            if product.exists() and product.product_variant_id:
                vals = {}
                if product.type not in ('consu', 'service', 'combo'):
                    vals['type'] = 'consu'
                if 'is_storable' in product._fields and not product.is_storable:
                    vals['is_storable'] = True
                if vals:
                    product.sudo().write(vals)

                current_qty = product.qty_available or 0.0
                new_qty = current_qty + cantidad_a_sumar

                quant = request.env['stock.quant'].sudo().search([
                    ('product_id', '=', product.product_variant_id.id),
                    ('location_id.usage', '=', 'internal')
                ], limit=1)

                if quant:
                    quant.sudo().write({'inventory_quantity': new_qty})
                    quant.sudo().action_apply_inventory()
                else:
                    warehouse = request.env['stock.warehouse'].sudo().search(
                        [('company_id', '=', request.env.company.id)], limit=1
                    )
                    if warehouse and warehouse.lot_stock_id:
                        request.env['stock.quant'].sudo().create({
                            'product_id': product.product_variant_id.id,
                            'location_id': warehouse.lot_stock_id.id,
                            'inventory_quantity': new_qty,
                        }).action_apply_inventory()

        return request.redirect('/admin/productos')

    @http.route(['/admin/balances'], type='http', auth='user', website=False, sitemap=False)
    def admin_balances(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_balances'):
            return self._redirect_unauthorized()

        SaleOrder = request.env['sale.order'].sudo()
        Product = request.env['product.template'].sudo().with_context(active_test=False)
        Category = request.env['product.category'].sudo().with_context(active_test=False)

        pagadas = SaleOrder.search([('state', 'in', ('sale', 'done'))])
        total_ingresos = sum(pagadas.mapped('amount_total'))
        cantidad_ventas = len(pagadas)

        ahora = fields.Datetime.now()

        semanas_labels = []
        semanas_montos = []
        for idx in range(3, -1, -1):
            inicio_sem = ahora - timedelta(days=(idx + 1) * 7)
            fin_sem = ahora - timedelta(days=idx * 7)
            ordenes_sem = pagadas.filtered(
                lambda o: o.date_order and inicio_sem <= o.date_order < fin_sem
            )
            semanas_labels.append(f"Sem -{idx + 1}" if idx > 0 else "Esta sem.")
            semanas_montos.append(round(sum(ordenes_sem.mapped('amount_total')), 2))

        meses_nombres = {
            1: 'Ene', 2: 'Feb', 3: 'Mar', 4: 'Abr', 5: 'May', 6: 'Jun',
            7: 'Jul', 8: 'Ago', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dic'
        }
        meses_keys = []
        y, m = ahora.year, ahora.month
        for _ in range(6):
            meses_keys.append((y, m))
            m -= 1
            if m == 0:
                m = 12
                y -= 1
        meses_keys.reverse()

        meses_labels = [f"{meses_nombres[mo]} {str(yr)[2:]}" for yr, mo in meses_keys]
        meses_montos = [0.0] * len(meses_keys)
        key_to_idx = {k: i for i, k in enumerate(meses_keys)}

        for orden in pagadas:
            if orden.date_order:
                k = (orden.date_order.year, orden.date_order.month)
                if k in key_to_idx:
                    meses_montos[key_to_idx[k]] = round(
                        meses_montos[key_to_idx[k]] + (orden.amount_total or 0.0), 2
                    )

        stats_productos = {}
        for prod in Product.search([('sale_ok', '=', True)]):
            stats_productos[prod.id] = {
                'name': prod.name,
                'qty': 0.0,
                'monto': 0.0,
            }

        for orden in pagadas:
            for line in orden.order_line:
                if not line.product_id or line.display_type:
                    continue
                tmpl = line.product_id.product_tmpl_id
                pid = tmpl.id if tmpl else line.product_id.id
                if pid not in stats_productos:
                    stats_productos[pid] = {
                        'name': tmpl.name if tmpl else line.product_id.name,
                        'qty': 0.0,
                        'monto': 0.0,
                    }
                stats_productos[pid]['qty'] += float(line.product_uom_qty or 0.0)
                stats_productos[pid]['monto'] += float(line.price_total or 0.0)

        lista_stats = list(stats_productos.values())

        top_qty = sorted(lista_stats, key=lambda x: (-x['qty'], -x['monto'], x['name'].lower()))[:5]
        low_qty = sorted(lista_stats, key=lambda x: (x['qty'], x['monto'], x['name'].lower()))[:5]

        top_monto = sorted(lista_stats, key=lambda x: (-x['monto'], -x['qty'], x['name'].lower()))[:5]
        low_monto = sorted(lista_stats, key=lambda x: (x['monto'], x['qty'], x['name'].lower()))[:5]

        stats_categ = {}
        for cat in Category.search([], order='name asc'):
            cname = (cat.name or '').strip()
            if not cname or cname.lower() in self.SYSTEM_CATEGORY_NAMES:
                continue
            stats_categ[cname] = {'qty': 0.0, 'monto': 0.0}

        if 'product.public.category' in request.env:
            PublicCateg = request.env['product.public.category'].sudo().with_context(active_test=False)
            for pcat in PublicCateg.search([], order='name asc'):
                cname = (pcat.name or '').strip()
                if not cname or cname.lower() in self.SYSTEM_CATEGORY_NAMES:
                    continue
                if cname not in stats_categ:
                    stats_categ[cname] = {'qty': 0.0, 'monto': 0.0}

        for prod in Product.search([('sale_ok', '=', True)]):
            if prod.categ_id and prod.categ_id.name:
                cname = prod.categ_id.name.strip()
                if cname and cname.lower() not in self.SYSTEM_CATEGORY_NAMES and cname not in stats_categ:
                    stats_categ[cname] = {'qty': 0.0, 'monto': 0.0}

        for orden in pagadas:
            for line in orden.order_line:
                if not line.product_id or line.display_type:
                    continue
                tmpl = line.product_id.product_tmpl_id
                raw_cname = (tmpl.categ_id.name if tmpl and tmpl.categ_id else 'Sin categoría').strip() or 'Sin categoría'
                if raw_cname.lower() in self.SYSTEM_CATEGORY_NAMES:
                    categ_name = 'General'
                else:
                    categ_name = raw_cname

                if categ_name not in stats_categ:
                    stats_categ[categ_name] = {'qty': 0.0, 'monto': 0.0}

                stats_categ[categ_name]['qty'] += float(line.product_uom_qty or 0.0)
                stats_categ[categ_name]['monto'] += float(line.price_total or 0.0)

        categ_ordenadas = sorted(stats_categ.items(), key=lambda item: (-item[1]['monto'], -item[1]['qty'], item[0].lower()))
        categ_labels = [c[0] for c in categ_ordenadas] or ['Sin categorías']
        categ_montos = [round(c[1]['monto'], 2) for c in categ_ordenadas] or [0.0]
        categ_qtys = [round(c[1]['qty'], 2) for c in categ_ordenadas] or [0.0]

        charts_payload = {
            'semanas': {
                'labels': semanas_labels,
                'montos': semanas_montos,
            },
            'meses': {
                'labels': meses_labels,
                'montos': meses_montos,
            },
            'top_qty': {
                'labels': [p['name'] for p in top_qty] or ['Sin productos'],
                'values': [round(p['qty'], 2) for p in top_qty] or [0.0],
            },
            'low_qty': {
                'labels': [p['name'] for p in low_qty] or ['Sin productos'],
                'values': [round(p['qty'], 2) for p in low_qty] or [0.0],
            },
            'top_monto': {
                'labels': [p['name'] for p in top_monto] or ['Sin productos'],
                'values': [round(p['monto'], 2) for p in top_monto] or [0.0],
            },
            'low_monto': {
                'labels': [p['name'] for p in low_monto] or ['Sin productos'],
                'values': [round(p['monto'], 2) for p in low_monto] or [0.0],
            },
            'categorias': {
                'labels': categ_labels,
                'montos': categ_montos,
                'qtys': categ_qtys,
            },
        }

        return request.render('licoreria_admin_panel.admin_balance_page', {
            'total_ingresos': total_ingresos,
            'cantidad_ventas': cantidad_ventas,
            'charts_data_json': json.dumps(charts_payload),
        })

    @http.route(['/admin/balances/descargar'], type='http', auth='user', website=False, sitemap=False)
    def admin_balance_download(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_balances'):
            return self._redirect_unauthorized()

        SaleOrder = request.env['sale.order'].sudo()
        pagadas = SaleOrder.search([('state', 'in', ('sale', 'done'))])

        csv_content = "Referencia,Cliente,Fecha,Total (Bs.),Estado\n"
        for p in pagadas:
            csv_content += f"{p.name},{p.partner_id.name or 'Sin cliente'},{p.date_order},{p.amount_total},{p.state}\n"

        return request.make_response(
            csv_content,
            headers=[
                ('Content-Type', 'text/csv'),
                ('Content-Disposition', 'attachment; filename=Reporte_Ingresos_Licoreria.csv')
            ]
        )

    @http.route(['/admin/clientes'], type='http', auth='user', website=False, sitemap=False)
    def admin_crm(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_clientes'):
            return self._redirect_unauthorized()

        clientes = request.env['res.partner'].sudo().search([('customer_rank', '>', 0)], order='name asc')
        return request.render('licoreria_admin_panel.admin_crm_page', {'clientes': clientes})

    def _extract_perms_from_kw(self, kw):
        perms = {
            'perm_dashboard': bool(kw.get('perm_dashboard')),
            'perm_ventas': bool(kw.get('perm_ventas')),
            'perm_stock': bool(kw.get('perm_stock')),
            'perm_promociones': bool(kw.get('perm_promociones')),
            'perm_balances': bool(kw.get('perm_balances')),
            'perm_clientes': bool(kw.get('perm_clientes')),
            'perm_usuarios': bool(kw.get('perm_usuarios')),
        }
        if 'perm_catalogo' in request.env['res.users']._fields:
            perms['perm_catalogo'] = bool(kw.get('perm_catalogo'))
        return perms

    def _sync_internal_group(self, user, perms):
        internal_group = request.env.ref('base.group_user')
        portal_group = request.env.ref('base.group_portal', raise_if_not_found=False)
        any_admin_perm = any(perms.values())

        if any_admin_perm:
            cmds = [(4, internal_group.id)]
            if portal_group:
                cmds.append((3, portal_group.id))
            user.sudo().write({'groups_id': cmds})
        else:
            cmds = [(3, internal_group.id)]
            if portal_group:
                cmds.append((4, portal_group.id))
            user.sudo().write({'groups_id': cmds})

    def _get_cargos_data(self):
        Cargo = request.env['licoreria.cargo'].sudo()
        cargos = Cargo.ensure_default_cargos()
        cargo_map = {cg.code: cg.name for cg in cargos}
        return cargos, cargo_map

    @http.route(['/admin/usuarios'], type='http', auth='user', website=False, sitemap=False)
    def admin_users(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        Users = request.env['res.users'].sudo()
        todos = Users.search([('active', '=', True)], order='name asc')
        cargos, cargo_map = self._get_cargos_data()
        codigos_cargos = set(cargo_map.keys()) | {'admin', 'gerente', 'admin_ventas', 'empleado'}

        personal = todos.filtered(
            lambda u: u.x_cargo_sistema in codigos_cargos
            or u.has_group('base.group_user')
        )
        clientes = todos - personal

        return request.render('licoreria_admin_panel.admin_users_page', {
            'personal': personal,
            'clientes': clientes,
            'usuarios': todos,
            'cargos': cargos,
            'cargo_map': cargo_map,
        })

    @http.route(['/admin/usuarios/cargos/crear'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_cargo_create(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        cargo_name = (kw.get('cargo_name') or '').strip()
        if cargo_name:
            request.env['licoreria.cargo'].sudo().crear_cargo(cargo_name)

        return request.redirect('/admin/usuarios')

    @http.route(['/admin/usuarios/cargos/eliminar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_cargo_delete(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        try:
            cargo_id = int(kw.get('cargo_id') or 0)
        except (ValueError, TypeError):
            return request.redirect('/admin/usuarios')

        if cargo_id > 0:
            cargo = request.env['licoreria.cargo'].sudo().browse(cargo_id)
            if cargo.exists():
                cargo.eliminar_cargo(fallback_code='empleado')

        return request.redirect('/admin/usuarios')

    @http.route(['/admin/usuarios/crear'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_user_create(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        name = (kw.get('name') or '').strip()
        login = (kw.get('login') or '').strip().lower()
        password = (kw.get('password') or '').strip()
        cargos, cargo_map = self._get_cargos_data()
        cargo = (kw.get('x_cargo_sistema') or '').strip()
        if cargo not in cargo_map:
            cargo = cargos[0].code if cargos else 'empleado'
        perms = self._extract_perms_from_kw(kw)

        if name and login and password:
            Users = request.env['res.users'].sudo().with_context(active_test=False)
            existing = Users.search([('login', '=ilike', login)], limit=1)
            vals = {
                'name': name,
                'login': login,
                'email': login,
                'password': password,
                'x_cargo_sistema': cargo,
                'active': True,
                **perms,
            }
            if existing:
                existing.write(vals)
                self._sync_internal_group(existing, perms)
            else:
                new_user = Users.create(vals)
                self._sync_internal_group(new_user, perms)

        return request.redirect('/admin/usuarios')

    @http.route(['/admin/usuarios/editar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_user_edit(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        try:
            user_id = int(kw.get('user_id') or 0)
        except ValueError:
            return request.redirect('/admin/usuarios')

        user = request.env['res.users'].sudo().browse(user_id)
        if user.exists():
            cargos, cargo_map = self._get_cargos_data()
            cargo = (kw.get('x_cargo_sistema') or user.x_cargo_sistema or '').strip()
            if cargo not in cargo_map:
                cargo = cargos[0].code if cargos else 'empleado'
            password = (kw.get('password') or '').strip()
            perms = self._extract_perms_from_kw(kw)

            vals = {
                'x_cargo_sistema': cargo,
                **perms,
            }
            if password:
                vals['password'] = password

            user.sudo().write(vals)
            self._sync_internal_group(user, perms)

        return request.redirect('/admin/usuarios')

    @http.route(['/admin/usuarios/quitar-permisos'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_user_revoke_perms(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        try:
            user_id = int(kw.get('user_id') or 0)
        except ValueError:
            return request.redirect('/admin/usuarios')

        user = request.env['res.users'].sudo().browse(user_id)
        if user.exists() and user.id != request.env.user.id:
            perms = {
                'perm_dashboard': False,
                'perm_ventas': False,
                'perm_stock': False,
                'perm_promociones': False,
                'perm_balances': False,
                'perm_clientes': False,
                'perm_usuarios': False,
            }
            if 'perm_catalogo' in user._fields:
                perms['perm_catalogo'] = False
            user.sudo().write({
                'x_cargo_sistema': 'empleado',
                **perms,
            })
            self._sync_internal_group(user, perms)

        return request.redirect('/admin/usuarios')

    @http.route(['/admin/usuarios/eliminar'], type='http', auth='user', methods=['POST'], website=False, sitemap=False)
    def admin_user_delete(self, **kw):
        if self._requires_tutorial_onboarding():
            return request.redirect('/admin/tutorial')
        if not self._has_perm('perm_usuarios'):
            return self._redirect_unauthorized()

        try:
            user_id = int(kw.get('user_id') or 0)
        except ValueError:
            return request.redirect('/admin/usuarios')

        current_uid = request.env.user.id
        user = request.env['res.users'].sudo().browse(user_id)
        if user.exists():
            partner = user.partner_id
            eliminado = False
            try:
                with request.env.cr.savepoint():
                    user.unlink()
                eliminado = True
            except Exception:
                user.sudo().write({
                    'active': False,
                    'login': f"archivado_{user.id}_{user.login}",
                })
                eliminado = True

            if eliminado and partner and partner.exists():
                try:
                    with request.env.cr.savepoint():
                        partner.unlink()
                except Exception:
                    partner.write({'active': False})

            if user_id == current_uid:
                request.session.logout(keep_db=True)
                return request.redirect('/iniciar-sesion')

        return request.redirect('/admin/usuarios')