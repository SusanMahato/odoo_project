from odoo import models, fields, api
from odoo.exceptions import ValidationError


class ExpenseGroup(models.Model):
    _name = 'expense.group'
    _description = 'Group Expense'
    _inherit = ['mail.thread']
    _order = 'date desc'

    name = fields.Char(string='Title', required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
    ], string='Status', default='draft', tracking=True)

    paid_by = fields.Many2one(
        'res.users', string='Paid By',
        default=lambda self: self.env.user,
        required=True, tracking=True,
    )
    amount = fields.Float(string='Total Amount', required=True, tracking=True)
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

    split_user_ids = fields.Many2many(
        'res.users', string='Split Among',
        relation='expense_group_user_rel',
    )
    split_line_ids = fields.One2many(
        'expense.group.split', 'group_id', string='Split Details'
    )
    total_assigned = fields.Float(
        string='Total Assigned', compute='_compute_remaining', store=True
    )
    remaining = fields.Float(
        string='Remaining', compute='_compute_remaining', store=True
    )

    @api.depends('split_line_ids.share_amount', 'amount')
    def _compute_remaining(self):
        for rec in self:
            assigned = sum(rec.split_line_ids.mapped('share_amount'))
            rec.total_assigned = assigned
            rec.remaining = rec.amount - assigned

    def action_calculate_splits(self):
        for rec in self:
            if not rec.split_user_ids:
                raise ValidationError(
                    'Please select at least one person to split among.'
                )
            total_people = len(rec.split_user_ids)
            share = round(rec.amount / total_people, 2) if total_people else 0.0

            rec.split_line_ids.unlink()

            lines = []
            for user in rec.split_user_ids:
                is_payer = user.id == rec.paid_by.id
                lines.append({
                    'group_id': rec.id,
                    'user_id': user.id,
                    'share_amount': share,
                    'is_payer': is_payer,
                    'is_settled': is_payer,
                    'is_locked': False,
                })
            self.env['expense.group.split'].create(lines)

    def action_redistribute(self):
        for rec in self:
            unlocked_lines = rec.split_line_ids.filtered(lambda l: not l.is_locked)

            if not unlocked_lines:
                raise ValidationError(
                    'All lines are locked. Unlock at least one person to redistribute.'
                )

            locked_total = sum(
                rec.split_line_ids.filtered('is_locked').mapped('share_amount')
            )
            remaining = rec.amount - locked_total

            if remaining < 0:
                raise ValidationError(
                    f'Locked amounts ({locked_total:.2f}) already exceed '
                    f'the total ({rec.amount:.2f}). Please adjust locked amounts.'
                )

            share = round(remaining / len(unlocked_lines), 2)
            for line in unlocked_lines:
                line.share_amount = share

    def action_confirm(self):
        for rec in self:
            if round(rec.remaining, 2) != 0.0:
                raise ValidationError(
                    f'Split does not balance. Remaining: {rec.remaining:.2f}. '
                    f'Use Redistribute or adjust amounts manually.'
                )
            rec.state = 'confirmed'
            rec.message_post(body='Split confirmed.')

    def action_reset_draft(self):
        for rec in self:
            rec.state = 'draft'
            rec.message_post(body='Reset to draft.')


class ExpenseGroupSplit(models.Model):
    _name = 'expense.group.split'
    _description = 'Group Expense Split Line'

    group_id = fields.Many2one(
        'expense.group', string='Group Expense',
        required=True, ondelete='cascade'
    )
    user_id = fields.Many2one('res.users', string='Person', required=True)
    share_amount = fields.Float(string='Amount Owes')
    is_payer = fields.Boolean(string='Is Payer')
    is_settled = fields.Boolean(string='Settled')
    is_locked = fields.Boolean(string='Lock')
    status = fields.Char(string='Status', compute='_compute_status')

    @api.depends('is_payer', 'is_settled')
    def _compute_status(self):
        for rec in self:
            if rec.is_payer:
                rec.status = 'Paid'
            elif rec.is_settled:
                rec.status = 'Settled'
            else:
                rec.status = 'Pending'
