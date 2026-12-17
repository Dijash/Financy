from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .bs_utils import (
    BS_MONTHS,
    BS_MONTH_NAMES,
    ad_to_bs,
    bs_to_ad,
    build_bs_month_grid,
    days_in_bs_month,
    get_prev_next_bs_month,
    get_today_bs,
)
from .decorators import admin_only
from .models import CalendarMarker, EMIPayment, EMIPlan, Expense, ExtraIncome, MonthlySalary


def _parse_bs_month_param(month_str):
    """Parse 'YYYY-MM' into (bs_year, bs_month), falling back to today's BS year/month."""
    today_bs = get_today_bs()
    if month_str:
        try:
            parts = month_str.strip().split('-')
            if len(parts) == 2:
                year, month = int(parts[0]), int(parts[1])
                if 1 <= month <= 12 and 2000 <= year <= 2100:
                    return year, month
        except (ValueError, TypeError):
            pass
    return today_bs.year, today_bs.month


def _parse_bs_fields(post_data, fallback_bs):
    """Parse bs_year, bs_month, bs_day integers from POST data with safe fallback."""
    try:
        bs_year = int(post_data.get('bs_year', fallback_bs.year))
        bs_month = int(post_data.get('bs_month', fallback_bs.month))
        bs_day = int(post_data.get('bs_day', fallback_bs.day))
        if not (2000 <= bs_year <= 2100 and 1 <= bs_month <= 12):
            raise ValueError('Out of range')
        return bs_year, bs_month, bs_day
    except (ValueError, TypeError):
        return fallback_bs.year, fallback_bs.month, fallback_bs.day


def _dashboard_bs_redirect(bs_year, bs_month):
    return redirect(f"{reverse('dashboard')}?bs_month={bs_year:04d}-{bs_month:02d}")


def admin_login_view(request):
    """Authenticate an active superuser and redirect to the dashboard."""
    if request.user.is_authenticated and request.user.is_active and request.user.is_superuser:
        return redirect('/')

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.is_active and user.is_superuser:
                login(request, user)
                return redirect('/')
            form.add_error(None, 'Access Denied: Admin credentials required')
    else:
        form = AuthenticationForm(request)

    return render(request, 'tracker/login.html', {'form': form})


def admin_logout_view(request):
    """Log out the current user on POST and redirect to the login page."""
    if request.method == 'POST':
        logout(request)
    return redirect('/login/')


@admin_only
def dashboard_view(request):
    """Render the BS-native monthly money tracker dashboard with calendar and analytics."""
    today_bs = get_today_bs()
    bs_year, bs_month = _parse_bs_month_param(request.GET.get('bs_month'))
    bs_month_str = f'{bs_year:04d}-{bs_month:02d}'
    bs_month_name = BS_MONTH_NAMES.get(bs_month, str(bs_month))

    total_bs_days = days_in_bs_month(bs_year, bs_month)
    start_ad = bs_to_ad(bs_year, bs_month, 1)
    end_ad = bs_to_ad(bs_year, bs_month, total_bs_days)

    if start_ad.year == end_ad.year:
        ad_range_label = f'{start_ad:%b} {start_ad.day} – {end_ad:%b} {end_ad.day}, {end_ad.year}'
    else:
        ad_range_label = (
            f'{start_ad:%b} {start_ad.day}, {start_ad.year} – '
            f'{end_ad:%b} {end_ad.day}, {end_ad.year}'
        )

    prev_ym, next_ym = get_prev_next_bs_month(bs_year, bs_month)
    prev_bs_month = f'{prev_ym[0]:04d}-{prev_ym[1]:02d}'
    next_bs_month = f'{next_ym[0]:04d}-{next_ym[1]:02d}'

    salary_obj = MonthlySalary.objects.filter(bs_year=bs_year, bs_month=bs_month).first()
    salary_amount = salary_obj.amount if salary_obj else Decimal('0.00')
    salary_note = salary_obj.note if salary_obj else ''
    received_bs_day = (
        ad_to_bs(salary_obj.received_date).day
        if (salary_obj and salary_obj.received_date)
        else None
    )

    expenses = Expense.objects.filter(date__range=(start_ad, end_ad))
    markers = CalendarMarker.objects.filter(date__range=(start_ad, end_ad))
    pocket_money_entries = ExtraIncome.objects.filter(date__range=(start_ad, end_ad))
    pocket_money_total = pocket_money_entries.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    total_income = salary_amount + pocket_money_total

    total_spent = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    remaining_balance = total_income - total_spent

    if total_income > 0:
        spent_percentage = ((total_spent / total_income) * Decimal('100')).quantize(Decimal('0.1'))
    else:
        spent_percentage = Decimal('0.0')
    spent_bar_percentage = min(spent_percentage, Decimal('100.0'))

    if (bs_year, bs_month) == (today_bs.year, today_bs.month):
        elapsed_days = today_bs.day
    else:
        elapsed_days = total_bs_days

    daily_average = (total_spent / Decimal(elapsed_days)).quantize(Decimal('0.01'))
    projected_spend = (daily_average * Decimal(total_bs_days)).quantize(Decimal('0.01'))
    projected_over_salary = total_income > 0 and projected_spend > total_income

    impulse_total = (
        expenses.filter(is_impulse=True).aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )

    # Category breakdown sorted descending by total
    raw_categories = (
        expenses.values('category')
        .annotate(total=Sum('amount'))
        .order_by('-total')
    )
    category_breakdown = []
    for idx, row in enumerate(raw_categories):
        cat_code = row['category']
        cat_total = row['total'] or Decimal('0.00')
        cat_pct = (
            ((cat_total / total_spent) * Decimal('100')).quantize(Decimal('0.1'))
            if total_spent > 0
            else Decimal('0.0')
        )
        category_breakdown.append({
            'category': cat_code,
            'label': Expense.Category(cat_code).label,
            'total': cat_total,
            'percentage': cat_pct,
            'is_top_leak': idx == 0 and cat_total > 0,
        })

    # Group expenses by AD date and BS day
    expenses_by_ad_date = defaultdict(list)
    daily_bs_totals = defaultdict(Decimal)
    for exp in expenses:
        expenses_by_ad_date[exp.date].append(exp)
        bs_d = ad_to_bs(exp.date)
        if bs_d.year == bs_year and bs_d.month == bs_month:
            daily_bs_totals[bs_d.day] += exp.amount

    max_daily = max(daily_bs_totals.values(), default=Decimal('0.00'))
    daily_bars = []
    for day_num in range(1, total_bs_days + 1):
        amount = daily_bs_totals.get(day_num, Decimal('0.00'))
        height_pct = int(round((amount / max_daily) * 100)) if max_daily > 0 else 0
        daily_bars.append({
            'day_num': day_num,
            'amount': amount,
            'height_pct': height_pct,
        })

    # Enrich BS calendar grid with expenses, markers, salary received flag, and EMIs
    all_active_emis = EMIPlan.objects.filter(is_active=True)
    payments_by_plan = {
        p.emi_plan_id: p
        for p in EMIPayment.objects.filter(bs_year=bs_year, bs_month=bs_month)
    }

    active_emis = []
    emis_by_due_day = defaultdict(list)
    for emi in all_active_emis:
        info = emi.installment_info(bs_year, bs_month)
        if info is None:
            continue
        payment = payments_by_plan.get(emi.pk)
        effective_due_day = min(emi.due_bs_day, total_bs_days)
        emi.installment = info
        emi.payment = payment
        emi.is_paid = bool(payment)
        emi.effective_due_day = effective_due_day
        active_emis.append(emi)
        emis_by_due_day[effective_due_day].append(emi)

    emi_total_commitment = sum((e.monthly_amount for e in active_emis), Decimal('0.00'))
    emi_paid_total = sum((e.monthly_amount for e in active_emis if e.is_paid), Decimal('0.00'))
    emi_unpaid_total = sum((e.monthly_amount for e in active_emis if not e.is_paid), Decimal('0.00'))

    # Self-spent vs. paid-by-others cash math
    self_spent = (
        expenses.filter(Q(paid_by='') | Q(is_settled=True)).aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )
    third_party_month_total = (
        expenses.filter(is_settled=False).exclude(paid_by='').aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )
    true_free_cash = total_income - self_spent - emi_unpaid_total

    # Per-person IOU aggregation across all unsettled third-party expenses & orphan EMI payments
    iou_groups = defaultdict(list)
    unsettled_expenses = Expense.objects.filter(is_settled=False).exclude(paid_by='')
    for exp in unsettled_expenses:
        person_key = exp.paid_by.strip().title()
        if not person_key:
            continue
        bs_d = ad_to_bs(exp.date)
        iou_groups[person_key].append({
            'id': exp.pk,
            'emi_payment_id': None,
            'title': exp.title,
            'amount': exp.amount,
            'bs_date_label': f'{bs_d.day} {BS_MONTH_NAMES.get(bs_d.month, str(bs_d.month))} {bs_d.year}',
            'note': exp.note,
            'is_emi': exp.category == Expense.Category.EMI,
        })

    orphan_emi_payments = (
        EMIPayment.objects.filter(is_settled=False, expense__isnull=True)
        .exclude(paid_by='')
        .select_related('emi_plan')
    )
    for pay in orphan_emi_payments:
        person_key = pay.paid_by.strip().title()
        if not person_key:
            continue
        bs_d = ad_to_bs(pay.paid_date)
        iou_groups[person_key].append({
            'id': None,
            'emi_payment_id': pay.pk,
            'title': pay.emi_plan.title,
            'amount': pay.amount_paid,
            'bs_date_label': f'{bs_d.day} {BS_MONTH_NAMES.get(bs_d.month, str(bs_d.month))} {bs_d.year}',
            'note': pay.note,
            'is_emi': True,
        })

    iou_summary = []
    for person, items in iou_groups.items():
        owed = sum((item['amount'] for item in items), Decimal('0.00'))
        iou_summary.append({
            'person': person,
            'total_owed': owed,
            'count': len(items),
            'items': items,
        })
    iou_summary.sort(key=lambda entry: entry['total_owed'], reverse=True)
    total_iou_owed = sum((entry['total_owed'] for entry in iou_summary), Decimal('0.00'))

    markers_by_ad_date = defaultdict(list)
    for marker in markers:
        markers_by_ad_date[marker.date].append(marker)

    pocket_by_ad_date = defaultdict(Decimal)
    for pm in pocket_money_entries:
        pocket_by_ad_date[pm.date] += pm.amount

    calendar_weeks = build_bs_month_grid(bs_year, bs_month)
    for week in calendar_weeks:
        for day in week:
            if day is None:
                continue
            day_expenses = expenses_by_ad_date.get(day['ad_date'], [])
            day_markers = markers_by_ad_date.get(day['ad_date'], [])
            day['expenses'] = day_expenses
            day['expense_total'] = sum((e.amount for e in day_expenses), Decimal('0.00'))
            day['pocket_money_total'] = pocket_by_ad_date.get(day['ad_date'], Decimal('0.00'))
            day['markers'] = day_markers
            day['emis'] = emis_by_due_day.get(day['bs_day'], [])
            day['is_salary_received'] = (
                (salary_obj is not None and salary_obj.received_date == day['ad_date'])
                or any(m.marker_type == CalendarMarker.MarkerType.SALARY for m in day_markers)
            )

    context = {
        'bs_year': bs_year,
        'bs_month': bs_month,
        'bs_month_name': bs_month_name,
        'bs_month_str': bs_month_str,
        'ad_range_label': ad_range_label,
        'prev_bs_month': prev_bs_month,
        'next_bs_month': next_bs_month,
        'bs_months_list': BS_MONTHS,
        'bs_years_list': range(2080, 2091),
        'bs_days_list': range(1, 33),
        'today_bs': today_bs,
        'salary_amount': salary_amount,
        'salary_note': salary_note,
        'received_bs_day': received_bs_day,
        'pocket_money_entries': pocket_money_entries,
        'pocket_money_total': pocket_money_total,
        'total_income': total_income,
        'expenses': expenses,
        'markers': markers,
        'marker_types': CalendarMarker.MarkerType.choices,
        'total_spent': total_spent,
        'remaining_balance': remaining_balance,
        'spent_percentage': spent_percentage,
        'spent_bar_percentage': spent_bar_percentage,
        'daily_average': daily_average,
        'projected_spend': projected_spend,
        'projected_over_salary': projected_over_salary,
        'impulse_total': impulse_total,
        'category_breakdown': category_breakdown,
        'daily_bars': daily_bars,
        'days_in_month': total_bs_days,
        'elapsed_days': elapsed_days,
        'calendar_weeks': calendar_weeks,
        'categories': Expense.Category.choices,
        'passkeys': request.user.passkeys.all(),
        'active_emis': active_emis,
        'emi_total_commitment': emi_total_commitment,
        'emi_paid_total': emi_paid_total,
        'emi_unpaid_total': emi_unpaid_total,
        'self_spent': self_spent,
        'third_party_month_total': third_party_month_total,
        'true_free_cash': true_free_cash,
        'iou_summary': iou_summary,
        'total_iou_owed': total_iou_owed,
        'commitment_types': EMIPlan.CommitmentType.choices,
    }
    return render(request, 'tracker/dashboard.html', context)


@admin_only
@require_POST
def set_salary_view(request):
    """Create or update MonthlySalary for (bs_year, bs_month) and optional received_date."""
    today_bs = get_today_bs()
    try:
        bs_year = int(request.POST.get('bs_year', today_bs.year))
        bs_month = int(request.POST.get('bs_month', today_bs.month))
        if not (2000 <= bs_year <= 2100 and 1 <= bs_month <= 12):
            raise ValueError('Invalid BS month')
    except (ValueError, TypeError):
        bs_year, bs_month = today_bs.year, today_bs.month

    raw_amount = (request.POST.get('amount') or '').strip()
    note = (request.POST.get('note') or '').strip()[:150]
    raw_received_day = (request.POST.get('received_bs_day') or '').strip()

    try:
        amount = Decimal(raw_amount)
        if amount < 0:
            raise InvalidOperation('Negative salary')
    except (InvalidOperation, ValueError):
        messages.error(request, 'Please enter a valid non-negative salary amount.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    received_date = None
    if raw_received_day:
        try:
            received_day = int(raw_received_day)
            received_date = bs_to_ad(bs_year, bs_month, received_day)
        except (ValueError, TypeError):
            messages.error(request, 'Invalid salary received BS day.')
            return _dashboard_bs_redirect(bs_year, bs_month)

    defaults = {'amount': amount, 'note': note}
    if received_date is not None:
        defaults['received_date'] = received_date

    MonthlySalary.objects.update_or_create(
        bs_year=bs_year,
        bs_month=bs_month,
        defaults=defaults,
    )

    if received_date is not None:
        start_ad = bs_to_ad(bs_year, bs_month, 1)
        end_ad = bs_to_ad(bs_year, bs_month, days_in_bs_month(bs_year, bs_month))
        existing_salary_marker = CalendarMarker.objects.filter(
            date__range=(start_ad, end_ad),
            marker_type=CalendarMarker.MarkerType.SALARY,
        ).first()
        if existing_salary_marker:
            existing_salary_marker.date = received_date
            existing_salary_marker.amount = amount
            existing_salary_marker.save()
        else:
            CalendarMarker.objects.create(
                date=received_date,
                title='Salary Received',
                marker_type=CalendarMarker.MarkerType.SALARY,
                amount=amount,
            )

    month_name = BS_MONTH_NAMES.get(bs_month, str(bs_month))
    messages.success(request, f'Salary updated for {month_name} {bs_year} BS.')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def add_expense_view(request):
    """Validate and save a new Expense from BS date fields and redirect to its BS month."""
    today_bs = get_today_bs()
    bs_year, bs_month, bs_day = _parse_bs_fields(request.POST, today_bs)

    title = (request.POST.get('title') or '').strip()[:120]
    raw_amount = (request.POST.get('amount') or '').strip()
    category = request.POST.get('category') or Expense.Category.OTHER
    is_impulse = bool(request.POST.get('is_impulse'))
    paid_by = (request.POST.get('paid_by') or '').strip()[:80]
    note = (request.POST.get('note') or '').strip()[:255]

    if not title:
        messages.error(request, 'Expense title is required.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    try:
        amount = Decimal(raw_amount)
        if amount <= 0:
            raise InvalidOperation('Amount must be positive')
    except (InvalidOperation, ValueError):
        messages.error(request, 'Please enter a valid positive expense amount.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    if category not in Expense.Category.values:
        category = Expense.Category.OTHER

    expense_date = bs_to_ad(bs_year, bs_month, bs_day)
    Expense.objects.create(
        title=title,
        amount=amount,
        category=category,
        date=expense_date,
        is_impulse=is_impulse,
        paid_by=paid_by,
        note=note,
        is_settled=False,
    )
    messages.success(request, f'Added "{title}".')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
def delete_expense_view(request, pk):
    """Delete an Expense by pk on POST and redirect back to its BS month."""
    if request.method != 'POST':
        return redirect('dashboard')

    expense = get_object_or_404(Expense, pk=pk)
    bs_d = ad_to_bs(expense.date)
    expense.delete()
    messages.success(request, 'Expense deleted.')
    return _dashboard_bs_redirect(bs_d.year, bs_d.month)


@admin_only
@require_POST
def add_marker_view(request):
    """Create a CalendarMarker from BS date fields and sync SALARY marker with MonthlySalary."""
    today_bs = get_today_bs()
    bs_year, bs_month, bs_day = _parse_bs_fields(request.POST, today_bs)

    title = (request.POST.get('title') or '').strip()[:100]
    marker_type = request.POST.get('marker_type') or CalendarMarker.MarkerType.NOTE
    raw_amount = (request.POST.get('amount') or '').strip()

    if not title:
        messages.error(request, 'Marker title is required.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    if marker_type not in CalendarMarker.MarkerType.values:
        marker_type = CalendarMarker.MarkerType.NOTE

    amount = None
    if raw_amount:
        try:
            amount = Decimal(raw_amount)
            if amount < 0:
                raise InvalidOperation('Negative amount')
        except (InvalidOperation, ValueError):
            messages.error(request, 'Please enter a valid non-negative marker amount.')
            return _dashboard_bs_redirect(bs_year, bs_month)

    ad_date = bs_to_ad(bs_year, bs_month, bs_day)
    CalendarMarker.objects.create(
        date=ad_date,
        title=title,
        marker_type=marker_type,
        amount=amount,
    )

    if marker_type == CalendarMarker.MarkerType.SALARY:
        salary_obj, created = MonthlySalary.objects.get_or_create(
            bs_year=bs_year,
            bs_month=bs_month,
            defaults={
                'amount': amount if amount is not None else Decimal('0.00'),
                'received_date': ad_date,
            },
        )
        if not created:
            salary_obj.received_date = ad_date
            if amount is not None and salary_obj.amount == Decimal('0.00'):
                salary_obj.amount = amount
            salary_obj.save()

    log_as_expense = bool(request.POST.get('log_as_expense'))
    if (
        log_as_expense
        and amount is not None
        and amount > 0
        and marker_type in (CalendarMarker.MarkerType.BILL, CalendarMarker.MarkerType.NOTE)
    ):
        exp_category = (
            Expense.Category.BILLS
            if marker_type == CalendarMarker.MarkerType.BILL
            else Expense.Category.OTHER
        )
        Expense.objects.create(
            title=title[:120],
            amount=amount,
            category=exp_category,
            date=ad_date,
            is_impulse=False,
        )
        messages.success(request, f'Added marker "{title}" and logged Rs. {amount} expense.')
    else:
        messages.success(request, f'Added calendar marker "{title}".')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
def delete_marker_view(request, pk):
    """Delete a CalendarMarker by pk on POST and redirect back to the active BS month."""
    if request.method != 'POST':
        return redirect('dashboard')

    marker = get_object_or_404(CalendarMarker, pk=pk)
    raw_bs_month = request.POST.get('bs_month')
    if raw_bs_month:
        bs_year, bs_month = _parse_bs_month_param(raw_bs_month)
    else:
        bs_d = ad_to_bs(marker.date)
        bs_year, bs_month = bs_d.year, bs_d.month

    marker.delete()
    messages.success(request, 'Calendar marker deleted.')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def add_emi_view(request):
    """Create a new EMIPlan or fixed commitment and redirect to the active BS month."""
    today_bs = get_today_bs()
    redirect_year, redirect_month = _parse_bs_month_param(request.POST.get('active_bs_month'))

    title = (request.POST.get('title') or '').strip()[:120]
    commitment_type = request.POST.get('commitment_type') or EMIPlan.CommitmentType.EMI
    raw_amount = (request.POST.get('monthly_amount') or '').strip()
    raw_due_day = (request.POST.get('due_bs_day') or '1').strip()
    raw_start_year = (request.POST.get('start_bs_year') or str(today_bs.year)).strip()
    raw_start_month = (request.POST.get('start_bs_month') or str(today_bs.month)).strip()
    raw_total_months = (request.POST.get('total_months') or '').strip()

    if not title:
        messages.error(request, 'Commitment title is required.')
        return _dashboard_bs_redirect(redirect_year, redirect_month)

    if commitment_type not in EMIPlan.CommitmentType.values:
        commitment_type = EMIPlan.CommitmentType.EMI

    try:
        monthly_amount = Decimal(raw_amount)
        if monthly_amount <= 0:
            raise InvalidOperation('Amount must be positive')
    except (InvalidOperation, ValueError):
        messages.error(request, 'Please enter a valid positive monthly amount.')
        return _dashboard_bs_redirect(redirect_year, redirect_month)

    try:
        due_bs_day = max(1, min(32, int(raw_due_day)))
        start_bs_year = int(raw_start_year)
        start_bs_month = int(raw_start_month)
        if not (2000 <= start_bs_year <= 2100 and 1 <= start_bs_month <= 12):
            raise ValueError('Invalid start BS year/month')
    except (ValueError, TypeError):
        messages.error(request, 'Invalid BS due day or start month.')
        return _dashboard_bs_redirect(redirect_year, redirect_month)

    total_months = None
    if raw_total_months:
        try:
            total_months = int(raw_total_months)
            if total_months < 1:
                raise ValueError('Tenure must be at least 1 month')
        except (ValueError, TypeError):
            messages.error(request, 'Total months must be a positive integer.')
            return _dashboard_bs_redirect(redirect_year, redirect_month)

    EMIPlan.objects.create(
        title=title,
        commitment_type=commitment_type,
        monthly_amount=monthly_amount,
        due_bs_day=due_bs_day,
        start_bs_year=start_bs_year,
        start_bs_month=start_bs_month,
        total_months=total_months,
        is_active=True,
    )
    if not request.POST.get('active_bs_month'):
        redirect_year, redirect_month = start_bs_year, start_bs_month

    messages.success(request, f'Added commitment "{title}".')
    return _dashboard_bs_redirect(redirect_year, redirect_month)


@admin_only
@require_POST
def toggle_emi_payment_view(request, pk):
    """Toggle EMI payment for (emi_plan, bs_year, bs_month), syncing its linked Expense."""
    today_bs = get_today_bs()
    emi = get_object_or_404(EMIPlan, pk=pk)

    try:
        bs_year = int(request.POST.get('bs_year', today_bs.year))
        bs_month = int(request.POST.get('bs_month', today_bs.month))
        if not (2000 <= bs_year <= 2100 and 1 <= bs_month <= 12):
            raise ValueError('Invalid BS month')
    except (ValueError, TypeError):
        bs_year, bs_month = today_bs.year, today_bs.month

    existing = EMIPayment.objects.filter(
        emi_plan=emi,
        bs_year=bs_year,
        bs_month=bs_month,
    ).first()

    if existing:
        if existing.expense:
            existing.expense.delete()
        existing.delete()
        messages.success(request, f'Marked "{emi.title}" as unpaid.')
    else:
        if (bs_year, bs_month) == (today_bs.year, today_bs.month):
            paid_ad_date = today_bs.to_datetime_date()
        else:
            effective_day = min(emi.due_bs_day, days_in_bs_month(bs_year, bs_month))
            paid_ad_date = bs_to_ad(bs_year, bs_month, effective_day)

        info = emi.installment_info(bs_year, bs_month)
        if info and info['total']:
            exp_title = f"{emi.title} ({info['current']}/{info['total']})"
        elif info:
            exp_title = f"{emi.title} (#{info['current']})"
        else:
            exp_title = emi.title

        paid_by = (request.POST.get('paid_by') or '').strip()[:80]
        note = (request.POST.get('note') or '').strip()[:255]

        expense = Expense.objects.create(
            title=exp_title[:120],
            amount=emi.monthly_amount,
            category=Expense.Category.EMI,
            date=paid_ad_date,
            is_impulse=False,
            paid_by=paid_by,
            note=note,
            is_settled=False,
        )
        EMIPayment.objects.create(
            emi_plan=emi,
            bs_year=bs_year,
            bs_month=bs_month,
            paid_date=paid_ad_date,
            amount_paid=emi.monthly_amount,
            expense=expense,
            paid_by=paid_by,
            note=note,
            is_settled=False,
        )
        messages.success(request, f'Marked "{emi.title}" as paid.')

    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
def delete_emi_view(request, pk):
    """Deactivate EMIPlan (or delete if no payments exist) on POST and redirect to active BS month."""
    if request.method != 'POST':
        return redirect('dashboard')

    emi = get_object_or_404(EMIPlan, pk=pk)
    bs_year, bs_month = _parse_bs_month_param(request.POST.get('bs_month'))

    if emi.payments.exists():
        emi.is_active = False
        emi.save(update_fields=['is_active'])
        messages.success(request, f'Archived "{emi.title}" (existing payment history preserved).')
    else:
        emi.delete()
        messages.success(request, f'Deleted "{emi.title}".')

    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def update_emi_note_view(request, pk):
    """Update paid_by and note on an EMIPayment and sync to its linked Expense."""
    payment = get_object_or_404(EMIPayment, pk=pk)
    paid_by = (request.POST.get('paid_by') or '').strip()[:80]
    note = (request.POST.get('note') or '').strip()[:255]

    payment.paid_by = paid_by
    payment.note = note
    payment.save(update_fields=['paid_by', 'note'])

    if payment.expense:
        payment.expense.paid_by = paid_by
        payment.expense.note = note
        payment.expense.save(update_fields=['paid_by', 'note'])

    messages.success(request, f'Updated payment note for "{payment.emi_plan.title}".')
    return _dashboard_bs_redirect(payment.bs_year, payment.bs_month)


@admin_only
@require_POST
def settle_iou_view(request):
    """Mark unsettled expenses/EMI payments as settled by person_name or expense_id."""
    bs_year, bs_month = _parse_bs_month_param(request.POST.get('bs_month'))
    person_name = (request.POST.get('person_name') or '').strip()
    expense_id = (request.POST.get('expense_id') or '').strip()

    if person_name:
        exp_updated = Expense.objects.filter(
            paid_by__iexact=person_name,
            is_settled=False,
        ).update(is_settled=True)
        emi_updated = EMIPayment.objects.filter(
            paid_by__iexact=person_name,
            is_settled=False,
        ).update(is_settled=True)
        if exp_updated or emi_updated:
            messages.success(request, f'Settled all IOUs owed to {person_name.title()}.')
        else:
            messages.info(request, f'No unsettled IOUs found for {person_name}.')
    elif expense_id:
        expense = get_object_or_404(Expense, pk=expense_id)
        expense.is_settled = True
        expense.save(update_fields=['is_settled'])
        if hasattr(expense, 'emipayment'):
            expense.emipayment.is_settled = True
            expense.emipayment.save(update_fields=['is_settled'])
        messages.success(request, f'Settled "{expense.title}".')
    else:
        messages.error(request, 'Specify a person or expense to settle.')

    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def clear_salary_view(request):
    """Reset/clear MonthlySalary and SALARY calendar markers for (bs_year, bs_month)."""
    today_bs = get_today_bs()
    try:
        bs_year = int(request.POST.get('bs_year', today_bs.year))
        bs_month = int(request.POST.get('bs_month', today_bs.month))
        if not (2000 <= bs_year <= 2100 and 1 <= bs_month <= 12):
            raise ValueError('Invalid BS month')
    except (ValueError, TypeError):
        bs_year, bs_month = today_bs.year, today_bs.month

    MonthlySalary.objects.filter(bs_year=bs_year, bs_month=bs_month).delete()
    start_ad = bs_to_ad(bs_year, bs_month, 1)
    end_ad = bs_to_ad(bs_year, bs_month, days_in_bs_month(bs_year, bs_month))
    CalendarMarker.objects.filter(
        date__range=(start_ad, end_ad),
        marker_type=CalendarMarker.MarkerType.SALARY,
    ).delete()

    month_name = BS_MONTH_NAMES.get(bs_month, str(bs_month))
    messages.success(request, f'Cleared salary for {month_name} {bs_year} BS.')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def clear_salary_received_view(request):
    """Remove the salary received date and SALARY marker for (bs_year, bs_month)."""
    today_bs = get_today_bs()
    try:
        bs_year = int(request.POST.get('bs_year', today_bs.year))
        bs_month = int(request.POST.get('bs_month', today_bs.month))
        if not (2000 <= bs_year <= 2100 and 1 <= bs_month <= 12):
            raise ValueError('Invalid BS month')
    except (ValueError, TypeError):
        bs_year, bs_month = today_bs.year, today_bs.month

    MonthlySalary.objects.filter(bs_year=bs_year, bs_month=bs_month).update(received_date=None)
    start_ad = bs_to_ad(bs_year, bs_month, 1)
    end_ad = bs_to_ad(bs_year, bs_month, days_in_bs_month(bs_year, bs_month))
    CalendarMarker.objects.filter(
        date__range=(start_ad, end_ad),
        marker_type=CalendarMarker.MarkerType.SALARY,
    ).delete()

    messages.success(request, 'Removed salary received marker.')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
def download_pdf_report_view(request):
    """Download the brutal-style monthly statement PDF for ?bs_month=YYYY-MM."""
    from django.http import HttpResponse
    from .pdf_report import generate_monthly_brutal_pdf

    bs_year, bs_month = _parse_bs_month_param(request.GET.get('bs_month'))
    pdf_bytes = generate_monthly_brutal_pdf(bs_year, bs_month)
    filename = f'financy_report_{bs_year}_{bs_month:02d}.pdf'
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@admin_only
@require_POST
def send_email_report_view(request):
    """Send the brutal-style monthly statement PDF to the configured email address."""
    from django.conf import settings
    from .management.commands.send_monthly_report import send_brutal_monthly_email

    bs_year, bs_month = _parse_bs_month_param(request.POST.get('bs_month'))
    recipient = (
        getattr(settings, 'FINANCY_REPORT_EMAIL', '')
        or (request.user.email or '')
    ).strip()

    if not recipient:
        messages.error(
            request,
            'No recipient email configured. Set FINANCY_REPORT_EMAIL or add an email to your admin user.',
        )
        return _dashboard_bs_redirect(bs_year, bs_month)

    try:
        filename = send_brutal_monthly_email(bs_year, bs_month, recipient)
        messages.success(request, f'Sent {filename} to {recipient}.')
    except Exception as exc:
        messages.error(request, f'Failed to send email report: {exc}')

    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
@require_POST
def add_pocket_money_view(request):
    """Add pocket money / extra income from BS date fields and redirect to its BS month."""
    today_bs = get_today_bs()
    bs_year, bs_month, bs_day = _parse_bs_fields(request.POST, today_bs)

    title = (request.POST.get('title') or '').strip()[:120]
    raw_amount = (request.POST.get('amount') or '').strip()
    source = (request.POST.get('source') or '').strip()[:80]
    note = (request.POST.get('note') or '').strip()[:255]

    if not title:
        messages.error(request, 'Pocket money title is required.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    try:
        amount = Decimal(raw_amount)
        if amount <= 0:
            raise InvalidOperation('Amount must be positive')
    except (InvalidOperation, ValueError):
        messages.error(request, 'Please enter a valid positive pocket money amount.')
        return _dashboard_bs_redirect(bs_year, bs_month)

    income_date = bs_to_ad(bs_year, bs_month, bs_day)
    ExtraIncome.objects.create(
        title=title,
        amount=amount,
        source=source,
        date=income_date,
        note=note,
    )
    messages.success(request, f'Added Rs. {amount} pocket money ("{title}").')
    return _dashboard_bs_redirect(bs_year, bs_month)


@admin_only
def delete_pocket_money_view(request, pk):
    """Delete an ExtraIncome entry on POST and redirect back to its BS month."""
    if request.method != 'POST':
        return redirect('dashboard')

    entry = get_object_or_404(ExtraIncome, pk=pk)
    bs_d = ad_to_bs(entry.date)
    entry.delete()
    messages.success(request, 'Pocket money entry deleted.')
    return _dashboard_bs_redirect(bs_d.year, bs_d.month)
