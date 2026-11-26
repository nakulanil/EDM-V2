from django.urls import path
from . import views
from . import portal_api
from . import report_views

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/data/', views.dashboard_data, name='dashboard_data'),
    path('dashboard/mark-read/', views.mark_notifications_read, name='mark_notifications_read'),
    path('book/<int:slot_id>/', views.book_slot, name='book_slot'),
    path('cancel/<int:booking_id>/', views.cancel_booking, name='cancel_booking'),
    path('exam-slots-count/<int:exam_date_id>/', views.exam_slots_count, name='exam_slots_count'),
    path('change-password/', views.change_password, name='change_password'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('my-report/', views.download_my_report, name='download_my_report'),
    path('forgot-password/verify/', views.forgot_password_verify, name='forgot_password_verify'),
    path('reports/', report_views.reports_landing, name='reports_landing'),
    path('reports/by-date/', report_views.report_by_date, name='report_by_date'),
    path('reports/by-teacher/', report_views.report_by_teacher, name='report_by_teacher'),
    # The exact-design portal's authenticated AJAX interfaces.
    path('portal/state/', portal_api.portal_state, name='portal_state'),
    path('portal/login/', portal_api.portal_login, name='portal_login_api'),
    path('portal/book/<int:slot_id>/', portal_api.portal_book, name='portal_book_api'),
    path('portal/cancel/<int:booking_id>/', portal_api.portal_cancel, name='portal_cancel_api'),
    path('portal/notifications/<int:notification_id>/read/', portal_api.portal_notification_read, name='portal_notification_read'),
    path('portal/notifications/read-all/', portal_api.portal_notifications_read_all, name='portal_notifications_read_all'),
    path('portal/forgot/', portal_api.portal_forgot, name='portal_forgot_api'),
    path('portal/reset/', portal_api.portal_reset, name='portal_reset_api'),
    path('portal/change-password/', portal_api.portal_change_password, name='portal_change_password_api'),
    path('portal/report/', portal_api.portal_report, name='portal_report_api'),
]
