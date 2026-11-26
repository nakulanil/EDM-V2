import os
import secrets
import tempfile
from pathlib import Path

import openpyxl
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from teachers.admin import parse_xlsx
from teachers.models import Department, Teacher


class Command(BaseCommand):
    help = "Import teachers and export new credentials securely."

    def add_arguments(self, parser):
        parser.add_argument("input_file")
        parser.add_argument("--output", required=True)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        input_path = Path(options["input_file"]).expanduser()
        output_path = Path(options["output"]).expanduser()

        if not input_path.is_file():
            raise CommandError("Input Excel file not found.")

        if not output_path.parent.is_dir():
            raise CommandError("Output directory does not exist.")

        if output_path.exists():
            raise CommandError("Output file already exists. Refusing to overwrite.")

        if Teacher.objects.exists():
            raise CommandError(
                "Teacher records already exist. Import cancelled."
            )

        User = get_user_model()
        rows = parse_xlsx(input_path)

        if not rows:
            raise CommandError("Excel file is empty.")

        required = {
            "faculty_id", "full_name", "department",
            "email", "phone_number", "role"
        }

        if not required.issubset(rows[0]):
            raise CommandError("Required Excel columns are missing.")

        parsed = []
        faculty_ids = set()

        roles = {
            "permanent", "adhoc",
            "guest", "deputy_superintendent"
        }

        for number, row in enumerate(rows, start=2):
            faculty_id = (row.get("faculty_id") or "").strip()
            name = (row.get("full_name") or "").strip()
            email = (row.get("email") or "").strip()
            department = (row.get("department") or "").strip()
            phone = (row.get("phone_number") or "").strip()
            role = (
                (row.get("role") or "permanent")
                .strip().lower().replace(" ", "_")
            )

            if not faculty_id or not name or not email:
                raise CommandError(
                    f"Row {number}: Missing required field."
                )

            if faculty_id in faculty_ids:
                raise CommandError(
                    f"Row {number}: Duplicate faculty ID."
                )

            if role not in roles:
                raise CommandError(
                    f"Row {number}: Invalid teacher role."
                )

            if (len(faculty_id) > 50 or len(name) > 255
                    or len(email) > 254 or len(phone) > 15):
                raise CommandError(
                    f"Row {number}: Field exceeds model length."
                )

            faculty_ids.add(faculty_id)

            parsed.append({
                "faculty_id": faculty_id,
                "full_name": name,
                "email": email,
                "department": department,
                "phone_number": phone,
                "role": role,
            })

        self.stdout.write(
            f"Validated {len(parsed)} teacher rows."
        )

        if options["dry_run"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "DRY RUN PASSED. No database changes made."
                )
            )
            return

        usernames = set(
            User.objects.values_list("username", flat=True)
        )

        departments = {
            d.name: d
            for d in Department.objects.all()
        }

        users = []
        pending = []
        credentials = []

        temporary_path = None

        try:
            with transaction.atomic():
                if Teacher.objects.exists():
                    raise CommandError(
                        "Teachers appeared during import. Cancelled."
                    )

                for row in parsed:
                    dept_name = row["department"]
                    if dept_name and dept_name not in departments:
                        dept, _ = Department.objects.get_or_create(
                            name=dept_name
                        )
                        departments[dept_name] = dept

                    base = (
                        row["full_name"].replace(" ", "").lower()
                        or "teacher"
                    )[:140]

                    username = base
                    counter = 1

                    while username in usernames:
                        suffix = str(counter)
                        username = base[:150 - len(suffix)] + suffix
                        counter += 1

                    usernames.add(username)
                    password = secrets.token_urlsafe(18)

                    user = User(
                        username=username,
                        password=make_password(password),
                    )
                    users.append(user)
                    pending.append((row, user))

                    credentials.append([
                        row["faculty_id"],
                        row["full_name"],
                        dept_name,
                        username,
                        password,
                    ])

                User.objects.bulk_create(users, batch_size=500)

                teachers = []

                for row, user in pending:
                    teachers.append(Teacher(
                        user=user,
                        faculty_id=row["faculty_id"],
                        full_name=row["full_name"],
                        email=row["email"],
                        phone_number=row["phone_number"],
                        role=row["role"],
                        department=departments.get(row["department"]),
                    ))

                Teacher.objects.bulk_create(
                    teachers, batch_size=500
                )

                workbook = openpyxl.Workbook()
                sheet = workbook.active
                sheet.title = "Teacher Credentials"
                sheet.append([
                    "Faculty ID", "Full Name", "Department",
                    "Username", "Password"
                ])

                for record in credentials:
                    sheet.append(record)
                    for cell in sheet[sheet.max_row]:
                        cell.data_type = "s"

                fd, temporary_path = tempfile.mkstemp(
                    prefix=".credentials-",
                    suffix=".xlsx",
                    dir=output_path.parent,
                )
                os.close(fd)
                os.chmod(temporary_path, 0o600)

                try:
                    workbook.save(temporary_path)
                finally:
                    workbook.close()

            # Publish only after the database transaction commits.
            os.rename(temporary_path, output_path)
            temporary_path = None

        finally:
            if temporary_path and os.path.exists(temporary_path):
                self.stderr.write(
                    "Import interrupted; removing temporary credentials."
                )
                os.unlink(temporary_path)

        self.stdout.write(
            self.style.SUCCESS(
                f"SUCCESS: Created {len(teachers)} teachers."
            )
        )
        self.stdout.write(
            f"Credentials saved to: {output_path}"
        )
