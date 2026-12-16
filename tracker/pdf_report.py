from collections import defaultdict
from decimal import Decimal
from html import escape
from io import BytesIO

from django.db.models import Q, Sum
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .bs_utils import BS_MONTH_NAMES, ad_to_bs, bs_to_ad, days_in_bs_month
from .models import EMIPayment, EMIPlan, Expense, ExtraIncome, MonthlySalary

INK = colors.HexColor('#111111')
CANVAS = colors.HexColor('#F4F1EA')
YELLOW = colors.HexColor('#FFE600')
GREEN = colors.HexColor('#00E676')
RED = colors.HexColor('#FF4D4D')
BLUE = colors.HexColor('#38BDF8')
WHITE = colors.white


def _fmt_rs(value):
    return f'Rs. {Decimal(value):,.2f}'


def _bs_label(ad_date):
    bs_d = ad_to_bs(ad_date)
    return f"{bs_d.day} {BS_MONTH_NAMES.get(bs_d.month, '')} {bs_d.year}"


def build_monthly_report_data(bs_year, bs_month):
    """Gather all monthly financial metrics, pocket money, categories with items, EMIs, IOUs, and expenses."""
    bs_month_name = BS_MONTH_NAMES.get(bs_month, str(bs_month))
    total_bs_days = days_in_bs_month(bs_year, bs_month)
    start_ad = bs_to_ad(bs_year, bs_month, 1)
    end_ad = bs_to_ad(bs_year, bs_month, total_bs_days)
    ad_range = (
        f'{start_ad:%b} {start_ad.day} - {end_ad:%b} {end_ad.day}, {end_ad.year}'
        if start_ad.year == end_ad.year
        else f'{start_ad:%b} {start_ad.day}, {start_ad.year} - {end_ad:%b} {end_ad.day}, {end_ad.year}'
    )

    salary_obj = MonthlySalary.objects.filter(bs_year=bs_year, bs_month=bs_month).first()
    salary_amount = salary_obj.amount if salary_obj else Decimal('0.00')

    pocket_money_entries = list(ExtraIncome.objects.filter(date__range=(start_ad, end_ad)))
    pocket_money_total = sum((pm.amount for pm in pocket_money_entries), Decimal('0.00'))
    total_income = salary_amount + pocket_money_total

    expenses = list(Expense.objects.filter(date__range=(start_ad, end_ad)))
    total_spent = sum((e.amount for e in expenses), Decimal('0.00'))
    self_spent = sum(
        (e.amount for e in expenses if not e.is_paid_by_other or e.is_settled),
        Decimal('0.00'),
    )
    impulse_total = sum((e.amount for e in expenses if e.is_impulse), Decimal('0.00'))

    payments_by_plan = {
        p.emi_plan_id: p
        for p in EMIPayment.objects.filter(bs_year=bs_year, bs_month=bs_month)
    }
    emi_rows = []
    emi_unpaid_total = Decimal('0.00')
    for emi in EMIPlan.objects.filter(is_active=True):
        info = emi.installment_info(bs_year, bs_month)
        if info is None:
            continue
        payment = payments_by_plan.get(emi.pk)
        is_paid = bool(payment)
        if not is_paid:
            emi_unpaid_total += emi.monthly_amount
        emi_rows.append({
            'title': emi.title,
            'type': emi.get_commitment_type_display(),
            'amount': emi.monthly_amount,
            'due_day': min(emi.due_bs_day, total_bs_days),
            'is_paid': is_paid,
            'installment': info,
        })

    net_savings = total_income - total_spent
    true_free_cash = total_income - self_spent - emi_unpaid_total
    savings_rate = (
        ((net_savings / total_income) * Decimal('100')).quantize(Decimal('0.1'))
        if total_income > 0
        else Decimal('0.0')
    )

    items_by_cat = defaultdict(list)
    totals_by_cat = defaultdict(Decimal)
    for exp in expenses:
        items_by_cat[exp.category].append(exp)
        totals_by_cat[exp.category] += exp.amount

    sorted_cats = sorted(totals_by_cat.items(), key=lambda kv: kv[1], reverse=True)
    categories = []
    for idx, (cat_code, cat_total) in enumerate(sorted_cats):
        pct = (
            ((cat_total / total_spent) * Decimal('100')).quantize(Decimal('0.1'))
            if total_spent > 0
            else Decimal('0.0')
        )
        # Accumulate duplicate item names within this category
        grouped_map = {}
        for exp in items_by_cat[cat_code]:
            key = exp.title.strip().lower()
            if key not in grouped_map:
                grouped_map[key] = {
                    'title': exp.title.strip(),
                    'amount': Decimal('0.00'),
                    'count': 0,
                    'dates': [],
                    'tags': [],
                }
            entry = grouped_map[key]
            entry['amount'] += exp.amount
            entry['count'] += 1
            date_lbl = _bs_label(exp.date)
            if date_lbl not in entry['dates']:
                entry['dates'].append(date_lbl)
            if exp.is_impulse and '[IMPULSE]' not in entry['tags']:
                entry['tags'].append('[IMPULSE]')
            if exp.is_paid_by_other:
                status = 'SETTLED' if exp.is_settled else 'OWED'
                tag = f'[PAID BY: {exp.paid_by.upper()} | {status}]'
                if tag not in entry['tags']:
                    entry['tags'].append(tag)
            if exp.note and f'"{exp.note}"' not in entry['tags']:
                entry['tags'].append(f'"{exp.note}"')

        grouped_items = sorted(grouped_map.values(), key=lambda g: g['amount'], reverse=True)
        categories.append({
            'code': cat_code,
            'label': Expense.Category(cat_code).label,
            'total': cat_total,
            'percentage': pct,
            'is_top_leak': idx == 0 and cat_total > 0,
            'items': items_by_cat[cat_code],
            'grouped_items': grouped_items,
        })

    iou_groups = defaultdict(Decimal)
    for exp in Expense.objects.filter(is_settled=False).exclude(paid_by=''):
        person = exp.paid_by.strip().title()
        if person:
            iou_groups[person] += exp.amount
    ious = sorted(iou_groups.items(), key=lambda x: x[1], reverse=True)

    return {
        'bs_year': bs_year,
        'bs_month': bs_month,
        'bs_month_name': bs_month_name,
        'ad_range': ad_range,
        'salary_amount': salary_amount,
        'pocket_money_entries': pocket_money_entries,
        'pocket_money_total': pocket_money_total,
        'total_income': total_income,
        'total_spent': total_spent,
        'self_spent': self_spent,
        'net_savings': net_savings,
        'true_free_cash': true_free_cash,
        'savings_rate': savings_rate,
        'impulse_total': impulse_total,
        'emi_unpaid_total': emi_unpaid_total,
        'categories': categories,
        'emis': emi_rows,
        'ious': ious,
        'expenses': expenses,
    }


def _draw_brutal_page(canvas, doc):
    """Draw the brutalist page background and footer."""
    canvas.saveState()
    canvas.setFillColor(CANVAS)
    canvas.rect(0, 0, A4[0], A4[1], stroke=0, fill=1)
    canvas.setFont('Helvetica-Bold', 8)
    canvas.setFillColor(INK)
    canvas.drawString(16 * mm, 10 * mm, 'FINANCY // PERSONAL MONEY TRACKER')
    canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f'PAGE {doc.page}')
    canvas.restoreState()


def generate_monthly_brutal_pdf(bs_year, bs_month):
    """Render a Neobrutalist monthly financial statement PDF and return its bytes."""
    data = build_monthly_report_data(bs_year, bs_month)
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'BrutalTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=20,
        textColor=INK,
    )
    sub_style = ParagraphStyle(
        'BrutalSub',
        parent=styles['Normal'],
        fontName='Courier-Bold',
        fontSize=9,
        textColor=INK,
    )
    sec_style = ParagraphStyle(
        'BrutalSection',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=14,
        textColor=INK,
        spaceBefore=6,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        'BrutalCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        textColor=INK,
    )
    cell_bold = ParagraphStyle(
        'BrutalCellBold',
        parent=cell_style,
        fontName='Helvetica-Bold',
    )

    content_width = A4[0] - 32 * mm
    story = []

    # Header Banner
    header_tbl = Table(
        [
            [Paragraph(f"FINANCY // {data['bs_month_name'].upper()} {data['bs_year']} BS STATEMENT", title_style)],
            [Paragraph(f"AD SPAN: {data['ad_range']}  |  ALL AMOUNTS IN NPR (Rs.)", sub_style)],
        ],
        colWidths=[content_width],
    )
    header_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), YELLOW),
        ('BOX', (0, 0), (-1, -1), 2.5, INK),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (0, 0), 8),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 8),
    ]))
    story.append(header_tbl)
    story.append(Spacer(1, 5 * mm))

    # 4-Column KPI Grid
    savings_bg = GREEN if data['net_savings'] >= 0 else RED
    total_money_cell = _fmt_rs(data['total_income'])
    if data['pocket_money_total'] > 0:
        total_money_cell += f"\n(Sal {_fmt_rs(data['salary_amount'])}\n+ PM {_fmt_rs(data['pocket_money_total'])})"
    kpi_tbl = Table(
        [
            ['TOTAL MONEY', 'TOTAL SPENT', 'NET SAVINGS', 'IMPULSE SPEND'],
            [
                total_money_cell,
                _fmt_rs(data['total_spent']),
                f"{_fmt_rs(data['net_savings'])}\n({data['savings_rate']}%)",
                _fmt_rs(data['impulse_total']),
            ],
        ],
        colWidths=[content_width / 4.0] * 4,
    )
    kpi_tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 2, INK),
        ('BACKGROUND', (0, 0), (0, -1), YELLOW),
        ('BACKGROUND', (1, 0), (1, -1), RED),
        ('BACKGROUND', (2, 0), (2, -1), savings_bg),
        ('BACKGROUND', (3, 0), (3, -1), WHITE),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 7.5),
        ('FONTNAME', (0, 1), (-1, 1), 'Courier-Bold'),
        ('FONTSIZE', (0, 1), (-1, 1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 5 * mm))

    # Pocket Money / Extra Income
    if data['pocket_money_entries']:
        story.append(Paragraph('POCKET MONEY & EXTRA INCOME', sec_style))
        pm_rows = [['BS DATE', 'TITLE & SOURCE', 'AMOUNT']]
        for pm in data['pocket_money_entries']:
            details = f'<b>{escape(pm.title)}</b>'
            extra = []
            if pm.source:
                extra.append(f'From: {escape(pm.source)}')
            if pm.note:
                extra.append(f'"{escape(pm.note)}"')
            if extra:
                details += '<br/>' + ' | '.join(extra)
            pm_rows.append([
                Paragraph(_bs_label(pm.date), cell_style),
                Paragraph(details, cell_style),
                f"+{_fmt_rs(pm.amount)}",
            ])
        pm_tbl = Table(
            pm_rows,
            colWidths=[content_width * 0.24, content_width * 0.54, content_width * 0.22],
            repeatRows=1,
        )
        pm_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 1.5, INK),
            ('BACKGROUND', (0, 0), (-1, 0), GREEN),
            ('BACKGROUND', (0, 1), (-1, -1), WHITE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('FONTNAME', (2, 1), (2, -1), 'Courier-Bold'),
            ('ALIGN', (2, 1), (2, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(pm_tbl)
        story.append(Spacer(1, 4 * mm))

    # Category Breakdown with Itemized Spendings
    story.append(Paragraph('CATEGORY BREAKDOWN & ITEMIZED SPENDINGS', sec_style))
    if data['categories']:
        for cat in data['categories']:
            leak_tag = ' [TOP SPENDING LEAK]' if cat['is_top_leak'] else ''
            cat_rows = [[
                Paragraph(f"<b>{escape(cat['label'].upper())}{leak_tag}</b>", cell_bold),
                f"{cat['percentage']}%",
                _fmt_rs(cat['total']),
            ]]
            for grp in cat['grouped_items']:
                count_suffix = f" ({grp['count']}x)" if grp['count'] > 1 else ''
                item_label = f"<b>{escape(grp['title'])}{count_suffix}</b>"
                if grp['tags']:
                    escaped_tags = [escape(t) for t in grp['tags']]
                    item_label += '<br/>' + ' '.join(escaped_tags)
                dates_str = ', '.join(grp['dates'][:3])
                if len(grp['dates']) > 3:
                    dates_str += f" (+{len(grp['dates']) - 3})"
                cat_rows.append([
                    Paragraph(item_label, cell_style),
                    Paragraph(dates_str, cell_style),
                    _fmt_rs(grp['amount']),
                ])

            cat_tbl = Table(
                cat_rows,
                colWidths=[content_width * 0.56, content_width * 0.23, content_width * 0.21],
            )
            hdr_bg = RED if cat['is_top_leak'] else YELLOW
            cat_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 1.5, INK),
                ('BACKGROUND', (0, 0), (-1, 0), hdr_bg),
                ('BACKGROUND', (0, 1), (-1, -1), WHITE),
                ('FONTNAME', (1, 0), (2, 0), 'Courier-Bold'),
                ('FONTNAME', (2, 1), (2, -1), 'Courier-Bold'),
                ('ALIGN', (1, 0), (2, 0), 'RIGHT'),
                ('ALIGN', (2, 1), (2, -1), 'RIGHT'),
                ('FONTSIZE', (0, 0), (-1, -1), 8.5),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(cat_tbl)
            story.append(Spacer(1, 3 * mm))
    else:
        story.append(Paragraph('No expenses recorded for this BS month.', cell_style))
        story.append(Spacer(1, 3 * mm))

    # EMI & Fixed Commitments
    if data['emis']:
        story.append(Paragraph('EMI & FIXED COMMITMENTS', sec_style))
        emi_rows = [['COMMITMENT', 'DUE DAY', 'TENURE', 'AMOUNT', 'STATUS']]
        for item in data['emis']:
            inst = item['installment']
            tenure = f"{inst['current']}/{inst['total']}" if inst['total'] else f"#{inst['current']}"
            emi_rows.append([
                item['title'],
                f"{data['bs_month_name']} {item['due_day']}",
                tenure,
                _fmt_rs(item['amount']),
                'PAID' if item['is_paid'] else 'PENDING',
            ])
        emi_tbl = Table(
            emi_rows,
            colWidths=[content_width * 0.34, content_width * 0.18, content_width * 0.14, content_width * 0.20, content_width * 0.14],
        )
        emi_style = [
            ('GRID', (0, 0), (-1, -1), 1.5, INK),
            ('BACKGROUND', (0, 0), (-1, 0), INK),
            ('TEXTCOLOR', (0, 0), (-1, 0), WHITE),
            ('BACKGROUND', (0, 1), (-1, -1), WHITE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('FONTNAME', (3, 1), (3, -1), 'Courier-Bold'),
            ('ALIGN', (3, 1), (3, -1), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]
        for row_idx, item in enumerate(data['emis'], start=1):
            emi_style.append(('BACKGROUND', (4, row_idx), (4, row_idx), GREEN if item['is_paid'] else YELLOW))
            emi_style.append(('FONTNAME', (4, row_idx), (4, row_idx), 'Helvetica-Bold'))
        emi_tbl.setStyle(TableStyle(emi_style))
        story.append(emi_tbl)
        story.append(Spacer(1, 4 * mm))

    # Unsettled IOUs
    if data['ious']:
        story.append(Paragraph('UNSETTLED IOUS (MONEY OWED)', sec_style))
        iou_rows = [['PERSON', 'AMOUNT OWED']]
        for person, owed in data['ious']:
            iou_rows.append([person, _fmt_rs(owed)])
        iou_tbl = Table(iou_rows, colWidths=[content_width * 0.65, content_width * 0.35])
        iou_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 1.5, INK),
            ('BACKGROUND', (0, 0), (-1, 0), BLUE),
            ('BACKGROUND', (0, 1), (-1, -1), WHITE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME', (1, 1), (1, -1), 'Courier-Bold'),
            ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(iou_tbl)
        story.append(Spacer(1, 4 * mm))

    # Full Monthly Transaction Ledger
    story.append(Paragraph('FULL TRANSACTION LEDGER', sec_style))
    if data['expenses']:
        exp_rows = [['BS DATE', 'ITEM & NOTES', 'CATEGORY', 'AMOUNT']]
        for exp in data['expenses']:
            tags = []
            if exp.is_impulse:
                tags.append('[IMPULSE]')
            if exp.is_paid_by_other:
                status = 'SETTLED' if exp.is_settled else 'OWED'
                tags.append(f'[PAID BY: {escape(exp.paid_by.upper())} | {status}]')
            if exp.note:
                tags.append(f'"{escape(exp.note)}"')
            item_html = f'<b>{escape(exp.title)}</b>'
            if tags:
                item_html += '<br/>' + ' '.join(tags)
            exp_rows.append([
                Paragraph(_bs_label(exp.date), cell_style),
                Paragraph(item_html, cell_style),
                Paragraph(exp.get_category_display(), cell_bold),
                _fmt_rs(exp.amount),
            ])
        exp_tbl = Table(
            exp_rows,
            colWidths=[content_width * 0.22, content_width * 0.40, content_width * 0.19, content_width * 0.19],
            repeatRows=1,
        )
        exp_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 1.5, INK),
            ('BACKGROUND', (0, 0), (-1, 0), INK),
            ('TEXTCOLOR', (0, 0), (-1, 0), WHITE),
            ('BACKGROUND', (0, 1), (-1, -1), WHITE),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('FONTNAME', (3, 1), (3, -1), 'Courier-Bold'),
            ('ALIGN', (3, 1), (3, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(exp_tbl)
    else:
        story.append(Paragraph('No transactions recorded.', cell_style))

    doc.build(story, onFirstPage=_draw_brutal_page, onLaterPages=_draw_brutal_page)
    return buf.getvalue()
