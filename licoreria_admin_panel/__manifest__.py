{
    'name': 'Panel Administrativo Licorería El Buen Gusto',
    'version': '1.8',
    'category': 'Website',
    'depends': ['base', 'mail', 'website', 'sale', 'stock'],
    'data': [
        'views/dashboard_template.xml',
        'views/sales_templates.xml',
        'views/products_templates.xml',
        'views/balance_templates.xml',
        'views/crm_templates.xml',
        'views/users_templates.xml',
        'views/promotions_page.xml',
        'views/tutorial_onboarding_page.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}