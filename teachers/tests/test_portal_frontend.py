"""Smoke/security tests for the exact-design teacher frontend.

Run against an isolated Django test database, never production records:
  .venv/bin/python manage.py test teachers.tests.test_portal_frontend
"""
from django.test import TestCase
from django.urls import reverse


class PortalFrontendTest(TestCase):
    def test_home_renders_complete_original_portal(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for element in (
            'id="landing-view"', 'id="dashboard-view"',
            'id="change-password-view"', 'id="login-modal"',
            'id="view-forgot"', 'id="view-reset"',
            'id="available-slots-list"', 'id="notif-popover"',
            'id="completed-report-tbody"',
            'images/dduc-campus.jpg', 'CSS/portal-tailwind.css',
        ):
            self.assertIn(element, html)

    def test_authenticated_routes_cannot_be_accessed_anonymously(self):
        for url in (
            reverse('portal_state'),
            reverse('portal_report_api'),
        ):
            self.assertEqual(self.client.get(url).status_code, 401)

        for url in (
            reverse('portal_book_api', args=[1]),
            reverse('portal_cancel_api', args=[1]),
            reverse('portal_notifications_read_all'),
            reverse('portal_notification_read', args=[1]),
            reverse('portal_change_password_api'),
        ):
            self.assertEqual(self.client.post(url).status_code, 401)

    def test_mutations_require_post(self):
        for url in (
            reverse('portal_book_api', args=[1]),
            reverse('portal_cancel_api', args=[1]),
            reverse('portal_notifications_read_all'),
            reverse('portal_notification_read', args=[1]),
            reverse('portal_login_api'),
            reverse('portal_forgot_api'),
            reverse('portal_reset_api'),
            reverse('portal_change_password_api'),
        ):
            self.assertEqual(self.client.get(url).status_code, 405)

    def test_reset_requires_otp_session(self):
        response = self.client.post(reverse('portal_reset_api'), {
            'otp': '123456', 'new_password': 'Secure-password-123',
            'confirm_password': 'Secure-password-123',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['ok'])

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(reverse('portal_login_api'), {
            'username': 'nonexistent', 'password': 'incorrect',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['ok'])
