FROM odoo:18.0

USER root

COPY ./licoreria_admin_panel /mnt/extra-addons/licoreria_admin_panel
RUN chown -R odoo:odoo /mnt/extra-addons/licoreria_admin_panel

COPY ./entrypoint-render.sh /entrypoint-render.sh
RUN chmod +x /entrypoint-render.sh

USER odoo
EXPOSE 8069
ENTRYPOINT ["/entrypoint-render.sh"]