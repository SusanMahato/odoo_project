from odoo import models, fields


class ExpenseExpense(models.Model):
    _name = 'expense.expense'
    _description = 'Expense Tracker'
    _inherit = ['mail.thread']

    name = fields.Char(string='Description', required=True)
    spent_by = fields.Many2one(
        'res.users', string='Spent By',
        default=lambda self: self.env.user,
        tracking=True,
    )
    amount = fields.Float(string='Amount', required=True, tracking=True)
    date = fields.Date(string='Date', default=fields.Date.context_today)
    category = fields.Selection([
        ('food', 'Food & Dining'),
        ('transport', 'Transport'),
        ('accommodation', 'Accommodation & Hotel'),
        ('supplies', 'Supplies & Equipment'),
        ('medical', 'Medical & Health'),
        ('entertainment', 'Entertainment'),
        ('fuel', 'Fuel'),
        ('rent', 'Rent'),
        ('travel', 'Travel & Tourism'),
        ('other', 'Other'),
    ], string='Category', default='other')

