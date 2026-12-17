from django.conf import settings
from django.db import models
from django.utils import timezone

from .bs_utils import BS_MONTH_NAMES


class MonthlySalary(models.Model):
    """Stores the monthly income/salary keyed by Bikram Sambat year and month."""

    bs_year = models.IntegerField()
    bs_month = models.IntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    received_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=150, blank=True)

    class Meta:
        unique_together = ('bs_year', 'bs_month')
        ordering = ['-bs_year', '-bs_month']
        verbose_name_plural = 'Monthly salaries'

    def __str__(self):
        month_name = BS_MONTH_NAMES.get(self.bs_month, str(self.bs_month))
        return f'{month_name} {self.bs_year} — {self.amount}'


class Expense(models.Model):
    """Stores an individual expense entry with category and impulse tracking."""

    class Category(models.TextChoices):
        FOOD = 'FOOD', 'Food & Dining'
        TRANSIT = 'TRANSIT', 'Transport & Fuel'
        BILLS = 'BILLS', 'Rent & Bills'
        SHOPPING = 'SHOPPING', 'Shopping & Gear'
        ENTERTAINMENT = 'ENTERTAINMENT', 'Entertainment'
        HEALTH = 'HEALTH', 'Health & Fitness'
        EMI = 'EMI', 'EMI & Fixed Dues'
        OTHER = 'OTHER', 'Miscellaneous'

    title = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.OTHER,
    )
    date = models.DateField(default=timezone.now)
    is_impulse = models.BooleanField(default=False)
    paid_by = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=255, blank=True)
    is_settled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    @property
    def is_paid_by_other(self):
        return bool(self.paid_by and self.paid_by.strip())

    def __str__(self):
        return f'{self.title} ({self.amount}) on {self.date}'


class CalendarMarker(models.Model):
    """Stores calendar event markers (stored as AD date, converted from BS on save)."""

    class MarkerType(models.TextChoices):
        SALARY = 'SALARY', 'Salary Received'
        INCOME = 'INCOME', 'Bonus / Extra Income'
        BILL = 'BILL', 'Bill / Rent Due'
        NOTE = 'NOTE', 'Reminder / Note'

    date = models.DateField()
    title = models.CharField(max_length=100)
    marker_type = models.CharField(
        max_length=20,
        choices=MarkerType.choices,
        default=MarkerType.NOTE,
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date', 'created_at']

    def __str__(self):
        return f'{self.date} [{self.get_marker_type_display()}] {self.title}'


class EMIPlan(models.Model):
    """Stores recurring EMI, fixed monthly bill, or subscription commitments."""

    class CommitmentType(models.TextChoices):
        EMI = 'EMI', 'Loan / EMI'
        FIXED_BILL = 'FIXED_BILL', 'Fixed Monthly Bill'
        SUBSCRIPTION = 'SUBSCRIPTION', 'Subscription'

    title = models.CharField(max_length=120)
    commitment_type = models.CharField(
        max_length=20,
        choices=CommitmentType.choices,
        default=CommitmentType.EMI,
    )
    monthly_amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_bs_day = models.IntegerField(default=1)
    start_bs_year = models.IntegerField()
    start_bs_month = models.IntegerField()
    total_months = models.IntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['due_bs_day', 'title']

    def installment_info(self, bs_year, bs_month):
        """Return installment progress dict for (bs_year, bs_month), or None if out of tenure."""
        current_num = (bs_year - self.start_bs_year) * 12 + (bs_month - self.start_bs_month) + 1
        if current_num < 1:
            return None
        if self.total_months is not None and current_num > self.total_months:
            return None
        return {
            'current': current_num,
            'total': self.total_months,
            'remaining': (self.total_months - current_num) if self.total_months is not None else None,
        }

    def __str__(self):
        return f'{self.title} ({self.monthly_amount}/mo, due BS day {self.due_bs_day})'


class EMIPayment(models.Model):
    """Records a completed EMI or fixed commitment payment for a specific BS month."""

    emi_plan = models.ForeignKey(EMIPlan, on_delete=models.CASCADE, related_name='payments')
    bs_year = models.IntegerField()
    bs_month = models.IntegerField()
    paid_date = models.DateField()
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    expense = models.OneToOneField(Expense, on_delete=models.SET_NULL, null=True, blank=True)
    paid_by = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=255, blank=True)
    is_settled = models.BooleanField(default=False)

    class Meta:
        unique_together = ('emi_plan', 'bs_year', 'bs_month')
        ordering = ['-bs_year', '-bs_month']

    @property
    def is_paid_by_other(self):
        return bool(self.paid_by and self.paid_by.strip())

    def __str__(self):
        return f'{self.emi_plan.title} — {self.bs_year}-{self.bs_month:02d} ({self.amount_paid})'


class ExtraIncome(models.Model):
    """Stores pocket money or extra income added to a BS month's available funds."""

    title = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    source = models.CharField(max_length=80, blank=True)
    date = models.DateField(default=timezone.now)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f'{self.title} (+{self.amount}) on {self.date}'


class PasskeyCredential(models.Model):
    """Stores WebAuthn / Face ID / Biometric passkey credentials for passwordless admin login."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='passkeys',
    )
    name = models.CharField(max_length=100, default='My Device')
    credential_id = models.BinaryField(unique=True)
    public_key = models.BinaryField()
    sign_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} — {self.name}'
