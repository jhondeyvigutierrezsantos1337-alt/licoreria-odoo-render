import random
import string
import urllib.parse
from datetime import datetime
from odoo import fields, http  # type: ignore
from odoo.http import request  # type: ignore


class LicoreriaStorefrontController(http.Controller):

    SYSTEM_CATEGORY_NAMES = {'all', 'deliveries', 'expenses', 'saleable'}
    CART_ORIGIN_TAG = 'STORE_CART'

    def _is_promo_or_cart_quote(self, order):
        if not order:
            return False
        if (order.origin or '').strip() == self.CART_ORIGIN_TAG:
            return True
        for line in order.order_line:
            line_name = (line.name or '').lower()
            tmpl = line.product_id.product_tmpl_id if line.product_id else False
            if (line.price_unit or 0.0) <= 0.0 or 'regalo promoción' in line_name or 'gratis' in line_name:
                return True
            if tmpl and getattr(tmpl, 'x_en_promocion', False):
                return True
        return False

    def _get_customer_quotes(self, partner):
        SaleOrder = request.env['sale.order'].sudo()
        candidatos = SaleOrder.search([
            ('partner_id', '=', partner.id),
            ('state', 'in', ('draft', 'sent')),
            ('origin', '!=', self.CART_ORIGIN_TAG),
        ], order='date_order desc')
        return candidatos.filtered(lambda o: not self._is_promo_or_cart_quote(o))

    def _build_catalog_groups(self, products):
        grouped = {}
        order = []

        for prod in products:
            raw_cat = (prod.categ_id.name or '').strip()
            if not prod.categ_id or raw_cat.lower() in self.SYSTEM_CATEGORY_NAMES:
                cat_key = 'sin_categoria'
                cat_label = 'Sin categoría'
            else:
                cat_key = raw_cat.lower()
                cat_label = raw_cat

            if cat_key not in grouped:
                grouped[cat_key] = {
                    'id': prod.categ_id.id if (prod.categ_id and cat_key != 'sin_categoria') else 0,
                    'key': cat_key,
                    'name': cat_label,
                    'products': [],
                }
                order.append(cat_key)

            grouped[cat_key]['products'].append(prod)

        con_cat = sorted(
            [grouped[k] for k in order if k != 'sin_categoria'],
            key=lambda item: item['name'].lower()
        )
        if 'sin_categoria' in grouped:
            con_cat.append(grouped['sin_categoria'])
        return con_cat

    def _get_top_category_cards(self, categorias):
        Product = request.env['product.template'].sudo()
        tarjetas = []

        for cat in categorias:
            prods = Product.search([
                ('sale_ok', '=', True),
                ('is_published', '=', True),
                ('categ_id', '=', cat.id),
            ])
            if prods:
                max_price = max(float(p.list_price or 0.0) for p in prods)
                empatados = [
                    p for p in prods
                    if abs(float(p.list_price or 0.0) - max_price) < 0.0001
                ]
                elegido = random.choice(empatados) if empatados else prods[0]
                img_url = f"/web/image/product.template/{elegido.id}/image_512"
                prod_name = elegido.name
                prod_price = float(elegido.list_price or 0.0)
                prod_id = elegido.id
            else:
                img_url = "/licoreria_admin_panel/static/src/img/logo_licoreria.png"
                prod_name = cat.name
                prod_price = 0.0
                prod_id = 0

            tarjetas.append({
                'id': cat.id,
                'name': cat.name,
                'img_url': img_url,
                'product_name': prod_name,
                'product_price': prod_price,
                'product_id': prod_id,
            })

        return tarjetas

    def _get_active_promotions_data(self):
        if 'licoreria.promocion' not in request.env:
            return [], []

        Promo = request.env['licoreria.promocion'].sudo()
        ahora = fields.Datetime.now()
        promos = Promo.search([('activa', '=', True)], order='id desc')
        promos.verificar_vigencia_y_stock()

        promos_vigentes = Promo.search([
            ('activa', '=', True),
            ('estado', '=', 'activa'),
        ], order='id desc').filtered(
            lambda p: (not p.fecha_inicio or p.fecha_inicio <= ahora) and (not p.fecha_fin or p.fecha_fin > ahora)
        )

        items_promo = []
        promos_carrusel = []

        for promo in promos_vigentes:
            img_promo = False
            if promo.imagen_promocion:
                img_promo = f"data:image/png;base64,{promo.imagen_promocion.decode('utf-8')}"

            img_src = img_promo
            if not img_src and promo.linea_ids and promo.linea_ids[0].product_id:
                img_src = f"/web/image/product.template/{promo.linea_ids[0].product_id.id}/image_1024"

            badge_texto = 'OFERTA ESPECIAL'
            badge_linea = 'PROMO'
            if promo.tipo_descuento == 'mitad_precio':
                badge_texto = '50% OFF — MITAD DE PRECIO'
                badge_linea = '50% OFF'
            elif promo.tipo_descuento == 'porcentaje':
                pct_int = int(promo.porcentaje_descuento or 0)
                badge_texto = f"{pct_int}% DE DESCUENTO"
                badge_linea = f"-{pct_int}%"
            elif promo.tipo_descuento == 'nxm':
                lleva = promo.cantidad_lleva or 2
                paga = promo.cantidad_paga or 1
                badge_texto = f"PROMOCIÓN {lleva}x{paga}"
                badge_linea = f"{lleva}x{paga}"

            regalo_texto = ''
            regalo_linea = ''
            tiene_regalo_activo = bool(promo.tiene_regalo and promo.producto_regalo_id)
            if tiene_regalo_activo:
                cant_reg = int(promo.cantidad_regalo or 1)
                regalo_texto = f"Compra y llévate {cant_reg}x {promo.producto_regalo_id.name} de regalo"
                regalo_linea = f"Regalo: {cant_reg}x {promo.producto_regalo_id.name}"

            inicio_iso = promo.fecha_inicio.strftime('%Y-%m-%dT%H:%M:%SZ') if promo.fecha_inicio else ''
            fin_iso = promo.fecha_fin.strftime('%Y-%m-%dT%H:%M:%SZ') if promo.fecha_fin else ''

            promos_carrusel.append({
                'id': promo.id,
                'name': promo.name,
                'descripcion': promo.descripcion or '',
                'img_src': img_src,
                'badge_texto': badge_texto,
                'regalo_texto': regalo_texto,
                'inicio_iso': inicio_iso,
                'fin_iso': fin_iso,
            })

            lineas_validas = [
                ln for ln in promo.linea_ids
                if ln.product_id and ln.product_id.exists() and (ln.cantidad_disponible or 0.0) > 0.0
            ]
            if not lineas_validas:
                continue

            if tiene_regalo_activo:
                regalo_prod = promo.producto_regalo_id
                asignado_prod = getattr(promo, 'producto_asignado_id', False)
                principal_ln = lineas_validas[0]
                if asignado_prod:
                    for ln in lineas_validas:
                        if ln.product_id.id == asignado_prod.id:
                            principal_ln = ln
                            break
                elif regalo_prod:
                    for ln in lineas_validas:
                        if ln.product_id.id != regalo_prod.id:
                            principal_ln = ln
                            break

                prod_pagado = principal_ln.product_id
                restante_pagado = int(principal_ln.cantidad_disponible or 0.0)
                stock_regalo = int(max(0.0, regalo_prod.qty_available or 0.0))
                max_combo = min(restante_pagado, stock_regalo) if stock_regalo > 0 else restante_pagado
                if max_combo <= 0:
                    continue

                precio_normal_pagado = principal_ln.precio_normal or prod_pagado.list_price or 0.0
                precio_promo_pagado = precio_normal_pagado

                items_promo.append({
                    'is_combo_regalo': True,
                    'promo_id': promo.id,
                    'promo_name': promo.name,
                    'promo_desc': promo.descripcion or '',
                    'badge': 'COMPRA Y LLÉVATE GRATIS',
                    'regalo': regalo_linea,
                    'titulo_combo': f"{prod_pagado.name} + {regalo_prod.name} GRATIS",
                    'img_promo': img_promo or f"/web/image/product.template/{prod_pagado.id}/image_512",
                    'img_principal': f"/web/image/product.template/{prod_pagado.id}/image_512",
                    'img_regalo': f"/web/image/product.template/{regalo_prod.id}/image_512",
                    'nombre_principal': prod_pagado.name,
                    'nombre_regalo': regalo_prod.name,
                    'regalo_variant_id': regalo_prod.product_variant_id.id if regalo_prod.product_variant_id else 0,
                    'cant_regalo': int(promo.cantidad_regalo or 1),
                    'restante': max_combo,
                    'precio_normal': precio_normal_pagado,
                    'precio_promo': precio_promo_pagado,
                    'product': prod_pagado,
                    'inicio_iso': inicio_iso,
                    'fin_iso': fin_iso,
                })
            else:
                for ln in lineas_validas:
                    prod = ln.product_id
                    restante = int(ln.cantidad_disponible or 0.0)
                    items_promo.append({
                        'is_combo_regalo': False,
                        'promo_id': promo.id,
                        'promo_name': promo.name,
                        'promo_desc': promo.descripcion or '',
                        'badge': badge_linea,
                        'regalo': regalo_linea,
                        'titulo_combo': prod.name,
                        'img_promo': img_promo or f"/web/image/product.template/{prod.id}/image_512",
                        'img_principal': f"/web/image/product.template/{prod.id}/image_512",
                        'img_regalo': False,
                        'nombre_principal': prod.name,
                        'nombre_regalo': '',
                        'regalo_variant_id': 0,
                        'cant_regalo': 0,
                        'restante': restante,
                        'precio_normal': ln.precio_normal or prod.list_price or 0.0,
                        'precio_promo': ln.precio_promocion or prod.list_price or 0.0,
                        'product': prod,
                        'inicio_iso': inicio_iso,
                        'fin_iso': fin_iso,
                    })

        return items_promo, promos_carrusel

    def _build_cart_summary_context(self, order):
        unidades_pagadas = 0.0
        unidades_regalo = 0.0
        ahorro_regalo = 0.0
        tax_names = []

        if order and order.order_line:
            for line in order.order_line:
                qty = float(line.product_uom_qty or 0.0)
                price = float(line.price_unit or 0.0)
                if price <= 0.0:
                    unidades_regalo += qty
                    unit_ref = float(line.product_id.lst_price or 0.0)
                    ahorro_regalo += qty * unit_ref
                else:
                    unidades_pagadas += qty

                for tax in line.tax_id:
                    tname = (tax.name or '').strip()
                    if tname and tname not in tax_names:
                        tax_names.append(tname)

        return {
            'order': order,
            'unidades_pagadas': unidades_pagadas,
            'unidades_regalo': unidades_regalo,
            'ahorro_regalo': ahorro_regalo,
            'nombres_impuestos': ', '.join(tax_names),
        }

    @http.route(['/', '/inicio'], type='http', auth='public', website=False, sitemap=True)
    def store_home(self, **kw):
        host = request.httprequest.host or ''
        if 'administradores.' in host:
            return request.redirect('/iniciar-sesion')

        Product = request.env['product.template'].sudo()
        Category = request.env['product.category'].sudo()
        destacados = Product.search(
            [('sale_ok', '=', True), ('is_published', '=', True)],
            limit=3,
            order='list_price desc'
        )
        categorias = Category.search([], order='name asc').filtered(
            lambda c: (c.name or '').strip().lower() not in self.SYSTEM_CATEGORY_NAMES
        )
        tarjetas_categorias = self._get_top_category_cards(categorias)
        items_promo, promos_carrusel = self._get_active_promotions_data()

        return request.render('licoreria_storefront.home_page', {
            'productos_destacados': destacados,
            'categorias': categorias,
            'tarjetas_categorias': tarjetas_categorias,
            'items_promocion': items_promo,
            'promos_carrusel': promos_carrusel,
        })

    @http.route(['/catalogo'], type='http', auth='public', website=False, sitemap=True)
    def store_catalog(self, categoria_id=None, q=None, **kw):
        Product = request.env['product.template'].sudo()
        Category = request.env['product.category'].sudo()

        cat_activa = 0
        try:
            if categoria_id:
                cat_activa = int(categoria_id)
        except (ValueError, TypeError):
            cat_activa = 0

        termino_busqueda = (q or '').strip()

        dominio = [('sale_ok', '=', True), ('is_published', '=', True)]
        if cat_activa > 0:
            dominio.append(('categ_id', '=', cat_activa))
        if termino_busqueda:
            dominio.append('|')
            dominio.append(('name', 'ilike', termino_busqueda))
            dominio.append(('default_code', 'ilike', termino_busqueda))

        productos = Product.search(dominio, order='name asc')
        categorias = Category.search([], order='name asc').filtered(
            lambda c: (c.name or '').strip().lower() not in self.SYSTEM_CATEGORY_NAMES
        )
        categorias_catalogo = self._build_catalog_groups(productos)

        return request.render('licoreria_storefront.catalog_page', {
            'productos': productos,
            'categorias': categorias,
            'categorias_catalogo': categorias_catalogo,
            'categoria_activa': cat_activa,
            'busqueda_activa': termino_busqueda,
        })

    @http.route(['/iniciar-sesion', '/admin/login'], type='http', auth='public', website=False, methods=['GET', 'POST'], sitemap=False)
    def store_login(self, **kw):
        if not request.env.user._is_public():
            if request.env.user.has_group('base.group_user'):
                return request.redirect('/admin/dashboard')
            return request.redirect('/mi-cuenta')

        error = None
        if request.httprequest.method == 'POST':
            login = (kw.get('login') or '').strip()
            password = kw.get('password') or ''
            try:
                credential = {'login': login, 'password': password, 'type': 'password'}
                auth_info = request.session.authenticate(request.db, credential)
                uid = auth_info.get('uid') if isinstance(auth_info, dict) else auth_info
                usuario = request.env['res.users'].sudo().browse(uid)

                if usuario.has_group('base.group_user'):
                    return request.redirect('/admin/dashboard')

                return request.redirect('/mi-cuenta')
            except Exception:
                error = "Correo electrónico o contraseña incorrectos."

        return request.render('licoreria_storefront.login_page', {'error': error})

    @http.route(['/recuperar-password'], type='http', auth='public', website=False, methods=['GET', 'POST'], sitemap=False)
    def store_forgot_password(self, **kw):
        error = None
        success_msg = None

        if request.httprequest.method == 'POST':
            login = (kw.get('login') or '').strip().lower()
            phone_input = (kw.get('phone') or '').strip()

            User = request.env['res.users'].sudo()
            user = User.search([('login', '=', login)], limit=1)

            if not user:
                error = "No encontramos ninguna cuenta asociada a este correo electrónico."
            else:
                partner = user.partner_id
                db_phone = (partner.phone or '').strip()
                clean_input = ''.join(filter(str.isdigit, phone_input))
                clean_db = ''.join(filter(str.isdigit, db_phone))

                if not clean_db or not clean_input or clean_input not in clean_db:
                    error = "El número de teléfono no coincide con nuestros registros para este correo."
                else:
                    codigo_temporal = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
                    user.sudo().write({'password': codigo_temporal})

                    success_msg = (
                        f"¡Datos verificados con éxito!<br/><br/>"
                        f"Tu código temporal de acceso es:<br/>"
                        f"<strong style='color:#fbbf24; font-size:1.4rem; letter-spacing:2px;'>{codigo_temporal}</strong><br/><br/>"
                        f"Copia este código y utilízalo para iniciar sesión en tu cuenta. Te recomendamos cambiarlo desde tu perfil una vez ingreses."
                    )

        return request.render('licoreria_storefront.forgot_password_page', {
            'error': error,
            'success_msg': success_msg,
        })

    @http.route(['/crear-cuenta'], type='http', auth='public', website=False, methods=['GET', 'POST'], sitemap=False)
    def store_signup(self, **kw):
        if not request.env.user._is_public():
            return request.redirect('/')

        error = None
        name = (kw.get('name') or '').strip()
        login = (kw.get('login') or '').strip()
        phone = (kw.get('phone') or '').strip()
        password = kw.get('password') or ''
        confirm_password = kw.get('confirm_password') or ''

        if request.httprequest.method == 'POST':
            if not name or not login or not password:
                error = "Todos los campos obligatorios deben completarse."
            elif password != confirm_password:
                error = "Las contraseñas no coinciden."
            elif len(password) < 6:
                error = "La contraseña debe tener al menos 6 caracteres."
            else:
                Users = request.env['res.users'].sudo()
                if Users.search([('login', '=', login)], limit=1):
                    error = "Ya existe una cuenta registrada con ese correo electrónico."
                else:
                    try:
                        portal_group = request.env.ref('base.group_portal').sudo()
                        nuevo_usuario = Users.create({
                            'name': name,
                            'login': login,
                            'email': login,
                            'password': password,
                            'groups_id': [(6, 0, [portal_group.id])],
                        })
                        if phone and nuevo_usuario.partner_id:
                            nuevo_usuario.partner_id.sudo().write({'phone': phone})

                        request.env.cr.commit()
                        credential = {'login': login, 'password': password, 'type': 'password'}
                        request.session.authenticate(request.db, credential)
                        return request.redirect('/')
                    except Exception as e:
                        error = f"No se pudo crear la cuenta: {str(e)}"

        return request.render('licoreria_storefront.signup_page', {
            'error': error,
            'name': name,
            'login': login,
            'phone': phone,
        })

    @http.route(['/web/session/logout', '/cerrar-sesion'], type='http', auth='public', website=False, sitemap=False)
    def store_logout(self, redirect='/', **kw):
        request.session.logout(keep_db=True)
        return request.redirect('/')

    def _render_account(self, mensaje_exito=None, mensaje_error=None):
        user = request.env.user
        partner = user.partner_id
        SaleOrder = request.env['sale.order'].sudo()
        AccountMove = request.env['account.move'].sudo()

        pedidos = SaleOrder.search_count([('partner_id', '=', partner.id), ('state', 'in', ('sale', 'done'))])
        cotizaciones = len(self._get_customer_quotes(partner))
        facturas = AccountMove.search_count([('partner_id', '=', partner.id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted')])

        return request.render('licoreria_storefront.account_page', {
            'usuario': user,
            'partner': partner,
            'total_pedidos': pedidos,
            'total_cotizaciones': cotizaciones,
            'total_facturas': facturas,
            'mensaje_exito': mensaje_exito,
            'mensaje_error': mensaje_error,
        })

    @http.route(['/mi-cuenta'], type='http', auth='user', website=False, sitemap=False)
    def store_account(self, **kw):
        return self._render_account()

    @http.route(['/mi-cuenta/actualizar-datos'], type='http', auth='user', website=False, methods=['POST'], sitemap=False)
    def store_account_update(self, **kw):
        user = request.env.user
        partner = user.partner_id
        name = (kw.get('name') or '').strip()
        email = (kw.get('email') or '').strip()
        phone = (kw.get('phone') or '').strip()
        street = (kw.get('street') or '').strip()

        if not name or not email:
            return self._render_account(mensaje_error="El nombre y el correo electrónico son obligatorios.")

        try:
            partner.sudo().write({
                'name': name,
                'email': email,
                'phone': phone,
                'street': street,
            })
            if user.login != email:
                user.sudo().write({'login': email})
            return self._render_account(mensaje_exito="Tus datos personales se actualizaron correctamente.")
        except Exception as e:
            return self._render_account(mensaje_error=f"No se pudo actualizar el perfil: {str(e)}")

    @http.route(['/mi-cuenta/cambiar-password'], type='http', auth='user', website=False, methods=['POST'], sitemap=False)
    def store_account_password(self, **kw):
        old_pwd = kw.get('old_pwd') or ''
        new_pwd = kw.get('new_pwd') or ''
        confirm_pwd = kw.get('confirm_pwd') or ''

        if new_pwd != confirm_pwd:
            return self._render_account(mensaje_error="La nueva contraseña y su confirmación no coinciden.")
        if len(new_pwd) < 6:
            return self._render_account(mensaje_error="La nueva contraseña debe tener al menos 6 caracteres.")

        try:
            request.env.user.change_password(old_pwd, new_pwd)
            return self._render_account(mensaje_exito="Contraseña actualizada con éxito.")
        except Exception:
            return self._render_account(mensaje_error="La contraseña actual ingresada es incorrecta.")

    @http.route(['/mi-cuenta/compras'], type='http', auth='user', website=False, sitemap=False)
    def store_account_orders(self, **kw):
        partner = request.env.user.partner_id
        compras = request.env['sale.order'].sudo().search([
            ('partner_id', '=', partner.id),
            ('state', 'in', ('sale', 'done'))
        ], order='date_order desc')
        return request.render('licoreria_storefront.portal_orders_page', {
            'partner': partner,
            'compras': compras,
        })

    @http.route(['/mi-cuenta/cotizaciones'], type='http', auth='user', website=False, sitemap=False)
    def store_account_quotes(self, **kw):
        partner = request.env.user.partner_id
        cotizaciones = self._get_customer_quotes(partner)
        return request.render('licoreria_storefront.portal_quotes_page', {
            'partner': partner,
            'cotizaciones': cotizaciones,
        })

    @http.route(['/mi-cuenta/cotizacion/comprar/<int:order_id>'], type='http', auth='user', website=False, sitemap=False)
    def store_buy_quote(self, order_id, **kw):
        partner = request.env.user.partner_id
        quote = request.env['sale.order'].sudo().browse(order_id)

        if quote.exists() and quote.partner_id.id == partner.id and quote.state in ('draft', 'sent'):
            cart = self._get_or_create_cart()
            cart.order_line.sudo().unlink()
            for line in quote.order_line:
                if (line.price_unit or 0.0) <= 0.0:
                    continue
                request.env['sale.order.line'].sudo().create({
                    'order_id': cart.id,
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.product_uom_qty,
                    'price_unit': line.price_unit,
                    'name': line.name or line.product_id.name,
                })
            request.session['active_cart_order_id'] = cart.id

        return request.redirect('/mi-carrito')

    @http.route(['/mi-cuenta/facturas'], type='http', auth='user', website=False, sitemap=False)
    def store_account_invoices(self, **kw):
        partner = request.env.user.partner_id
        facturas = request.env['account.move'].sudo().search([
            ('partner_id', '=', partner.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted')
        ], order='invoice_date desc')
        return request.render('licoreria_storefront.portal_invoices_page', {
            'partner': partner,
            'facturas': facturas,
        })

    @http.route(['/mi-cuenta/factura/<int:invoice_id>'], type='http', auth='user', website=False, sitemap=False)
    def store_view_invoice(self, invoice_id, **kw):
        partner = request.env.user.partner_id
        invoice = request.env['account.move'].sudo().browse(invoice_id)

        if not invoice.exists() or invoice.partner_id.id != partner.id:
            return request.redirect('/mi-cuenta/facturas')

        return request.render('licoreria_storefront.invoice_success_page', {
            'invoice': invoice,
        })

    def _get_or_create_cart(self):
        partner = request.env.user.partner_id
        SaleOrder = request.env['sale.order'].sudo()

        active_order_id = request.session.get('active_cart_order_id')
        order = None

        if active_order_id:
            order = SaleOrder.browse(active_order_id)
            if (
                not order.exists()
                or order.partner_id.id != partner.id
                or order.state != 'draft'
                or (order.origin or '').strip() != self.CART_ORIGIN_TAG
            ):
                order = None

        if not order:
            order = SaleOrder.search([
                ('partner_id', '=', partner.id),
                ('state', '=', 'draft'),
                ('origin', '=', self.CART_ORIGIN_TAG),
            ], order='id desc', limit=1)

        if not order:
            order = SaleOrder.create({
                'partner_id': partner.id,
                'state': 'draft',
                'origin': self.CART_ORIGIN_TAG,
            })

        request.session['active_cart_order_id'] = order.id
        return order

    def _add_or_update_cart_line(self, order, variant_id, qty, price_unit, label_suffix=''):
        ProductVariant = request.env['product.product'].sudo().browse(variant_id)
        if not ProductVariant.exists() or qty <= 0:
            return True

        stock_disponible = ProductVariant.qty_available
        existing_line = order.order_line.filtered(
            lambda l: l.product_id.id == variant_id and abs(float(l.price_unit or 0.0) - float(price_unit or 0.0)) < 0.0001
        )
        cantidad_actual = sum(existing_line.mapped('product_uom_qty')) if existing_line else 0.0
        total_en_pedido = sum(
            order.order_line.filtered(lambda l: l.product_id.id == variant_id).mapped('product_uom_qty')
        )

        if (total_en_pedido + qty) > stock_disponible:
            return False

        line_name = f"{ProductVariant.name}{label_suffix}" if label_suffix else ProductVariant.name

        if existing_line:
            line = existing_line[0]
            line.sudo().write({
                'product_uom_qty': cantidad_actual + qty,
                'price_unit': price_unit,
                'name': line_name,
            })
        else:
            request.env['sale.order.line'].sudo().create({
                'order_id': order.id,
                'product_id': variant_id,
                'product_uom_qty': qty,
                'price_unit': price_unit,
                'name': line_name,
            })
        return True

    def _append_single_product_to_cart(self, order, product_variant_id, add_qty, gift_variant_id=0, gift_qty=0.0):
        ProductVariant = request.env['product.product'].sudo().browse(product_variant_id)
        if not ProductVariant.exists() or add_qty <= 0:
            return True

        precio_a_usar = ProductVariant.lst_price
        tmpl = ProductVariant.product_tmpl_id
        if tmpl and getattr(tmpl, 'x_en_promocion', False) and getattr(tmpl, 'x_promo_precio', 0.0) > 0:
            precio_a_usar = tmpl.x_promo_precio

        ok_main = self._add_or_update_cart_line(
            order=order,
            variant_id=product_variant_id,
            qty=add_qty,
            price_unit=precio_a_usar,
        )
        if not ok_main:
            return False

        if gift_variant_id > 0 and gift_qty > 0:
            total_regalo = add_qty * gift_qty
            ok_gift = self._add_or_update_cart_line(
                order=order,
                variant_id=gift_variant_id,
                qty=total_regalo,
                price_unit=0.0,
                label_suffix=' (Regalo Promoción — GRATIS)',
            )
            if not ok_gift:
                return False

        return True

    @http.route(['/mi-carrito'], type='http', auth='user', website=False, sitemap=False)
    def store_cart(self, **kw):
        order = self._get_or_create_cart()
        return request.render('licoreria_storefront.cart_page', self._build_cart_summary_context(order))

    @http.route(['/mi-carrito/agregar'], type='http', auth='user', website=False, methods=['POST'], sitemap=False)
    def store_cart_add(self, **kw):
        bulk_items_raw = (kw.get('bulk_items') or '').strip()
        gift_variant_id = int(float(kw.get('gift_product_id') or 0))
        gift_qty = float((kw.get('gift_qty') or '0').strip().replace(',', '.'))

        order = self._get_or_create_cart()

        if bulk_items_raw:
            pares = []
            for chunk in bulk_items_raw.split(','):
                chunk = chunk.strip()
                if not chunk or ':' not in chunk:
                    continue
                vid_str, qty_str = chunk.split(':', 1)
                try:
                    vid = int(float(vid_str.strip()))
                    qty = float(qty_str.strip().replace(',', '.'))
                except (ValueError, TypeError):
                    continue
                if vid > 0 and qty > 0:
                    pares.append((vid, qty))

            for vid, qty in pares:
                ok = self._append_single_product_to_cart(
                    order=order,
                    product_variant_id=vid,
                    add_qty=qty,
                    gift_variant_id=gift_variant_id if len(pares) == 1 else 0,
                    gift_qty=gift_qty if len(pares) == 1 else 0.0,
                )
                if not ok:
                    return request.redirect('/catalogo?error=stock_excedido')

            return request.redirect('/mi-carrito')

        product_variant_id = int(float(kw.get('product_id') or 0))
        add_qty = float((kw.get('add_qty') or '0').strip().replace(',', '.'))

        if product_variant_id and add_qty > 0:
            ok = self._append_single_product_to_cart(
                order=order,
                product_variant_id=product_variant_id,
                add_qty=add_qty,
                gift_variant_id=gift_variant_id,
                gift_qty=gift_qty,
            )
            if not ok:
                return request.redirect('/catalogo?error=stock_excedido')

        return request.redirect('/mi-carrito')

    @http.route(['/mi-carrito/eliminar/<int:line_id>'], type='http', auth='user', website=False, sitemap=False)
    def store_cart_remove_line(self, line_id, **kw):
        order = self._get_or_create_cart()
        line = request.env['sale.order.line'].sudo().browse(line_id)
        if line.exists() and line.order_id.id == order.id:
            line.unlink()
        return request.redirect('/mi-carrito')

    @http.route(['/mi-carrito/cancelar'], type='http', auth='user', website=False, methods=['POST'], sitemap=False)
    def store_cart_cancel(self, **kw):
        order = self._get_or_create_cart()
        if order.exists():
            if order.order_line:
                order.order_line.sudo().unlink()
            try:
                order.sudo().action_cancel()
            except Exception:
                pass
        request.session.pop('active_cart_order_id', None)
        return request.redirect('/')

    @http.route(['/mi-carrito/confirmar'], type='http', auth='user', website=False, methods=['POST'], sitemap=False)
    def store_confirm_order(self, **kw):
        order = self._get_or_create_cart()
        if order and order.order_line:
            for line in order.order_line:
                product_template = line.product_id.product_tmpl_id
                stock_disponible = product_template.qty_available

                if line.product_uom_qty > stock_disponible:
                    return request.redirect('/mi-carrito?error=stock_insuficiente')

            order.sudo().action_confirm()

            for picking in order.sudo().picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')):
                if picking.state in ('draft', 'waiting', 'confirmed'):
                    picking.sudo().action_assign()

                for move in picking.move_ids:
                    if 'quantity' in move._fields:
                        move.sudo().write({'quantity': move.product_uom_qty})
                    if 'picked' in move._fields:
                        move.sudo().write({'picked': True})
                    for move_line in move.move_line_ids:
                        if 'quantity' in move_line._fields:
                            move_line.sudo().write({
                                'quantity': move_line.quantity_product_uom or move.product_uom_qty
                            })
                        if 'picked' in move_line._fields:
                            move_line.sudo().write({'picked': True})

                ctx = dict(
                    request.env.context,
                    skip_sms=True,
                    cancel_backorder=True,
                )
                res = picking.sudo().with_context(ctx).button_validate()
                if isinstance(res, dict) and res.get('res_model') == 'stock.immediate.transfer':
                    immediate_transfer = request.env['stock.immediate.transfer'].sudo().with_context(ctx).create({
                        'pick_ids': [(6, 0, [picking.id])]
                    })
                    immediate_transfer.process()

            invoice = order.sudo()._create_invoices()
            if invoice:
                invoice.sudo().action_post()
                request.session.pop('active_cart_order_id', None)
                return request.redirect(f'/mi-carrito/factura-exito/{invoice.id}')

            return request.redirect('/mi-cuenta')
        return request.redirect('/mi-carrito')

    @http.route(['/mi-carrito/factura-exito/<int:invoice_id>'], type='http', auth='user', website=False, sitemap=False)
    def store_invoice_success(self, invoice_id, **kw):
        invoice = request.env['account.move'].sudo().browse(invoice_id)
        if not invoice.exists():
            return request.redirect('/')
        return request.render('licoreria_storefront.invoice_success_page', {
            'invoice': invoice,
        })

    @http.route(['/sobre-nosotros'], type='http', auth='public', website=False, sitemap=True)
    def store_about(self, **kw):
        return request.render('licoreria_storefront.about_page')

    @http.route(['/contacto'], type='http', auth='public', website=False, sitemap=True)
    def store_contact(self, **kw):
        return request.render('licoreria_storefront.contact_page')

    @http.route(['/contacto/enviar'], type='http', auth='public', website=False, methods=['POST'], sitemap=False)
    def store_contact_send(self, **kw):
        return request.redirect('/contacto')

    @http.route(['/mi-cuenta/cotizacion/eliminar/<int:order_id>'], type='http', auth='user', website=False, sitemap=False)
    def store_delete_quote(self, order_id, **kw):
        partner = request.env.user.partner_id
        order = request.env['sale.order'].sudo().browse(order_id)

        if order.exists() and order.partner_id.id == partner.id and order.state in ('draft', 'sent'):
            order.action_cancel()

            if request.session.get('active_cart_order_id') == order.id:
                request.session.pop('active_cart_order_id', None)

        return request.redirect('/mi-cuenta/cotizaciones')