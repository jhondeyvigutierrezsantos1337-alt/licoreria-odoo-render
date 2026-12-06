FROM odoo:18.0

COPY ./licoreria_admin_panel /mnt/extra-addons/licoreria_admin_panel
RUN chown -R odoo:odoo /mnt/extra-addons/licoreria_admin_panel

COPY ./entrypoint-render.sh /entrypoint-render.sh
RUN tr -d '\r' < /entrypoint-render.sh > /tmp/entrypoint-clean.sh && mv /tmp/entrypoint-clean.sh /entrypoint-render.sh && chmod +x /entrypoint-render.sh

USER odoo
CMD ["/bin/sh", "/entrypoint-render.sh"]
