from datetime import date, timedelta
from io import BytesIO
from os.path import join

from administration_units.models import (
    AdministrationUnit,
    AdministrationUnitAddress,
    BrontosaurusMovement,
)
from bis.models import Location, Membership, Qualification, User
from categories.models import (
    AdministrationUnitCategory,
    EventCategory,
    EventGroupCategory,
    EventIntendedForCategory,
    EventProgramCategory,
    MembershipCategory,
    PronounCategory,
    QualificationCategory,
)
from cookbook.models.chefs import Chef
from cookbook.models.ingredients import Ingredient
from cookbook.models.recipes import Recipe, RecipePhoto
from cookbook_categories.models import RecipeDifficulty, RecipeRequiredTime
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from event.models import Event, EventPropagation, EventPropagationImage, EventRecord
from nest_boxes.e2e_seed import seed as seed_nest_boxes
from PIL import Image
from project.settings import BASE_DIR
from rest_framework.authtoken.models import Token

# Email for the seeded cookbook chef used by the extras e2e specs.
# Mirrors TEST_USER_EMAIL in extras/e2e/support/test.js.
E2E_CHEF_EMAIL = "test@test.nope"


class Command(BaseCommand):
    # Some events require propagation images.
    # TODO: Generate simple image for testing during runtime.
    event_propagation_image_path = join(BASE_DIR, "bis", "static", "favicon.png")

    def __init__(self, *args, **kwargs):
        self._email_number = 0

        super().__init__(*args, **kwargs)

    def add_arguments(self, parser):
        parser.add_argument(
            "target",
            choices=["dev", "extras", "nest_boxes"],
            help=(
                "dev: full demo seed for dev.bis.brontosaurus.cz "
                "(flush + categories + regions + zip codes + ~80 demo entities). "
                "extras: minimal idempotent seed for the extras e2e specs "
                "(cookbook and game book categories + chef). No flush — safe to "
                "re-run. "
                "nest_boxes: the nest box e2e fixture set, see nest_boxes/e2e_seed.py."
            ),
        )

    def handle(self, *args, target, **options):
        if target == "dev":
            call_command("flush", no_input=False)
            call_command("create_categories")
            call_command("load_nest_box_help")
            call_command("import_regions")
            call_command("import_zip_codes")
            self.create_testing_db()
            # call_command("import_locations")
        elif target == "extras":
            # Idempotent: create_categories uses update_or_create, and
            # create_cookbook_chef uses get_or_create. The groups skip the BIS
            # taxonomies the e2e specs never touch.
            call_command("create_categories", group="cookbook")
            call_command("create_categories", group="gamebook")
            self.create_cookbook_chef()
        elif target == "nest_boxes":
            seed_nest_boxes()

    def create_user(
        self,
        first_name: str,
        last_name: str,
        email: str,
        sex_slug: str | None = None,
        birthday: date | None = None,
        password="password",
        qualification: tuple[str, date, User] | None = None,
    ):
        """Create users, optionally with qualification.

        :param qualification: Triplet of (slug, valid_since_date, approved_by_user)
        """
        if birthday is None:
            birthday = date(1980, 1, 1)
        ctg_sex = PronounCategory.objects.get(slug=sex_slug) if sex_slug else None
        new_user = User.objects.create(
            first_name=first_name,
            last_name=last_name,
            email=email,
            birthday=birthday,
            pronoun=ctg_sex,
        )
        if password:
            new_user.set_password(password)
            new_user.save()

        if qualification:
            (
                qualification_slug,
                qualification_valid_since_date,
                qualification_approved_by,
            ) = qualification
            ctg_qualification = QualificationCategory.objects.get(
                slug=qualification_slug
            )
            Qualification.objects.create(
                user=new_user,
                category=ctg_qualification,
                valid_since=qualification_valid_since_date,
                approved_by=qualification_approved_by,
            )
        return new_user

    def create_brontosaurus(self):
        # Brontosaurus movement structure, one person for each role.
        director = self.create_user("Pan", "Ředitel", "director@hb.nope")
        finance_director = self.create_user(
            "Finanční", "Ředitel", "finance_director@hb.nope"
        )
        kancl = self.create_user("Zaměstnanec", "Kancl", "office_worker@hb.nope")
        self.kancl = kancl
        krk = self.create_user("Zaměstnanec", "KRK", "auditor@hb.nope")
        vv = self.create_user("Zaměstnanec", "VV", "executive@hb.nope")
        edu = self.create_user("Zaměstnanec", "EDU", "education_member@hb.nope")

        admins = [
            self.create_user("Systémový", "Administrátor", "admin@hb.nope"),
        ]

        brontosaurus = BrontosaurusMovement.objects.create(
            director=director,
            finance_director=finance_director,
        )

        brontosaurus.office_workers.add(kancl)
        brontosaurus.audit_committee.add(krk)
        brontosaurus.executive_committee.add(vv)
        brontosaurus.education_members.add(edu)
        brontosaurus.bis_administrators.set(admins)

    def create_administration_unit(
        self,
        name: str,
        abbreviation: str,
        existed_since: date,
        chairman: User,
        slug_category: str = "basic_section",
        manager: User | None = None,
        address: tuple[str, str, str] | None = None,
    ):
        """Create new administration unit.

        :param address: Address is a triplet of (street, city, zip_code)
        """
        category = AdministrationUnitCategory.objects.get(slug=slug_category)
        au = AdministrationUnit.objects.create(
            name=name,
            abbreviation=abbreviation,
            existed_since=existed_since,
            chairman=chairman,
            category=category,
            manager=manager,
            is_for_kids=True,
            phone=self._random_phonenum(),
            email=self._next_email(),
        )

        if address:
            street, city, zip_code = address
            AdministrationUnitAddress.objects.update_or_create(
                administration_unit=au,
                defaults=dict(
                    street=street,
                    city=city,
                    zip_code=zip_code,
                ),
            )
        return au

    def add_administration_unit_member(
        self,
        administration_unit: AdministrationUnit,
        user: User,
        membership: tuple[str, int],
    ):
        """Add user to administration unit as a member.

        :param membership: Pair of (slug, member_since_year).
        """
        membership_slug, membership_from_year = membership

        ctg_membership = MembershipCategory.objects.get(slug=membership_slug)

        Membership.objects.update_or_create(
            defaults=dict(
                user=user,
                category=ctg_membership,
                administration_unit=administration_unit,
                year=membership_from_year,
            )
        )

    def create_event(
        self,
        name: str,
        start: date,
        end: date,
        administration_units: AdministrationUnit | list[AdministrationUnit],
        main_organizer: User,
        participants=None,
        group_slug: str = "weekend_event",
        category_slug: str = "public__volunteering",
        program_slug: str = "nature",
        intended_for_slug: str = "for_all",
        other_organizers: list[User] | None = None,
        cooks: list[User] | None = None,
        location_name: str = "Online",
        is_canceled: bool = False,
        is_closed: bool | None = None,
        is_archived: bool | None = None,
    ):
        ctg_group = EventGroupCategory.objects.get(slug=group_slug)
        ctg_category = EventCategory.objects.get(slug=category_slug)
        ctg_program = EventProgramCategory.objects.get(slug=program_slug)
        ctg_intended_for = EventIntendedForCategory.objects.get(slug=intended_for_slug)
        location = Location.objects.get(name=location_name)

        if is_closed is None:
            is_closed = start.year <= 2022
        if is_archived is None:
            is_archived = start.year <= 2022

        event = Event.objects.create(
            name=name,
            start=start,
            end=end,
            is_canceled=is_canceled,
            is_closed=is_closed,
            is_archived=is_archived,
            location=location,
            group=ctg_group,
            category=ctg_category,
            program=ctg_program,
            intended_for=ctg_intended_for,
            main_organizer=main_organizer,
        )

        if other_organizers:
            event.other_organizers.set(other_organizers)

        if cooks:
            event.cooks.set(cooks)

        if not isinstance(administration_units, (list, tuple)):
            administration_units = [administration_units]

        event.administration_units.set(administration_units)

        # Create eventrecord so we can add particants
        EventRecord.objects.create(
            event=event,
            total_hours_worked=8,
            comment_on_work_done="",
        )

        if participants:
            event.record.participants.set(participants)

        # Event propagation
        main_organizer_full_name = (
            f"{main_organizer.first_name} {main_organizer.last_name}"
        )
        event_propagation = EventPropagation.objects.create(
            event=event,
            is_shown_on_web=False,
            working_hours=8,
            cost="100",
            accommodation="",
            organizers=main_organizer_full_name,
            web_url="",
            _contact_url="",
            invitation_text_introduction="Co nás čeká?",
            invitation_text_practical_information="Co, kde a jak",
            invitation_text_work_description="Dobrovolnická pomoc",
            invitation_text_about_us="Malá ochutnávka",
            contact_name=main_organizer_full_name,
            contact_phone=self._random_phonenum(),
            contact_email=main_organizer.email,
        )

        EventPropagationImage.objects.create(
            propagation=event_propagation,
            image=self.event_propagation_image_path,
            order=0,
        )

        return event

    def create_cookbook_chef(self):
        # The cookbook e2e specs log in as this chef via a token short-circuit
        # (see api/cookbook/views/auth.login). Seeded here so the test suite
        # does not need to mutate the DB on every run.
        user, _ = User.objects.get_or_create(
            email=E2E_CHEF_EMAIL,
            defaults={"first_name": "E2E", "last_name": "Tester"},
        )
        Token.objects.get_or_create(user=user)
        chef, _ = Chef.objects.get_or_create(
            user=user,
            defaults={"name": "E2E Chef", "email": user.email},
        )
        if not chef.photo:
            buf = BytesIO()
            Image.new("RGB", (32, 32), "red").save(buf, format="PNG")
            chef.photo.save(
                "chef.png",
                SimpleUploadedFile("chef.png", buf.getvalue(), "image/png"),
            )
        # A handful of ingredients so the e2e specs can pick existing rows
        # in the recipe edit form without having to also exercise the
        # "create new ingredient" dialog.
        # Use the normalized (lower().capitalize()) form so get_or_create is
        # idempotent — the pre_save signal in cookbook.signals capitalizes the
        # name on insert, so "cukr" lookups would never match the stored "Cukr"
        # and re-runs would hit the unique-name constraint.
        # Cukr has g_per_liter so the unit-change e2e flow can switch
        # between weight and volume on the same ingredient.
        ingredient_seeds = [
            ("Cukr", {"g_per_liter": 850}),
            ("Mouka", {}),
            ("Máslo", {}),
        ]
        for name, defaults in ingredient_seeds:
            Ingredient.objects.update_or_create(name=name, defaults=defaults)
        # One canonical owned recipe so the e2e specs can edit a real row
        # without reaching into the ORM. The edit form renders the photo, so
        # the file must actually exist on disk — one is created unless some
        # recipe of the chef has a photo whose file is present.
        if not any(
            photo.photo.storage.exists(photo.photo.name)
            for photo in RecipePhoto.objects.filter(parent__chef=chef)
        ):
            difficulty = RecipeDifficulty.objects.get(slug="simple")
            required_time = RecipeRequiredTime.objects.get(slug="fast")
            buf = BytesIO()
            Image.new("RGB", (8, 8), "red").save(buf, format="PNG")
            recipe = Recipe.objects.create(
                name="E2E seed",
                chef=chef,
                difficulty=difficulty,
                required_time=required_time,
                intro="<p>intro</p>",
                sources="<p>.</p>",
            )
            RecipePhoto.objects.create(
                parent=recipe,
                order=0,
                photo=SimpleUploadedFile(
                    "seed.png", buf.getvalue(), content_type="image/png"
                ),
            )

    def create_testing_db(self):
        # Brontosaurus movement
        self.create_brontosaurus()
        # Cookbook chef for the cookbook e2e specs
        self.create_cookbook_chef()
        # Virtual basic section
        zc_chairman = self.create_user(
            "Předseda",
            "ZC",
            "chairman@hb.nope",
            qualification=("instructor", date.today(), self.kancl),
        )
        zc_manager = self.create_user("Hospodář", "ZC", "manager@hb.nope")
        basic_section = self.create_administration_unit(
            name="Základní článek",
            abbreviation="DEMO",
            existed_since=date(2000, 1, 1),
            address=("Příčná ulice", "Kvikálkov", "666 66"),
            chairman=zc_chairman,
            manager=zc_manager,
        )

        # Adults
        adult_members = [
            self.create_user("Jan", "Novák", self._next_email(), sex_slug="man"),
            self.create_user(
                "Alžběta", "Dvořáková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Jan", "Svoboda", self._next_email(), sex_slug="man"),
            self.create_user(
                "Simona", "Pagáčová", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Jan", "Bodláček", self._next_email(), sex_slug="man"),
            self.create_user(
                "Kristýna", "Dvořáková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Jan", "Hnědý", self._next_email(), sex_slug="man"),
            self.create_user(
                "Kateřina", "Dvořáková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Přemysl", "Bodláček", self._next_email(), sex_slug="man"),
            self.create_user("Tomáš", "Novák", self._next_email(), sex_slug="man"),
            self.create_user(
                "Simona", "Vyškovská", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Tomáš", "Svoboda", self._next_email(), sex_slug="man"),
            self.create_user("Tomáš", "Bodláček", self._next_email(), sex_slug="man"),
            self.create_user("Tomáš", "Hnědý", self._next_email(), sex_slug="man"),
            self.create_user("Martin", "Novák", self._next_email(), sex_slug="man"),
            self.create_user(
                "Alžběta", "Sroková", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Kateřina", "Sroková", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Kateřina", "Pagáčová", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Simona", "Dvořáková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Martin", "Svoboda", self._next_email(), sex_slug="man"),
            self.create_user("Martin", "Bodláček", self._next_email(), sex_slug="man"),
            self.create_user("Martin", "Hnědý", self._next_email(), sex_slug="man"),
            self.create_user(
                "Kristýna", "Pagáčová", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Veronika", "Dvořáková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Michal", "Novák", self._next_email(), sex_slug="man"),
            self.create_user("Michal", "Svoboda", self._next_email(), sex_slug="man"),
            self.create_user("Michal", "Bodláček", self._next_email(), sex_slug="man"),
            self.create_user(
                "Kristýna", "Sroková", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Veronika", "Vyškovská", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Veronika", "Sroková", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Michal", "Hnědý", self._next_email(), sex_slug="man"),
            self.create_user(
                "Kristýna", "Svoboda", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Kateřina", "Vyškovská", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Přemysl", "Novák", self._next_email(), sex_slug="man"),
            self.create_user("Přemysl", "Svoboda", self._next_email(), sex_slug="man"),
            self.create_user(
                "Veronika", "Pagáčová", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Alžběta", "Vyškovská", self._next_email(), sex_slug="woman"
            ),
            self.create_user(
                "Alžběta", "Pagáčová", self._next_email(), sex_slug="woman"
            ),
            self.create_user("Přemysl", "Hnědý", self._next_email(), sex_slug="man"),
            self.create_user("Simona", "Sroková", self._next_email(), sex_slug="woman"),
        ]
        # Students
        student_members = [
            self.create_user(
                "Tomáš",
                "Vojtek",
                self._next_email(),
                sex_slug="man",
                birthday=date(1998, 5, 1),
            ),
            self.create_user(
                "Dalimil",
                "Kučný",
                self._next_email(),
                sex_slug="man",
                birthday=date(1998, 11, 15),
            ),
            self.create_user(
                "Milan",
                "Benna",
                self._next_email(),
                sex_slug="man",
                birthday=date(1999, 5, 12),
            ),
            self.create_user(
                "Oliver",
                "Staněk",
                self._next_email(),
                sex_slug="man",
                birthday=date(2000, 2, 11),
            ),
            self.create_user(
                "Tomáš",
                "Kolouch",
                self._next_email(),
                sex_slug="man",
                birthday=date(2000, 4, 12),
            ),
            self.create_user(
                "Věra",
                "Balcová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2001, 4, 25),
            ),
            self.create_user(
                "Radka",
                "Leová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2001, 6, 29),
            ),
            self.create_user(
                "Hana",
                "Míčová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2002, 8, 1),
            ),
            self.create_user(
                "Alice",
                "Ježíková",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2003, 2, 8),
            ),
            self.create_user(
                "Monika",
                "Veselá",
                self._next_email(),
                sex_slug="woman",
                birthday=date(1997, 1, 13),
            ),
            self.create_user(
                "Tomáš",
                "Paprota",
                self._next_email(),
                sex_slug="man",
                birthday=date(1999, 4, 12),
            ),
            self.create_user(
                "Pavel",
                "Vaško",
                self._next_email(),
                sex_slug="man",
                birthday=date(1999, 4, 25),
            ),
            self.create_user(
                "Dalibor",
                "Hanzlík",
                self._next_email(),
                sex_slug="man",
                birthday=date(2000, 8, 6),
            ),
            self.create_user(
                "Hana",
                "Paprotová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2004, 12, 17),
            ),
            self.create_user(
                "Erik",
                "Vaško",
                self._next_email(),
                sex_slug="man",
                birthday=date(2003, 2, 8),
            ),
            self.create_user(
                "Monika",
                "Chaloupková",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2004, 5, 18),
            ),
            self.create_user(
                "Daniela",
                "Lukášová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2000, 5, 1),
            ),
            self.create_user(
                "Věra",
                "Balcová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2001, 1, 2),
            ),
            self.create_user(
                "Radka",
                "Leová",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2000, 3, 8),
            ),
            self.create_user(
                "Hana",
                "Hanzlík",
                self._next_email(),
                sex_slug="woman",
                birthday=date(1999, 8, 7),
            ),
            self.create_user(
                "Daniela",
                "Ježíková",
                self._next_email(),
                sex_slug="woman",
                birthday=date(1998, 2, 26),
            ),
            self.create_user(
                "Monika",
                "Vaško",
                self._next_email(),
                sex_slug="woman",
                birthday=date(2004, 1, 13),
            ),
        ]
        # Oganizers with qualification
        organizers = [
            self.create_user(
                "Oganizátor",
                "Honza",
                self._next_email(),
                sex_slug="man",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátor",
                "Filip",
                self._next_email(),
                sex_slug="man",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátor",
                "Pepa",
                self._next_email(),
                sex_slug="man",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátor",
                "Jarda",
                self._next_email(),
                sex_slug="man",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátor",
                "Ondra",
                self._next_email(),
                sex_slug="man",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátorka",
                "Monča",
                self._next_email(),
                sex_slug="woman",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátorka",
                "Janča",
                self._next_email(),
                sex_slug="woman",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátorka",
                "Bára",
                self._next_email(),
                sex_slug="woman",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátorka",
                "Natka",
                self._next_email(),
                sex_slug="woman",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
            self.create_user(
                "Oganizátorka",
                "Nikča",
                self._next_email(),
                sex_slug="woman",
                qualification=("weekend_organizer", date(2018, 1, 1), zc_chairman),
            ),
        ]

        for member in adult_members:
            self.add_administration_unit_member(
                basic_section, member, membership=("adult", 2010)
            )
        for member in student_members:
            self.add_administration_unit_member(
                basic_section, member, membership=("student", 2015)
            )
        for member in organizers:
            self.add_administration_unit_member(
                basic_section, member, membership=("adult", 2018)
            )

        all_members = adult_members + student_members + organizers

        # Generate events in this timerange
        event_starting_date = date(2019, 1, 1)
        event_ending_date = date(2023, 2, 1)
        time_delta = timedelta(weeks=10)
        category_slugs = [
            "public__volunteering",
            "public__only_experiential",
            "public__club__lecture",
            "public__other__for_public",
        ]

        current_event_time = event_starting_date
        event_number = 1
        # Generation parameters have been chosen, so that
        # event parameters (such as number of participants,
        # categories and organizers) simulate real events.
        while current_event_time < event_ending_date:
            category_slug = category_slugs[event_number % len(category_slugs)]
            main_organizer = organizers[event_number % len(organizers)]
            event_name = f"Událost od {main_organizer.last_name} ({event_number})"
            # Max 3 other organizers
            other_organizers = [
                *organizers[event_number % 3 : event_number % 3 + (event_number % 4)],
                main_organizer,
            ]
            participants = all_members[event_number % 8 :: event_number % 4 + 2]
            self.create_event(
                event_name,
                current_event_time,
                current_event_time + time_delta,
                basic_section,
                main_organizer,
                other_organizers=other_organizers,
                cooks=other_organizers[:1] if event_number % 3 == 0 else None,
                participants=participants,
                category_slug=category_slug,
            )

            current_event_time += time_delta
            event_number += 1

    def _next_email(self):
        """Generator of unique email address."""
        self._email_number += 1
        return f"original_email{self._email_number}@email.com"

    def _random_phonenum(self):
        return "777 777 777"
