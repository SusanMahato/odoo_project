from odoo import models, fields, api


class ExpenseDashboard(models.TransientModel):
    _name = 'expense.dashboard'
    _description = 'Expense Report'

    display_name = fields.Char(compute='_compute_display_name')

    # Toggle to show/hide filters
    show_filters = fields.Boolean(string='Show Filters', default=True)

    person_search = fields.Many2one('res.users', string='Spent By')
    start_date = fields.Date(string='From Date')
    end_date = fields.Date(string='To Date')

    total_amount = fields.Float(string='Total Expenses', readonly=True)
    total_records = fields.Integer(string='Total Records', readonly=True)

    statement_line_ids = fields.One2many(
        'expense.dashboard.line', 'dashboard_id', string='Expense Lines'
    )

    @api.depends('person_search')
    def _compute_display_name(self):
        for record in self:
            record.display_name = "Expense Report"

    def action_toggle_filters(self):
        self.show_filters = not self.show_filters
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'expense.dashboard',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'current',
        }

    def action_generate_report(self):
        self.statement_line_ids = [(5, 0, 0)]
        self.total_amount = 0.0
        self.total_records = 0

        domain = []
        if self.start_date:
            domain.append(('date', '>=', self.start_date))
        if self.end_date:
            domain.append(('date', '<=', self.end_date))

        all_expenses = self.env['expense.expense'].search(domain)

        lines = []
        for exp in all_expenses:
            if self.person_search:
                if exp.spent_by.id != self.person_search.id:
                    continue

            category_label = dict(
                exp._fields['category'].selection
            ).get(exp.category, '')

            lines.append((0, 0, {
                'spent_by': exp.spent_by.id if exp.spent_by else False,
                'description': exp.name,
                'amount': exp.amount,
                'date': exp.date,
                'category': category_label,
            }))

        self.statement_line_ids = lines
        self.total_amount = sum(l[2]['amount'] for l in lines)
        self.total_records = len(lines)

        # Hide filters after generating
        self.show_filters = False

        return {
            'type': 'ir.actions.act_window',
            'name': 'Expense Report',
            'res_model': 'expense.dashboard',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'current',
        }


class ExpenseDashboardLine(models.TransientModel):
    _name = 'expense.dashboard.line'
    _description = 'Expense Report Line'

    dashboard_id = fields.Many2one('expense.dashboard', string='Dashboard Ref')
    spent_by = fields.Many2one('res.users', string='Spent By')
    description = fields.Char(string='Description')
    amount = fields.Float(string='Amount')
    date = fields.Date(string='Date')
    category = fields.Char(string='Category')
