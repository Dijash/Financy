from html import escape

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError

from tracker.bs_utils import BS_MONTH_NAMES, ad_to_bs, days_in_bs_month, get_today_bs
from tracker.pdf_report import build_monthly_report_data, generate_monthly_brutal_pdf


def send_brutal_monthly_email(bs_year, bs_month, recipient_email):
    """Build the brutal-style PDF report and email it with itemized category breakdown."""
    data = build_monthly_report_data(bs_year, bs_month)
    pdf_bytes = generate_monthly_brutal_pdf(bs_year, bs_month)
    filename = f'financy_report_{bs_year}_{bs_month:02d}.pdf'

    subject = f"FINANCY // {data['bs_month_name'].upper()} {bs_year} BS Monthly Statement"

    # Build plain-text category & accumulated item breakdown
    cat_lines = []
    for cat in data['categories']:
        cat_lines.append(f"- {cat['label']}: Rs. {cat['total']:,.2f} ({cat['percentage']}%)")
        for grp in cat['grouped_items']:
            qty = f" ({grp['count']}x)" if grp['count'] > 1 else ''
            cat_lines.append(f"    • {grp['title']}{qty} — Rs. {grp['amount']:,.2f}")
    cat_text_block = '\n'.join(cat_lines) if cat_lines else 'No expenses recorded.'

    text_body = (
        f"FINANCY // {data['bs_month_name'].upper()} {bs_year} BS ({data['ad_range']})\n\n"
        f"Monthly Salary : Rs. {data['salary_amount']:,.2f}\n"
        f"Pocket Money   : Rs. {data['pocket_money_total']:,.2f}\n"
        f"Total Money    : Rs. {data['total_income']:,.2f}\n"
        f"Total Spent    : Rs. {data['total_spent']:,.2f}\n"
        f"Net Savings    : Rs. {data['net_savings']:,.2f} ({data['savings_rate']}%)\n"
        f"Impulse Spend  : Rs. {data['impulse_total']:,.2f}\n\n"
        f"CATEGORY & ITEM BREAKDOWN:\n{cat_text_block}\n\n"
        f"Full brutalist statement PDF is attached ({filename})."
    )

    # Build HTML category & accumulated item breakdown
    cat_html_blocks = []
    for cat in data['categories']:
        hdr_bg = '#FF4D4D' if cat['is_top_leak'] else '#FFE600'
        item_rows = ''.join(
            f"<tr><td style='border-top:1px solid #111111;padding:6px 8px;'>{escape(grp['title'])}"
            f"{' (' + str(grp['count']) + 'x)' if grp['count'] > 1 else ''}</td>"
            f"<td style='border-top:1px solid #111111;padding:6px 8px;text-align:right;font-family:monospace;'>Rs. {grp['amount']:,.2f}</td></tr>"
            for grp in cat['grouped_items']
        )
        cat_html_blocks.append(
            f"<table style='width:100%;border-collapse:collapse;border:2px solid #111111;margin-bottom:10px;font-size:12px;'>"
            f"<tr style='background:{hdr_bg};'><th style='text-align:left;padding:6px 8px;'>{escape(cat['label'].upper())} ({cat['percentage']}%)</th>"
            f"<th style='text-align:right;padding:6px 8px;font-family:monospace;'>Rs. {cat['total']:,.2f}</th></tr>"
            f"{item_rows}</table>"
        )
    cat_html = ''.join(cat_html_blocks) if cat_html_blocks else '<p style="font-size:13px;">No expenses recorded.</p>'

    savings_color = '#00E676' if data['net_savings'] >= 0 else '#FF4D4D'
    html_body = f"""
    <div style="background:#F4F1EA;padding:24px;font-family:Helvetica,Arial,sans-serif;color:#111111;">
      <div style="max-width:640px;margin:0 auto;background:#FFFFFF;border:3px solid #111111;">
        <div style="background:#FFE600;border-bottom:3px solid #111111;padding:14px 18px;font-weight:bold;font-size:16px;">
          FINANCY // {data['bs_month_name'].upper()} {bs_year} BS STATEMENT
        </div>
        <div style="padding:18px;">
          <p style="margin-top:0;font-size:13px;"><strong>AD Span:</strong> {data['ad_range']}</p>
          <table style="width:100%;border-collapse:collapse;margin:12px 0;font-size:13px;">
            <tr>
              <td style="border:2px solid #111111;padding:10px;background:#FFE600;"><strong>TOTAL MONEY</strong><br/>Rs. {data['total_income']:,.2f}<br/><span style="font-size:11px;">Sal Rs. {data['salary_amount']:,.2f} + PM Rs. {data['pocket_money_total']:,.2f}</span></td>
              <td style="border:2px solid #111111;padding:10px;background:#FF4D4D;"><strong>TOTAL SPENT</strong><br/>Rs. {data['total_spent']:,.2f}</td>
              <td style="border:2px solid #111111;padding:10px;background:{savings_color};"><strong>NET SAVINGS</strong><br/>Rs. {data['net_savings']:,.2f} ({data['savings_rate']}%)</td>
            </tr>
          </table>
          <h3 style="margin:16px 0 8px;font-size:13px;text-transform:uppercase;">Spending by Category &amp; Item</h3>
          {cat_html}
          <p style="font-size:12px;margin-bottom:0;">Full statement PDF (including EMIs, IOUs, Pocket Money &amp; Ledger) is attached in <strong>{filename}</strong>.</p>
        </div>
      </div>
    </div>
    """

    email = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient_email],
    )
    email.attach_alternative(html_body, 'text/html')
    email.attach(filename, pdf_bytes, 'application/pdf')
    email.send(fail_silently=False)
    return filename


class Command(BaseCommand):
    help = 'Send the brutal-style monthly PDF spending & savings report via email.'

    def add_arguments(self, parser):
        parser.add_argument('--bs-month', type=str, help='BS month in YYYY-MM format (defaults to current BS month).')
        parser.add_argument('--to', type=str, help='Recipient email (defaults to FINANCY_REPORT_EMAIL or superuser email).')
        parser.add_argument(
            '--only-if-month-end',
            action='store_true',
            help='Only send if today is the last day of the current BS month (for daily cron jobs).',
        )

    def handle(self, *args, **options):
        today_bs = get_today_bs()

        if options['only_if_month_end']:
            last_day = days_in_bs_month(today_bs.year, today_bs.month)
            if today_bs.day != last_day:
                self.stdout.write(
                    f'Skipping: today is {today_bs.year}-{today_bs.month:02d}-{today_bs.day:02d} BS '
                    f'(month ends on day {last_day}).'
                )
                return

        if options['bs_month']:
            try:
                parts = options['bs_month'].strip().split('-')
                bs_year, bs_month = int(parts[0]), int(parts[1])
                if not (1 <= bs_month <= 12):
                    raise ValueError
            except (ValueError, IndexError):
                raise CommandError('Invalid --bs-month format. Use YYYY-MM (e.g. 2083-08).')
        else:
            bs_year, bs_month = today_bs.year, today_bs.month

        recipient = (options['to'] or getattr(settings, 'FINANCY_REPORT_EMAIL', '') or '').strip()
        if not recipient:
            User = get_user_model()
            superuser = User.objects.filter(is_active=True, is_superuser=True).exclude(email='').first()
            if superuser:
                recipient = superuser.email

        if not recipient:
            raise CommandError('No recipient email found. Pass --to or set FINANCY_REPORT_EMAIL.')

        filename = send_brutal_monthly_email(bs_year, bs_month, recipient)
        self.stdout.write(self.style.SUCCESS(f'Sent {filename} to {recipient}.'))
