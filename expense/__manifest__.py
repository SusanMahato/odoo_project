{
    'name': 'Expense Tracker',
    'version': '1.4',
    'category': 'Human Resources',
    'summary': 'Team expense management for finance managers',
    'depends': ['base', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'views/expense_home_view.xml',
        'views/expense_view.xml',
        'views/expense_dashboard_view.xml',
        'views/expense_group_view.xml',
        'views/expense_profile_view.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
