import time
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from teachers.models import Teacher


class TeacherBulkUploadPerformanceTest(TestCase):
    def test_upload_189_teachers(self):
        admin = User.objects.create_superuser(
            username="benchmark-admin",
            email="benchmark@example.test",
            password="benchmark-password",
        )
        self.client.force_login(admin)

        workbook = Workbook()
        sheet = workbook.active
        sheet.append([
            "Faculty ID", "Full Name", "Department",
            "Email", "Phone Number", "Role",
        ])

        for i in range(1, 190):
            sheet.append([
                f"BENCH{i:04d}",
                f"Benchmark Teacher {i}",
                f"Department {(i % 19) + 1}",
                f"teacher{i}@example.test",
                "",
                "Permanent",
            ])

        output = BytesIO()
        workbook.save(output)
        workbook.close()

        upload = SimpleUploadedFile(
            "benchmark_teachers.xlsx",
            output.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        )

        start = time.perf_counter()

        response = self.client.post(
            reverse("admin:teachers_teacher_bulk_upload"),
            {"xlsx_file": upload},
        )

        elapsed = time.perf_counter() - start

        print(f"\n189 TEACHER UPLOAD TIME: {elapsed:.2f} seconds")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Teacher.objects.count(), 189)

        credentials = load_workbook(
            BytesIO(response.content), read_only=True
        )
        rows = list(credentials.active.values)
        credentials.close()

        self.assertEqual(len(rows), 190)

        first_password = rows[1][4]
        first_teacher = Teacher.objects.select_related("user").get(
            faculty_id="BENCH0001"
        )
        self.assertTrue(
            first_teacher.user.check_password(first_password)
        )

        self.assertLess(
            elapsed, 90,
            "189-teacher upload exceeded the 90-second target",
        )
