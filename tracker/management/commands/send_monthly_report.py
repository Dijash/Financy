from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError

from tracker.bs_utils import days_in_bs_month, get_today_bs
from tracker.pdf_report import build_monthly_report_data, generate_monthly_brutal_pdf


def send_brutal_monthly_email(bs_year, bs_month, recipient_email):
    """Build the brutal-style PDF report and email it to recipient_email."""
    data = build_monthly_report_data(bs_year, bs_month)
    pdf_bytes = generate_monthly_brutal_pdf(bs_year, bs_month)
    filename = f'financy_report_{bs_year}_{bs_month:02d}.pdf'

    subject = f"FINANCY // {data['bs_month_name'].upper()} {bs_year} BS Monthly Statement"
    text_body = (
        f"FINANCY // {data['bs_month_name'].upper()} {bs_year} BS ({data['ad_range']})\n\n"
        f"Monthly Salary : Rs. {data['salary_amount']:,.2f}\n"
        f"Total Spent    : Rs. {data['total_spent']:,.2f}\n"
        f"Net Savings    : Rs. {data['net_savings']:,.2f} ({data['savings_rate']}%)\n"
        f"Impulse Spend  : Rs. {data['impulse_total']:,.2f}\n\n"
        "Your brutalist monthly statement PDF is attached."
    )
    savings_color = '#00E676' if data['net_savings'] >= 0 else '#FF4D4D'
    html_body = f"""
    <div style="background:#F4F1EA;padding:24px;font-family:Helvetica,Arial,sans-serif;color:#111111;">
      <div style="max-width:600px;margin:0 auto;background:#FFFFFF;border:3px solid #111111;">
        <div style="background:#FFE600;border-bottom:3px solid #111111;padding:14px 18px;font-weight:bold;font-size:16px;">
          FINANCY // {data['bs_month_name'].upper()} {bs_year} BS STATEMENT
        </div>
        <div style="padding:18px;">
          <p style="margin-top:0;font-size:13px;"><strong>AD Span:</strong> {data['ad_range']}</p>
          <table style="width:100%;border-collapse:collapse;margin:12px 0;font-size:13px;">
            <tr>
              <td style="border:2px solid #111111;padding:10px;background:#FFE600;"><strong>SALARY</strong><br/>Rs. {data['salary_amount']:,.2f}</td>
              <td style="border:2px solid #111111;padding:10px;background:#FF4D4D;"><strong>SPENT</strong><br/>Rs. {data['total_spent']:,.2f}</td>
              <td style="border:2px solid #111111;padding:10px;background:{savings_color};"><strong>SAVINGS</strong><br/>Rs. {data['net_savings']:,.2f} ({data['savings_rate']}%)</td>
            </tr>
          </table>
          <p style="font-size:13px;margin-bottom:0;">Full category breakdown, EMIs, IOUs, and daily transactions are attached in <strong>{filename}</strong>.</p>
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
