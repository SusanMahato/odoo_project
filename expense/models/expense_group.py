from odoo import models, fields, api
from odoo.exceptions import ValidationError
import base64
import pytesseract
from PIL import Image, ImageEnhance
import io
import logging
import re
from datetime import datetime
import numpy as np

_logger = logging.getLogger(__name__)


class ExpenseGroup(models.Model):
    _name = 'expense.group'
    _description = 'Group Expense'
    _inherit = ['mail.thread']
    _order = 'date desc'

    name = fields.Char(string='Title', required=False, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
    ], string='Status', default='draft', tracking=True)

    paid_by = fields.Many2one(
        'res.users', string='Paid By',
        default=lambda self: self.env.user,
        required=True, tracking=True,
    )
    amount = fields.Float(string='Total Amount', required=False, tracking=True)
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

    # Bill Image Upload Fields
    bill_image = fields.Binary(string='Bill/Receipt Image', attachment=True)
    bill_image_filename = fields.Char(string='Filename')
    extracted_text = fields.Text(string='Extracted Text from Bill', readonly=True)

    @api.depends('split_line_ids.share_amount', 'amount')
    def _compute_remaining(self):
        for rec in self:
            assigned = sum(rec.split_line_ids.mapped('share_amount'))
            rec.total_assigned = assigned
            rec.remaining = rec.amount - assigned

    def action_scan_bill(self):
        """Button to scan the bill - OCR + Auto-fill fields"""
        self.ensure_one()
        
        if not self.bill_image:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'No Image',
                    'message': 'Please upload a bill image first.',
                    'type': 'warning',
                    'sticky': False,
                }
            }
        
        try:
            # Decode the base64 image
            image_data = base64.b64decode(self.bill_image)
            image = Image.open(io.BytesIO(image_data))
            
            # STEP 1: Extract RED/PROMINENT numbers BEFORE grayscale conversion
            red_numbers = []
            
            if image.mode == 'RGB' or image.mode == 'RGBA':
                # Convert to numpy array for color analysis
                img_array = np.array(image)
                
                # Create mask for red-ish colors (R > 150, G < 100, B < 100)
                if image.mode == 'RGB':
                    red_mask = (img_array[:, :, 0] > 150) & (img_array[:, :, 1] < 100) & (img_array[:, :, 2] < 100)
                else:  # RGBA
                    red_mask = (img_array[:, :, 0] > 150) & (img_array[:, :, 1] < 100) & (img_array[:, :, 2] < 100)
                
                # Create red-only image
                red_img = Image.fromarray((red_mask * 255).astype(np.uint8))
                
                # OCR on red text only
                red_text = pytesseract.image_to_string(red_img)
                
                # Extract numbers from red text
                red_number_matches = re.findall(r'\b(\d{1,7}(?:[,\.]\d{1,3})*(?:\.\d{2})?)\b', red_text)
                for match in red_number_matches:
                    cleaned = re.sub(r'[,\s]', '', match)
                    try:
                        num = float(cleaned)
                        if 0.01 <= num <= 999999 and not (2000 <= num <= 2100):
                            red_numbers.append(num)
                            _logger.info(f"Found RED number: {num}")
                    except:
                        pass
            
            # STEP 2: Convert to grayscale and enhance for regular OCR
            if image.mode != 'L':
                image = image.convert('L')
            
            # Increase contrast
            enhancer = ImageEnhance.Contrast(image)
            image = enhancer.enhance(2.0)
            
            # Sharpen image
            enhancer = ImageEnhance.Sharpness(image)
            image = enhancer.enhance(2.0)
            
            # STEP 3: Perform regular OCR
            _logger.info("Starting OCR on bill image...")
            extracted_text = pytesseract.image_to_string(image)
            
            # Add red numbers to extracted text for processing
            if red_numbers:
                extracted_text += f"\n[RED_AMOUNT: {max(red_numbers)}]"
                _logger.info(f"Detected RED amount (likely transaction total): {max(red_numbers)}")
            
            # Save extracted text
            self.write({'extracted_text': extracted_text})
            
            _logger.info(f"OCR completed. Extracted text: {extracted_text[:100]}...")
            
            # Auto-fill fields
            values = self._auto_fill_from_text(extracted_text)
            if values:
                self.write(values)
            
            # Reload the form to show updated values
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'expense.group',
                'res_id': self.id,
                'view_mode': 'form',
                'view_type': 'form',
                'target': 'current',
                'context': {
                    'default_notification': {
                        'type': 'success',
                        'title': 'Scan Successful!',
                        'message': f'Extracted {len(extracted_text)} characters. Fields auto-filled!',
                    }
                }
            }
            
        except Exception as e:
            _logger.error(f"OCR Error: {str(e)}")
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Scan Failed',
                    'message': f'Error: {str(e)}',
                    'type': 'danger',
                    'sticky': False,
                }
            }
    
    def _auto_fill_from_text(self, text):
        """Extract and auto-fill fields from OCR text"""
        if not text:
            return {}
        
        values = {}
        
        # Extract Amount
        amount = self._extract_amount(text)
        if amount:
            values['amount'] = amount
            _logger.info(f"Auto-filled amount: {amount}")
        
        # Extract Date
        date = self._extract_date(text)
        if date:
            values['date'] = date
            _logger.info(f"Auto-filled date: {date}")
        
        # Extract Description (title for group expense)
        description = self._extract_description(text)
        if description:
            values['name'] = description
            _logger.info(f"Auto-filled title: {description}")
        
        # Auto-detect Category
        category = self._detect_category(text)
        if category:
            values['category'] = category
            _logger.info(f"Auto-filled category: {category}")
        
        # Try to detect user from bill (paid_by)
        user = self._detect_user(text)
        if user:
            values['paid_by'] = user.id
            _logger.info(f"Auto-filled paid_by: {user.name}")
        
        return values
    
    def _extract_amount(self, text):
        """Extract amount - universal logic with red text as fallback"""
        
        all_amounts = []
        red_amount = None
        
        # Check if RED amount was detected (will be used as fallback)
        red_match = re.search(r'\[RED_AMOUNT:\s*(\d+(?:\.\d{1,2})?)\]', text)
        if red_match:
            try:
                red_amount = float(red_match.group(1))
                _logger.info(f"Detected RED amount (will use as fallback): {red_amount}")
            except:
                pass
        
        # PATTERN 1: Labeled amounts (Amount:, Total:, Paid:, etc.) - HIGHEST PRIORITY
        labeled_pattern = r'(?:amount|total|paid|pay|subtotal|grand\s*total|net\s*total|bill\s*amount|balance|payment)[\s\(\:]*(?:npr|inr|usd|rs\.?|₹|\$)?[\s\)\:]*(\d{1,7}(?:[,\s]\d{3})*(?:\.\d{1,2})?)'
        matches = re.findall(labeled_pattern, text, re.IGNORECASE)
        for match in matches:
            cleaned = re.sub(r'[,\s]', '', match)
            try:
                num = float(cleaned)
                if 0.01 <= num <= 999999 and not (2000 <= num <= 2100):
                    all_amounts.append(('labeled', num))
            except:
                pass
        
        # PATTERN 2: Currency symbols (Rs 500, ₹100, NPR 500.00, $50)
        currency_pattern = r'(?:rs\.?|₹|\$|npr|inr|usd)[\s]*(\d{1,7}(?:[,\s]\d{3})*(?:\.\d{1,2})?)'
        matches = re.findall(currency_pattern, text, re.IGNORECASE)
        for match in matches:
            cleaned = re.sub(r'[,\s]', '', match)
            try:
                num = float(cleaned)
                if 0.01 <= num <= 999999 and not (2000 <= num <= 2100):
                    all_amounts.append(('currency', num))
            except:
                pass
        
        # PATTERN 3: Numbers with exactly 2 decimals (100.00, 500.25, 0.50)
        decimal_pattern = r'\b(\d{1,7}(?:[,\s]\d{3})?\.\d{2})\b'
        matches = re.findall(decimal_pattern, text)
        for match in matches:
            cleaned = re.sub(r'[,\s]', '', match)
            try:
                num = float(cleaned)
                if 0.01 <= num <= 999999 and not (2000 <= num <= 2100):
                    # Filter out time (8.35, 10.30, etc.)
                    is_time = (0 < num < 24 and (num * 100) % 100 < 60)
                    if not is_time:
                        all_amounts.append(('decimal', num))
            except:
                pass
        
        # PATTERN 4: Standalone reasonable numbers
        standalone_pattern = r'\b([1-9]\d{1,5})\b'
        matches = re.findall(standalone_pattern, text)
        for match in matches:
            try:
                num = float(match)
                if 10 <= num <= 100000 and not (2000 <= num <= 2100):
                    if num < 10000 or len(match) <= 4:
                        all_amounts.append(('standalone', num))
            except:
                pass
        
        # SMART SELECTION LOGIC:
        # Priority 1: Labeled amounts
        labeled = [amt for typ, amt in all_amounts if typ == 'labeled']
        if labeled:
            result = max(labeled)
            _logger.info(f"Using LABELED amount: {result}")
            return result
        
        # Priority 2: Currency-prefixed amounts
        currency = [amt for typ, amt in all_amounts if typ == 'currency']
        if currency:
            result = max(currency)
            _logger.info(f"Using CURRENCY amount: {result}")
            return result
        
        # Priority 3: Decimal amounts
        decimals = [amt for typ, amt in all_amounts if typ == 'decimal']
        if decimals:
            result = max(decimals)
            _logger.info(f"Using DECIMAL amount: {result}")
            return result
        
        # Priority 4: Standalone numbers
        standalone = [amt for typ, amt in all_amounts if typ == 'standalone' and amt < 10000]
        if standalone:
            result = max(standalone)
            _logger.info(f"Using STANDALONE amount: {result}")
            return result
        
        # FALLBACK: Use RED amount if nothing else found
        if red_amount:
            _logger.info(f"Using RED amount as FALLBACK: {red_amount}")
            return red_amount
        
        # Last resort: any valid amount
        all_nums = [amt for typ, amt in all_amounts]
        if all_nums:
            return max(all_nums)
        
        return None
    
    def _extract_date(self, text):
        """Extract date from bill text - Enhanced, avoid time confusion"""
        # Common date patterns - look for dates with context first
        patterns = [
            # Date with label (highest priority)
            (r'(?:date|dated|bill date|invoice date|transaction date)[\s:]*(\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4})', ['%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%m-%d-%Y', '%d.%m.%Y', '%d/%m/%y', '%m/%d/%y']),
            (r'(?:date|dated|bill date|invoice date|transaction date)[\s:]*(\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2})', ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d']),
            (r'(?:date|dated|bill date|invoice date|transaction date)[\s:]*(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})', ['%d %b %Y', '%d %B %Y', '%d %b %y']),
            # Standalone dates (lower priority)
            (r'\b(\d{1,2}[-/\.]\d{1,2}[-/\.]\d{4})\b', ['%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%m-%d-%Y', '%d.%m.%Y']),
            (r'\b(\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2})\b', ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d']),
            (r'\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b', ['%d %b %Y', '%d %B %Y']),
        ]
        
        for pattern, formats in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                for date_str in matches:
                    # Try to parse the date
                    for fmt in formats:
                        try:
                            parsed_date = datetime.strptime(date_str.strip(), fmt).date()
                            # Validate: date should be within reasonable range (not future, not too old)
                            today = datetime.now().date()
                            # Accept dates within last 2 years and not in future
                            if (today - parsed_date).days >= 0 and (today - parsed_date).days <= 730:
                                _logger.info(f"Extracted date: {parsed_date} from string: {date_str}")
                                return parsed_date
                        except:
                            continue
        
        return None
    
    def _detect_user(self, text):
        """Detect user from bill - only from specific fields, not generic messages"""
        # Get all users in the system
        users = self.env['res.users'].search([])
        
        text_lower = text.lower()
        
        # Only check names in specific contexts (avoid generic messages like "Dear SUSAN")
        # Look for: "Account Holder:", "Initiator:", "Paid by:", "Name:", etc.
        user_field_patterns = [
            r'(?:account holder name|holder name|initiator name|paid by|payer|customer name|name)[\s:]*([a-z\s]{4,50})',
        ]
        
        found_names = []
        for pattern in user_field_patterns:
            matches = re.findall(pattern, text_lower, re.IGNORECASE)
            found_names.extend(matches)
        
        # Try to match found names with Odoo users
        for found_name in found_names:
            found_name = found_name.strip()
            for user in users:
                user_name_lower = user.name.lower()
                # Check if user's full name or significant part appears
                name_parts = user_name_lower.split()
                for part in name_parts:
                    if len(part) > 3 and part in found_name:
                        _logger.info(f"Matched user '{user.name}' from field context: '{found_name}'")
                        return user
        
        # If no match found, return None (will use default current user)
        return None
    
    def _detect_category(self, text):
        """Auto-detect expense category based on keywords"""
        text_lower = text.lower()
        
        # Category detection rules
        category_keywords = {
            'food': ['restaurant', 'cafe', 'coffee', 'pizza', 'burger', 'food', 'dining', 'lunch', 'dinner', 'breakfast', 'kitchen', 'bakery', 'sweets'],
            'transport': ['uber', 'ola', 'taxi', 'cab', 'transport', 'metro', 'bus', 'train', 'parking', 'toll'],
            'fuel': ['petrol', 'diesel', 'fuel', 'gas', 'pump', 'hp', 'bharat petroleum', 'indian oil'],
            'accommodation': ['hotel', 'motel', 'resort', 'lodge', 'accommodation', 'stay', 'inn'],
            'medical': ['hospital', 'clinic', 'pharmacy', 'medical', 'doctor', 'medicine', 'health', 'lab', 'diagnostic'],
            'entertainment': ['movie', 'cinema', 'theatre', 'ticket', 'entertainment', 'gaming', 'amusement', 'pvr', 'inox'],
            'supplies': ['stationery', 'office', 'supplies', 'equipment', 'hardware', 'electronics', 'computer'],
            'travel': ['airline', 'flight', 'airways', 'travel', 'tourism', 'ticket', 'booking'],
            'rent': ['rent', 'lease', 'monthly', 'maintenance'],
        }
        
        # Check for keyword matches
        for category, keywords in category_keywords.items():
            for keyword in keywords:
                if keyword in text_lower:
                    return category
        
        # Default to 'other' if no match
        return 'other'
    
    def _extract_description(self, text):
        """Simple fixed description for scanned receipts"""
        return "Scanned Receipt and Autofilled"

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
