from django.contrib import admin

from .models import CalendarMarker, EMIPayment, EMIPlan, Expense, ExtraIncome, MonthlySalary, PasskeyCredential


@admin.register(MonthlySalary)
class MonthlySalaryAdmin(admin.ModelAdmin):
    list_display = ('bs_year', 'bs_month', 'amount', 'received_date', 'note')
    ordering = ('-bs_year', '-bs_month')
    search_fields = ('note',)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('title', 'amount', 'category', 'date', 'is_impulse', 'created_at')
    list_filter = ('category', 'is_impulse', 'date')
    search_fields = ('title',)
    date_hierarchy = 'date'


@admin.register(EMIPlan)
class EMIPlanAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'commitment_type',
        'monthly_amount',
        'due_bs_day',
        'start_bs_year',
        'start_bs_month',
        'total_months',
        'is_active',
    )
    list_filter = ('commitment_type', 'is_active')
    search_fields = ('title',)


@admin.register(EMIPayment)
class EMIPaymentAdmin(admin.ModelAdmin):
    list_display = ('emi_plan', 'bs_year', 'bs_month', 'amount_paid', 'paid_date', 'expense')
    list_filter = ('bs_year', 'bs_month')
    search_fields = ('emi_plan__title',)


@admin.register(ExtraIncome)
class ExtraIncomeAdmin(admin.ModelAdmin):
    list_display = ('title', 'amount', 'source', 'date', 'created_at')
    list_filter = ('date',)
    search_fields = ('title', 'source', 'note')
    date_hierarchy = 'date'


@admin.register(PasskeyCredential)
class PasskeyCredentialAdmin(admin.ModelAdmin):
    list_display = ('user', 'name', 'sign_count', 'created_at')
    search_fields = ('user__username', 'name')


@admin.register(CalendarMarker)
class CalendarMarkerAdmin(admin.ModelAdmin):
    list_display = ('date', 'title', 'marker_type', 'amount', 'created_at')
    list_filter = ('marker_type', 'date')
    search_fields = ('title',)
    date_hierarchy = 'date'
