from odoo import models, fields, api
from datetime import date, timedelta


class ExpenseHome(models.TransientModel):
    _name = 'expense.home'
    _description = 'Expense Tracker Home Dashboard'

    display_name = fields.Char(compute='_compute_display_name')

    total_all_time = fields.Float(string='Total Expenses', compute='_compute_stats')
    total_this_month = fields.Float(string='This Month', compute='_compute_stats')
    total_this_week = fields.Float(string='This Week', compute='_compute_stats')
    total_today = fields.Float(string='Today', compute='_compute_stats')
    total_records = fields.Integer(string='Total Records', compute='_compute_stats')
    total_employees = fields.Integer(string='Employees', compute='_compute_stats')
    top_spender_name = fields.Char(string='Top Spender', compute='_compute_stats')
    top_spender_amount = fields.Float(string='Top Spender Amount', compute='_compute_stats')
    total_group_expenses = fields.Integer(string='Group Expenses', compute='_compute_stats')

    recent_line_ids = fields.One2many(
        'expense.home.line', 'home_id', string='Recent Expenses'
    )

    @api.depends()
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = 'Expense Tracker — Overview'

    @api.depends()
    def _compute_stats(self):
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)

        for rec in self:
            expenses = self.env['expense.expense'].search([])

            rec.total_all_time = sum(expenses.mapped('amount'))
            rec.total_records = len(expenses)
            rec.total_today = sum(e.amount for e in expenses if e.date == today)
            rec.total_this_week = sum(e.amount for e in expenses if e.date >= week_start)
            rec.total_this_month = sum(e.amount for e in expenses if e.date >= month_start)
            rec.total_employees = len(expenses.mapped('spent_by'))

            spender_totals = {}
            for exp in expenses:
                uid = exp.spent_by.id
                spender_totals[uid] = spender_totals.get(uid, 0) + exp.amount

            if spender_totals:
                top_id = max(spender_totals, key=spender_totals.get)
                top_user = self.env['res.users'].browse(top_id)
                rec.top_spender_name = top_user.name
                rec.top_spender_amount = spender_totals[top_id]
            else:
                rec.top_spender_name = 'N/A'
                rec.top_spender_amount = 0.0

            rec.total_group_expenses = self.env['expense.group'].search_count([])

    def action_load(self):
        self.recent_line_ids = [(5, 0, 0)]
        expenses = self.env['expense.expense'].search(
            [], order='date desc', limit=10
        )
        category_labels = dict(
            self.env['expense.expense']._fields['category'].selection
        )
        lines = []
        for exp in expenses:
            lines.append((0, 0, {
                'home_id': self.id,
                'spent_by': exp.spent_by.id if exp.spent_by else False,
                'description': exp.name,
                'amount': exp.amount,
                'date': exp.date,
                'category': category_labels.get(exp.category, ''),
            }))
        self.recent_line_ids = lines

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'expense.home',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'current',
        }

    @api.model
    def action_open_dashboard(self):
        """Called by the menu — creates a fresh record and loads data."""
        record = self.create({})
        record.action_load()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'expense.home',
            'view_mode': 'form',
            'res_id': record.id,
            'target': 'current',
        }


class ExpenseHomeLine(models.TransientModel):
    _name = 'expense.home.line'
    _description = 'Home Dashboard Recent Expense Line'

    home_id = fields.Many2one('expense.home', ondelete='cascade')
    spent_by = fields.Many2one('res.users', string='Spent By')
    description = fields.Char(string='Description')
    amount = fields.Float(string='Amount')
    date = fields.Date(string='Date')
    category = fields.Char(string='Category')
