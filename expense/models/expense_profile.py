from odoo import models, fields, api
from datetime import date, timedelta


class ExpenseProfile(models.Model):
    _name = 'expense.profile'
    _description = 'User Expense Profile'

    user_id = fields.Many2one(
        'res.users', string='Employee',
        required=True, ondelete='cascade'
    )
    name = fields.Char(string='Name', related='user_id.name', store=True)

    total_spent = fields.Float(string='Total Spent (All Time)', compute='_compute_stats')
    total_expenses = fields.Integer(string='Number of Expenses', compute='_compute_stats')
    spent_today = fields.Float(string='Today', compute='_compute_stats')
    spent_this_week = fields.Float(string='This Week', compute='_compute_stats')
    spent_this_month = fields.Float(string='This Month', compute='_compute_stats')
    spent_this_year = fields.Float(string='This Year', compute='_compute_stats')

    category_line_ids = fields.One2many(
        'expense.profile.category', 'profile_id', string='By Category'
    )
    recent_expense_ids = fields.One2many(
        'expense.expense', compute='_compute_recent_expenses',
        string='Recent Expenses'
    )

    @api.depends('user_id')
    def _compute_stats(self):
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        year_start = today.replace(month=1, day=1)

        for rec in self:
            if not rec.user_id:
                rec.total_spent = rec.total_expenses = 0
                rec.spent_today = rec.spent_this_week = 0
                rec.spent_this_month = rec.spent_this_year = 0
                continue

            expenses = self.env['expense.expense'].search([
                ('spent_by', '=', rec.user_id.id)
            ])

            rec.total_spent = sum(expenses.mapped('amount'))
            rec.total_expenses = len(expenses)
            rec.spent_today = sum(e.amount for e in expenses if e.date == today)
            rec.spent_this_week = sum(e.amount for e in expenses if e.date >= week_start)
            rec.spent_this_month = sum(e.amount for e in expenses if e.date >= month_start)
            rec.spent_this_year = sum(e.amount for e in expenses if e.date >= year_start)

    @api.depends('user_id')
    def _compute_recent_expenses(self):
        for rec in self:
            if not rec.user_id:
                rec.recent_expense_ids = self.env['expense.expense']
                continue
            rec.recent_expense_ids = self.env['expense.expense'].search([
                ('spent_by', '=', rec.user_id.id)
            ], order='date desc', limit=10)

    def action_refresh(self):
        for rec in self:
            rec.category_line_ids.unlink()

            expenses = self.env['expense.expense'].search([
                ('spent_by', '=', rec.user_id.id)
            ])

            category_labels = dict(
                self.env['expense.expense']._fields['category'].selection
            )

            category_totals = {}
            for exp in expenses:
                label = category_labels.get(exp.category, exp.category)
                category_totals[label] = category_totals.get(label, 0) + exp.amount

            lines = []
            for label, total in sorted(category_totals.items()):
                if total > 0:
                    lines.append({
                        'profile_id': rec.id,
                        'category_name': label,
                        'total_amount': total,
                    })
            self.env['expense.profile.category'].create(lines)


class ExpenseProfileCategory(models.Model):
    _name = 'expense.profile.category'
    _description = 'Expense Profile Category Line'

    profile_id = fields.Many2one(
        'expense.profile', string='Profile',
        required=True, ondelete='cascade'
    )
    category_name = fields.Char(string='Category')
    total_amount = fields.Float(string='Total Amount')
