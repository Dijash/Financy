from decimal import Decimal

from django.core.management.base import BaseCommand

from tracker.bs_utils import BS_MONTH_NAMES, bs_to_ad, get_prev_next_bs_month, get_today_bs
from tracker.models import CalendarMarker, EMIPayment, EMIPlan, Expense, MonthlySalary


class Command(BaseCommand):
    help = 'Populate the current BS month with sample salary, expenses, markers, and EMIs, or --clear to wipe.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Remove all salary, expense, calendar marker, and EMI records.',
        )

    def handle(self, *args, **options):
        if options['clear']:
            emi_pay_count, _ = EMIPayment.objects.all().delete()
            emi_plan_count, _ = EMIPlan.objects.all().delete()
            marker_count, _ = CalendarMarker.objects.all().delete()
            exp_count, _ = Expense.objects.all().delete()
            sal_count, _ = MonthlySalary.objects.all().delete()
            self.stdout.write(
                self.style.SUCCESS(
                    f'Cleared {exp_count} expense(s), {sal_count} salary record(s), '
                    f'{marker_count} marker(s), {emi_plan_count} EMI plan(s), and {emi_pay_count} EMI payment(s).'
                )
            )
            return

        today_bs = get_today_bs()
        bs_year, bs_month, bs_day = today_bs.year, today_bs.month, today_bs.day
        month_name = BS_MONTH_NAMES.get(bs_month, str(bs_month))

        salary_received_ad = bs_to_ad(bs_year, bs_month, 1)
        MonthlySalary.objects.update_or_create(
            bs_year=bs_year,
            bs_month=bs_month,
            defaults={
                'amount': Decimal('4500.00'),
                'received_date': salary_received_ad,
                'note': 'Monthly Net Salary (Demo)',
            },
        )

        def clamp_bs_to_ad(target_bs_day):
            return bs_to_ad(bs_year, bs_month, min(target_bs_day, bs_day))

        sample_expenses = [
            ('Apartment Rent & Utilities', Decimal('1650.00'), Expense.Category.BILLS, 1, False),
            ('Weekly Groceries', Decimal('142.80'), Expense.Category.FOOD, 2, False),
            ('Metro Pass & Fuel', Decimal('85.00'), Expense.Category.TRANSIT, 3, False),
            ('Gym Membership', Decimal('55.00'), Expense.Category.HEALTH, 4, False),
            ('Mechanical Keyboard Keycaps', Decimal('129.99'), Expense.Category.SHOPPING, 5, True),
            ('Specialty Coffee & Pastries', Decimal('24.50'), Expense.Category.FOOD, 6, False),
            ('Late-Night Food Delivery', Decimal('48.75'), Expense.Category.FOOD, 8, True),
            ('Concert Tickets', Decimal('180.00'), Expense.Category.ENTERTAINMENT, 10, True),
            ('Internet & Mobile Plan', Decimal('95.00'), Expense.Category.BILLS, 11, False),
            ('Pharmacy & Vitamins', Decimal('38.40'), Expense.Category.HEALTH, 12, False),
        ]

        exp_created = 0
        for title, amount, category, day_num, is_impulse in sample_expenses:
            _, created = Expense.objects.get_or_create(
                title=title,
                amount=amount,
                category=category,
                date=clamp_bs_to_ad(day_num),
                is_impulse=is_impulse,
            )
            if created:
                exp_created += 1

        sample_markers = [
            (
                salary_received_ad,
                'Monthly Salary Credited',
                CalendarMarker.MarkerType.SALARY,
                Decimal('4500.00'),
            ),
            (
                bs_to_ad(bs_year, bs_month, 5),
                'House Rent Due',
                CalendarMarker.MarkerType.BILL,
                Decimal('1650.00'),
            ),
            (
                bs_to_ad(bs_year, bs_month, 15),
                'Freelance Side Bonus',
                CalendarMarker.MarkerType.INCOME,
                Decimal('350.00'),
            ),
            (
                bs_to_ad(bs_year, bs_month, 25),
                'Review Monthly Impulse Spend',
                CalendarMarker.MarkerType.NOTE,
                None,
            ),
        ]

        marker_created = 0
        for marker_date, title, marker_type, amount in sample_markers:
            _, created = CalendarMarker.objects.get_or_create(
                date=marker_date,
                title=title,
                marker_type=marker_type,
                defaults={'amount': amount},
            )
            if created:
                marker_created += 1

        # Sample EMIs: one paid for current BS month, one upcoming
        (prev1_y, prev1_m), _ = get_prev_next_bs_month(bs_year, bs_month)
        (prev2_y, prev2_m), _ = get_prev_next_bs_month(prev1_y, prev1_m)

        paid_emi, _ = EMIPlan.objects.get_or_create(
            title='Laptop EMI',
            defaults={
                'commitment_type': EMIPlan.CommitmentType.EMI,
                'monthly_amount': Decimal('220.00'),
                'due_bs_day': 5,
                'start_bs_year': prev2_y,
                'start_bs_month': prev2_m,
                'total_months': 12,
                'is_active': True,
            },
        )

        if not EMIPayment.objects.filter(emi_plan=paid_emi, bs_year=bs_year, bs_month=bs_month).exists():
            paid_ad = clamp_bs_to_ad(paid_emi.due_bs_day)
            emi_expense = Expense.objects.create(
                title=f'{paid_emi.title} (EMI #3/12)',
                amount=paid_emi.monthly_amount,
                category=Expense.Category.EMI,
                date=paid_ad,
                is_impulse=False,
            )
            EMIPayment.objects.create(
                emi_plan=paid_emi,
                bs_year=bs_year,
                bs_month=bs_month,
                paid_date=paid_ad,
                amount_paid=paid_emi.monthly_amount,
                expense=emi_expense,
            )

        EMIPlan.objects.get_or_create(
            title='Bike Loan',
            defaults={
                'commitment_type': EMIPlan.CommitmentType.EMI,
                'monthly_amount': Decimal('310.00'),
                'due_bs_day': min(bs_day + 1, 29),
                'start_bs_year': prev1_y,
                'start_bs_month': prev1_m,
                'total_months': 24,
                'is_active': True,
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                f'Seeded {month_name} {bs_year} BS: salary Rs. 4,500.00, {exp_created} expense(s), '
                f'{marker_created} marker(s), and 2 sample EMI plans.'
            )
        )
