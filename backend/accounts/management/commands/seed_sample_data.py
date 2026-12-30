import os
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import AuditLog, Setting, User
from cases.models import Application, LandParcel, Tree


PLACEHOLDER_SETTINGS = [
    (
        "required_documents",
        ["ownership_patta", "chitta_adangal", "id_proof"],
        "PLACEHOLDER: Unconfirmed list of required application documents.",
    ),
    (
        "permit_validity_days",
        30,
        "PLACEHOLDER: Unconfirmed permit validity window in days.",
    ),
    (
        "max_photo_distance_metres",
        100,
        "PLACEHOLDER: Unconfirmed GPS tolerance in metres for proof photo flags.",
    ),
    (
        "phash_max_distance",
        6,
        "PLACEHOLDER: Unconfirmed perceptual hash Hamming distance threshold for near-duplicate flags.",
    ),
    (
        "replanting_ratio",
        10,
        "PLACEHOLDER: Unconfirmed replacement sapling ratio per approved tree.",
    ),
    (
        "sapling_check_months",
        [3, 6, 12],
        "PLACEHOLDER: Sapling monitoring intervals in months.",
    ),
    (
        "max_upload_size_mb",
        5,
        "PLACEHOLDER: Unconfirmed maximum upload size per document in MB.",
    ),
    (
        "land_categories",
        [
            "private_patta_placeholder",
            "hill_area_placeholder",
            "private_forest_placeholder",
            "plantation_placeholder",
            "government_poramboke_placeholder",
        ],
        "PLACEHOLDER: Unconfirmed land category choices pending department rules.",
    ),
]


class Command(BaseCommand):
    help = "Seed demo accounts (passwords from .env) and clearly labelled SAMPLE data."

    def _get_password(self, env_var: str) -> str:
        value = os.environ.get(env_var, "").strip()
        if not value:
            raise CommandError(
                f"Environment variable {env_var} is required to seed demo accounts."
            )
        return value

    @transaction.atomic
    def handle(self, *args, **options):
        accounts_spec = [
            ("9000000001", "SAMPLE Applicant 1", User.Role.APPLICANT, "DEMO_APPLICANT_PASSWORD", False),
            ("9000000002", "SAMPLE Applicant 2", User.Role.APPLICANT, "DEMO_APPLICANT2_PASSWORD", False),
            ("9000000003", "SAMPLE Field Officer", User.Role.OFFICER, "DEMO_OFFICER_PASSWORD", False),
            ("9000000004", "SAMPLE Committee Member", User.Role.COMMITTEE, "DEMO_COMMITTEE_PASSWORD", False),
            ("9000000005", "SAMPLE System Admin", User.Role.ADMIN, "DEMO_ADMIN_PASSWORD", True),
        ]

        users = {}
        for mobile, name, role, env_var, is_staff in accounts_spec:
            password = self._get_password(env_var)
            user, created = User.objects.get_or_create(
                mobile=mobile,
                defaults={"name": name, "role": role, "active": True, "is_staff": is_staff},
            )
            user.name = name
            user.role = role
            user.active = True
            user.is_staff = is_staff
            user.set_password(password)
            user.save()
            users[mobile] = user
            status_label = "Created" if created else "Updated"
            self.stdout.write(f"{status_label} demo user: {mobile} ({role})")

        for key, value, description in PLACEHOLDER_SETTINGS:
            Setting.objects.update_or_create(
                key=key,
                defaults={
                    "value": value,
                    "description": description,
                    "is_placeholder": True,
                },
            )

        applicant_1 = users["9000000001"]
        applicant_2 = users["9000000002"]
        officer = users["9000000003"]
        committee = users["9000000004"]

        if not Application.objects.filter(ref="SAMPLE-APP-0001").exists():
            parcel_1 = LandParcel.objects.create(
                village="SAMPLE Village A (Nagercoil)",
                survey_no="SAMPLE-101/1A",
                location=Point(77.4344, 8.1783, srid=4326),
                suggested_category="private_patta_placeholder",
                source="sample_seed",
            )
            app_1 = Application.objects.create(
                ref="SAMPLE-APP-0001",
                applicant=applicant_1,
                parcel=parcel_1,
                reason="SAMPLE: Old leaning tree near boundary wall.",
                status=Application.Status.SUBMITTED,
                is_sample=True,
            )
            app_1.assigned_users.add(officer, committee)
            Tree.objects.create(
                application=app_1,
                species="SAMPLE Tectona grandis (Teak)",
                girth_cm=115.0,
                point=Point(77.4344, 8.1783, srid=4326),
            )
            AuditLog.objects.create(
                actor=applicant_1,
                action="seed_sample_case",
                record=app_1.ref,
                before=None,
                after={"status": app_1.status},
                reason="SAMPLE seed case",
            )

        if not Application.objects.filter(ref="SAMPLE-APP-0002").exists():
            parcel_2 = LandParcel.objects.create(
                village="SAMPLE Village B (Kuzhithurai)",
                survey_no="SAMPLE-204/3B",
                location=Point(77.1960, 8.3160, srid=4326),
                suggested_category="plantation_placeholder",
                source="sample_seed",
            )
            app_2 = Application.objects.create(
                ref="SAMPLE-APP-0002",
                applicant=applicant_2,
                parcel=parcel_2,
                reason="SAMPLE: Dead rubber trees for replanting.",
                status=Application.Status.DRAFT,
                is_sample=True,
            )
            AuditLog.objects.create(
                actor=applicant_2,
                action="seed_sample_case",
                record=app_2.ref,
                before=None,
                after={"status": app_2.status},
                reason="SAMPLE seed case",
            )

        self.stdout.write(self.style.SUCCESS("Sample seed data ready."))
