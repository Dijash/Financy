from django.urls import path

from . import views, webauthn_views

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('login/', views.admin_login_view, name='login'),
    path('logout/', views.admin_logout_view, name='logout'),
    path('salary/set/', views.set_salary_view, name='set_salary'),
    path('salary/clear/', views.clear_salary_view, name='clear_salary'),
    path('salary/clear-received/', views.clear_salary_received_view, name='clear_salary_received'),
    path('expenses/add/', views.add_expense_view, name='add_expense'),
    path('expenses/<int:pk>/delete/', views.delete_expense_view, name='delete_expense'),
    path('markers/add/', views.add_marker_view, name='add_marker'),
    path('markers/<int:pk>/delete/', views.delete_marker_view, name='delete_marker'),
    path('emis/add/', views.add_emi_view, name='add_emi'),
    path('emis/<int:pk>/toggle/', views.toggle_emi_payment_view, name='toggle_emi_payment'),
    path('emis/<int:pk>/delete/', views.delete_emi_view, name='delete_emi'),
    path('emis/payment/<int:pk>/note/', views.update_emi_note_view, name='update_emi_note'),
    path('ious/settle/', views.settle_iou_view, name='settle_iou'),
    path('report/pdf/', views.download_pdf_report_view, name='download_pdf_report'),
    path('report/email/', views.send_email_report_view, name='send_email_report'),
    path('pocket-money/add/', views.add_pocket_money_view, name='add_pocket_money'),
    path('pocket-money/<int:pk>/delete/', views.delete_pocket_money_view, name='delete_pocket_money'),
    path('webauthn/register/options/', webauthn_views.passkey_register_options, name='passkey_register_options'),
    path('webauthn/register/verify/', webauthn_views.passkey_register_verify, name='passkey_register_verify'),
    path('webauthn/passkeys/<int:pk>/delete/', webauthn_views.passkey_delete_view, name='passkey_delete'),
    path('webauthn/login/options/', webauthn_views.passkey_login_options, name='passkey_login_options'),
    path('webauthn/login/verify/', webauthn_views.passkey_login_verify, name='passkey_login_verify'),
]
