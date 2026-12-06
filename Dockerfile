FROM odoo:18.0

COPY --chown=odoo:odoo ./licoreria_admin_panel /mnt/extra-addons/licoreria_admin_panel
COPY --chown=odoo:odoo ./licoreria_storefront /mnt/extra-addons/licoreria_storefront
COPY --chown=odoo:odoo ./entrypoint-render.sh /entrypoint-render.sh

USER odoo
CMD ["/bin/sh", "-c", "tr -d '\\r' < /entrypoint-render.sh | /bin/sh -s"]
