import logging
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import date
from itertools import zip_longest
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from threading import Lock
from time import sleep
from zipfile import ZIP_DEFLATED, ZipFile

import xlsxwriter
from bis import emails
from bis.background import closes_db_connection
from bis.helpers import print_progress
from bis.models import User
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.files.temp import NamedTemporaryFile
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import FileResponse
from django.template import Context, Template
from django.template.response import TemplateResponse
from django.utils.formats import date_format
from django.utils.text import get_valid_filename
from event.models import Event
from feedback.models import EventFeedback
from other.models import SavedFile
from questionnaire.models import EventApplication
from rest_framework.serializers import ModelSerializer
from translation.translate import _
from xlsx_export.serializers import (
    AdministrationUnitExportSerializer,
    DonationExportSerializer,
    DonorExportSerializer,
    EventApplicationExportSerializer,
    EventExportSerializer,
    EventFeedbackExportSerializer,
    LocationExportSerializer,
    MembershipExportSerializer,
    SectionedExportSerializer,
    UserExportSerializer,
)

lock = Lock()


class XLSXWriter:
    def __init__(self, file_name):
        self.tmp_file = NamedTemporaryFile(
            mode="w",
            suffix=".xlsx",
            newline="",
            encoding="utf8",
            prefix=file_name + "_",
        )
        self.writer = xlsxwriter.Workbook(self.tmp_file.name, {"constant_memory": True})

        self.format = lambda: None
        self.format.green = self.writer.add_format({"bg_color": "#c9ffc9"})
        self.format.red = self.writer.add_format({"bg_color": "#ff9999"})
        self.format.shrink = self.writer.add_format()
        self.format.shrink.set_shrink()
        self.format.text_wrap = self.writer.add_format()
        self.format.text_wrap.set_text_wrap()
        self.format.text_wrap_alt = self.writer.add_format()
        self.format.text_wrap_alt.set_text_wrap()
        self.format.text_wrap_alt.set_bg_color("#f2f2f2")
        self.format.bold = self.writer.add_format()
        self.format.bold.set_shrink()
        self.format.bold.set_bold()
        self.format.bold.set_bg_color("#d9e1f2")
        self.format.header = self.writer.add_format()
        self.format.header.set_shrink()
        self.format.header.set_bold()
        self.format.header.set_border()
        self.format.header.set_bg_color("#d9e1f2")
        self.stats = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))

        self.worksheet = None
        self.row = 0
        self.header_keys = []
        self.header_height = 0
        self.widths = {}

    def get_file(self):
        self.writer.close()
        self.tmp_file.flush()

        return self.tmp_file

    def add_worksheet(self, name):
        self.worksheet = self.writer.add_worksheet(name)
        self.row = 0
        self.header_keys = []
        self.header_height = 0
        self.widths = {}

    def from_queryset(self, queryset, serializer_class, name=None, context=None):
        if name is None:
            name = queryset.model._meta.verbose_name_plural

        self.add_worksheet(name)

        if context is None:
            queryset = serializer_class.get_related(queryset)
        else:
            queryset = serializer_class.get_related(queryset, context)
        header = None

        for page in Paginator(queryset, 100):
            print_progress("exporting xlsx", page.number, page.paginator.num_pages)
            serializer = serializer_class(
                page.object_list, many=True, context=context or {}
            )
            for item in serializer.data:
                if not self.row:
                    header = self.get_fields(serializer, queryset)
                    hidden_keys = getattr(
                        serializer.child, "_hidden_first_sheet_keys", set()
                    )
                    display_header = {
                        k: v for k, v in header.items() if k not in hidden_keys
                    }
                    self.write_header(display_header)

                self.write_row(item)
                self.add_stats(queryset.model, item)

        self.set_column_widths()
        self.write_stats(queryset.model, header)

    def set_column_widths(self):
        for i, key in enumerate(self.header_keys):
            width = min(50, self.widths[key])
            self.worksheet.set_column(i, i, width=width)
        if self.header_height and self.header_keys:
            self.worksheet.autofilter(
                self.header_height - 1,
                0,
                max(self.row - 1, self.header_height),
                len(self.header_keys) - 1,
            )

    @staticmethod
    def format_stats(stats):
        extra = {}
        for key, stat in list(stats.items()):
            if "sum" in stat:
                stats[key] = round(stat["sum"] / stat["count"], 1)
            else:
                stats[key] = [f"{k}: {v}x" for k, v in stat.items()]
                for k, v in stat.items():
                    stats[f"{key}__{k}"] = v
                    extra[f"{key}__{k}"] = k

        return extra

    def write_stats(self, model, header):
        if not header:
            return

        stats_header = {
            key: header.get(key[:-6], value)
            for key, value in header.items()
            if key.endswith("__stat")
        }

        if model is EventFeedback:
            self.add_worksheet("Dle akce")

            extra = {}
            for stats in self.stats["Dle akce"].values():
                extra |= self.format_stats(stats)

            extra_header = {
                "event": header["event"],
                "event_group": "Druh akce",
                "event_category": "Typ akce",
                "event_participants": "Počet účastníků",
                "event_feedbacks": "Počet ZV",
            }
            self.get_extra_header(extra, extra_header, stats_header)

            self.write_header(extra_header)
            events = Event.objects.filter(id__in=self.stats["Dle akce"])
            events = {event.id: event for event in events}
            for event_id, stats in self.stats["Dle akce"].items():
                event = events[event_id]
                self.write_row(
                    {
                        "event": event.name,
                        "event_group": event.group,
                        "event_category": event.category,
                        "event_participants": (
                            hasattr(event, "record")
                            and event.record.get_participants_count()
                        )
                        or 0,
                        "event_feedbacks": event.feedbacks.count(),
                    }
                    | stats
                )
                self.set_column_widths()

            self.add_worksheet("Dohromady")
            stats = self.stats["Dohromady"]["All"]
            extra = self.format_stats(stats)

            extra_header = {}
            self.get_extra_header(extra, extra_header, stats_header)
            self.write_header(extra_header)
            self.write_row(stats)
            self.set_column_widths()

    def get_extra_header(self, extra, extra_header, stats_header):
        for key, value in stats_header.items():
            label = getattr(value, "label", value) or key
            has_children = any(k.startswith(key + "__") for k in extra)
            if has_children:
                extra_header[key] = [label, label]
                for k, v in extra.items():
                    if k.startswith(key + "__"):
                        extra_header[k] = [label, v]
            else:
                extra_header[key] = value

    def add_stats(self, model, item):
        if model is EventFeedback:
            for key, value in item.items():
                if not key.endswith("__stat") or value is None:
                    continue

                if isinstance(value, int):
                    stat = {"count": 1, "sum": value}
                else:
                    if not isinstance(value, list):
                        value = [value]
                    stat = value

                stat = Counter(stat)
                self.stats["Dle akce"][item["event_id"]][key].update(stat)
                self.stats["Dohromady"]["All"][key].update(stat)

    def get_fields(self, serializer, queryset):
        fields = serializer.child.get_fields()
        if fn := getattr(serializer.child, "get_extra_fields", None):
            fields.update(fn(queryset))
        if queryset.model is EventFeedback:
            fields.pop("event_id")
        return fields

    def write_values(self, values):
        values = dict(values)
        height = 0
        for i, key in enumerate(self.header_keys):
            value = values.get(key)
            if isinstance(value, list):
                value = "\n".join(str(v) for v in value)
            if value is False:
                value = "ne"
            if value is True:
                value = "ano"
            if value is None:
                value = "-"
            if not isinstance(value, (str, int, float)):
                value = str(value)
            self.widths.setdefault(key, 0)
            self.widths[key] = max(
                self.widths[key], max(len(row) for row in str(value).split("\n")) / 1.5
            )
            height = max(height, str(value).count("\n"))
            if self.row < self.header_height:
                row_format = self.format.bold
            elif (self.row - self.header_height) % 2 == 1:
                row_format = self.format.text_wrap_alt
            else:
                row_format = self.format.text_wrap
            self.worksheet.write(self.row, i, value, row_format)

        self.worksheet.set_row(self.row, 16 + height * 12)
        self.row += 1

    def get_header_values(self, fields, prefix=None, key_prefix=""):
        if prefix is None:
            prefix = []
        if key_prefix:
            key_prefix += "_"
        for key, value in fields.items():
            if isinstance(value, ModelSerializer):
                yield from self.get_header_values(
                    value.get_fields(),
                    [*prefix, value.Meta.model._meta.verbose_name],
                    key_prefix + key,
                )
            elif isinstance(value, list):
                self.header_keys.append(key_prefix + key)
                yield key_prefix + key, [*prefix, *value]
            else:
                self.header_keys.append(key_prefix + key)
                yield key_prefix + key, [*prefix, getattr(value, "label", value) or key]

    def write_header(self, fields):
        values = list(self.get_header_values(fields))
        self.header_height = max(len(prefixes) for _, prefixes in values)
        for i in range(self.header_height):
            row_data = [
                (
                    key,
                    (
                        prefixes[-self.header_height + i]
                        if len(prefixes) >= self.header_height - i
                        else ""
                    ),
                )
                for key, prefixes in values
            ]
            self.write_values(row_data)
            # Merge consecutive header cells with the same non-empty value
            header_row = self.row - 1
            groups = []
            for col, (__, value) in enumerate(row_data):
                if groups and groups[-1][2] == value and value != "":
                    groups[-1] = (groups[-1][0], col, value)
                else:
                    groups.append((col, col, value))
            for start_col, end_col, value in groups:
                if start_col != end_col and value:
                    self.worksheet.merge_range(
                        header_row,
                        start_col,
                        header_row,
                        end_col,
                        value,
                        self.format.header,
                    )
        self.worksheet.freeze_panes(self.row, 0)

    def get_row_values(self, item, key_prefix=""):
        if key_prefix:
            key_prefix += "_"
        for key, value in item.items():
            full_key = key_prefix + key
            if isinstance(value, dict) and full_key not in self.header_keys:
                yield from self.get_row_values(value, full_key)
            else:
                yield full_key, value

    def write_row(self, item):
        self.write_values(self.get_row_values(item))

    def events_stats(self, queryset):
        self.add_worksheet("Účastníci a orgové akcí")
        participants = User.objects.filter(participated_in_events__event__in=queryset)
        organizers = User.objects.filter(events_where_was_organizer__in=queryset)
        main_organizers = User.objects.filter(
            events_where_was_as_main_organizer__in=queryset
        )

        self.write_header(
            dict(
                p="Účastníci",
                pe="Emaily",
                pc="Počet účastí",
                o="Orgové",
                oe="Emaily orgů",
                oc="Počet zorganizovaných akcí",
                m="Hlavní orgové",
                me="Emaily hlavních orgů",
                mc="Počet odvedených akcí",
            )
        )

        for line in zip_longest(
            *zip(*Counter(participants).most_common()),
            *zip(*Counter(organizers).most_common()),
            *zip(*Counter(main_organizers).most_common()),
            fillvalue="",
        ):
            row = []
            for item in line:
                if isinstance(item, User):
                    row += [item.get_name(), item.email or ""]
                else:
                    row += [item]

            row = dict(zip(self.header_keys, row))
            self.write_row(row)

        for i in [0, 1, 3, 4, 6, 7]:
            self.worksheet.set_column(i, i, width=30)

        participants = (
            participants.annotate(count=Count("id")).distinct().order_by("-count")
        )
        organizers = (
            organizers.annotate(count=Count("id")).distinct().order_by("-count")
        )
        main_organizers = (
            main_organizers.annotate(count=Count("id")).distinct().order_by("-count")
        )
        self.from_queryset(participants, UserExportSerializer, "Účastníci")
        self.from_queryset(organizers, UserExportSerializer, "Organizátoři")
        self.from_queryset(main_organizers, UserExportSerializer, "Hlavní organizátoři")


executor = ThreadPoolExecutor(max_workers=1)


def download(file, name):
    # FileResponse keeps only what follows the last slash, and event names have them
    return FileResponse(
        open(file.name, "rb"), as_attachment=True, filename=name.replace("/", "-")
    )


@closes_db_connection
def send_later(request, result, name):
    try:
        file = result.result()
        saved_file = SavedFile.store(file.name, f"{name}.xlsx")
        emails.text(
            [request.user.email],
            "Vygenerovaný export",
            f"tu: {saved_file.get_absolute_url()} máš!",
        )
    except Exception:
        logging.exception("Failed sending xlsx export")


def choose_sections(model_admin, request, serializer_class, available):
    return TemplateResponse(
        request,
        "xlsx_export/choose_sections.html",
        {
            **model_admin.admin_site.each_context(request),
            "title": "Exportuj data",
            "opts": model_admin.model._meta,
            "sections": [
                (slug, serializer_class.sections[slug].label) for slug in available
            ],
            "selected": request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
            "select_across": request.POST.get("select_across", "0"),
            "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
        },
    )


@admin.action(description="Exportuj data")
def export_to_xlsx(model_admin, request, queryset):
    serializer_class = EXPORT_SERIALIZERS[queryset.model]
    context = None
    if issubclass(serializer_class, SectionedExportSerializer):
        available = serializer_class.available_sections(request)
        if "export" not in request.POST:
            return choose_sections(model_admin, request, serializer_class, available)
        sections = [s for s in request.POST.getlist("sections") if s in available]
        context = serializer_class.export_context(request, model_admin, sections)

    result = executor.submit(closes_db_connection(do_export_to_xlsx), queryset, context)
    name = get_valid_filename(queryset.model._meta.verbose_name_plural)
    for __ in range(20):
        sleep(1)
        if result.done():
            file = result.result()
            return download(file, f"{name}.xlsx")

    executor.submit(send_later, request, result, name)
    messages.warning(
        request,
        f"Buď tvůj export trvá dlouho, nebo se čeká na dokončení exportů ostatních, až bude hotov, pošlu ti ho na e-mail {request.user.email}",
    )


def export_to_xlsx_response(queryset, name):
    file = do_export_to_xlsx(queryset)
    return download(file, f"{name}.xlsx")


EXPORT_SERIALIZERS = {
    serializer.Meta.model: serializer
    for serializer in [
        UserExportSerializer,
        EventExportSerializer,
        DonorExportSerializer,
        DonationExportSerializer,
        AdministrationUnitExportSerializer,
        EventApplicationExportSerializer,
        MembershipExportSerializer,
        EventFeedbackExportSerializer,
        LocationExportSerializer,
    ]
}


def do_export_to_xlsx(queryset, context=None):
    serializer_class = EXPORT_SERIALIZERS[queryset.model]
    writer = XLSXWriter(queryset.model._meta.verbose_name_plural)
    writer.from_queryset(queryset, serializer_class, context=context)
    if queryset.model is Event:
        writer.events_stats(queryset)

    file = writer.get_file()
    return file


def get_attendance_list_data(event, use_participants):
    organizers = list(event.other_organizers.all())
    if use_participants:
        rows = list(
            event.record.get_all_participants()
            if hasattr(event, "record")
            else event.other_organizers.all()
        )
    else:
        applications = list(
            EventApplication.objects.filter(
                state__in=["pending", "approved"], event_registration__event=event
            ).order_by("state", "created_at")
        )
        rows = organizers + applications

    for item in rows:
        address = getattr(item, "address", "")
        if not address and (applications_user := getattr(item, "user", None)):
            address = getattr(applications_user, "address", "")

        yield {
            "name": item.first_name + " " + item.last_name,
            "birthday": item.birthday and item.birthday.strftime("%d. %m. %Y"),
            "address": address and f"{address.street}, {address.city}",
            "zip_code": address and address.zip_code,
            "email": item.email,
            "phone": str(item.phone),
            "is_organizer": item in organizers,
        }

    for i in range(max(10, len(rows) // 10)):
        yield {}


def get_attendance_list_rows(ws):
    for i in range(13):
        yield i + 17

    for i in range(25):
        yield i + 31

    start_i = 39
    start = 30
    rows = 26
    while True:
        for i in range(rows):
            source_row = start + i
            row = start + rows + i
            ws.row_dimensions[row] = copy(ws.row_dimensions[source_row])
            for col in "ABSCDEFGH":
                ws[f"{col}{row}"] = None
                ws[f"{col}{row}"]._style = copy(ws[f"{col}{source_row}"]._style)

            if i != 0:
                ws[f"A{row}"] = start_i
                start_i += 1

        start += rows

        for i in range(25):
            yield start + 1 + i


def get_attendance_list(event: Event, formatting, use_participants=False):
    name = f"{'Účastnická' if use_participants else 'Prezenční'} listina {event.name}"
    if formatting == "xlsx":
        if use_participants:
            queryset = (
                hasattr(event, "record") and event.record.get_all_participants()
            ) or event.other_organizers.all()
        else:
            queryset = EventApplication.objects.filter(
                state__in=["pending", "approved"], event_registration__event=event
            ).order_by("state", "created_at")

        return export_to_xlsx_response(queryset, name)

    assert formatting == "pdf"
    data = {
        "event": event.name,
        "location": event.location.name,
        "date": event.get_date(),
        "administration_unit": ", ".join(
            au.abbreviation for au in event.administration_units.all()
        ),
        "main_organizer": event.main_organizer.get_name(False),
        "data": list(get_attendance_list_data(event, use_participants)),
    }

    template_path = (
        Path(settings.BASE_DIR) / "xlsx_export" / "templates" / "attendance_list.html"
    )
    template = Template(template_path.read_text())
    context = Context(data)
    html_content = template.render(context)
    tmp_pdf = NamedTemporaryFile(
        mode="w", suffix=".pdf", newline="", encoding="utf8", prefix="attendance_list_"
    )
    # Imported here, not at module scope: weasyprint costs ~0.9s to import
    # and admin autodiscovery loads this module on every startup, but only
    # PDF export ever needs it.
    from weasyprint import HTML

    HTML(string=html_content, base_url=str(template_path.parent)).write_pdf(
        tmp_pdf.name
    )
    return download(tmp_pdf, f"{name}.pdf")


def export_files(event: Event):
    def mkdir(path):
        path.mkdir()
        return path

    with TemporaryDirectory() as tmp_dir:
        tmp_dir = Path(tmp_dir)
        if hasattr(event, "finance"):
            finance_path = mkdir(tmp_dir / _("models.EventFinance.name"))

            if event.finance.budget:
                copy2(event.finance.budget.path, finance_path)

            receipts_path = mkdir(
                finance_path / _("models.EventFinanceReceipt.name_plural")
            )
            for receipt in event.finance.receipts.all():
                copy2(receipt.receipt.path, receipts_path)

        if hasattr(event, "propagation"):
            propagation_path = mkdir(tmp_dir / _("models.EventPropagation.name"))

            images_path = mkdir(
                propagation_path / _("models.EventPropagationImage.name_plural")
            )
            for image in event.propagation.images.all():
                copy2(image.image.path, images_path)

        if hasattr(event, "record"):
            record_path = mkdir(tmp_dir / _("models.EventRecord.name"))

            attendance_list_pages_path = mkdir(
                record_path / _("models.EventAttendanceListPage.name_plural")
            )
            for attendance_list_page in event.record.attendance_list_pages.all():
                copy2(attendance_list_page.page.path, attendance_list_pages_path)

            photos_path = mkdir(record_path / _("models.EventPhoto.name_plural"))
            for photo in event.record.photos.all():
                copy2(photo.photo.path, photos_path)

        file = NamedTemporaryFile(suffix=".zip")

        with ZipFile(file.name, "w", ZIP_DEFLATED) as zip_file:
            for root, dirs, files in os.walk(tmp_dir):
                for _file in files:
                    zip_file.write(
                        os.path.join(root, _file),
                        os.path.relpath(os.path.join(root, _file), tmp_dir),
                    )

    return download(file, f"Soubory {event.name}.zip")


def get_donation_confirmation(donor):
    today = date.today()
    year = today.year - 1 if today.month < 6 else today.year
    created_at = today
    if today.month < 6:
        created_at = min(today, date(today.year, 1, 31))

    total = sum(
        donation.amount for donation in donor.donations.filter(donated_at__year=year)
    )
    assert total > 0, f"{donor} za poslední rok nic nedaroval"

    pronoun = donor.user.pronoun and donor.user.pronoun.slug
    pronoun_text, provided_text = "pan/slečna/paní", "poskytl/a"
    if pronoun == "man":
        pronoun_text, provided_text = "pan", "poskytl"
    if pronoun == "woman":
        pronoun_text, provided_text = "paní", "poskytla"

    template_path = (
        Path(settings.BASE_DIR)
        / "xlsx_export"
        / "templates"
        / "donation_confirmation.html"
    )
    template = Template(template_path.read_text())
    context = Context(
        {
            "date": date_format(created_at),
            "year": year,
            "amount": total,
            "pronoun": pronoun_text,
            "provided": provided_text,
            "first_name": donor.user.first_name,
            "last_name": donor.user.last_name,
            "address": donor.user.address,
            "company": getattr(donor, "company", None),
        }
    )
    html_content = template.render(context)
    tmp_pdf = NamedTemporaryFile(
        mode="w",
        suffix=".pdf",
        newline="",
        encoding="utf8",
        prefix="donation_confirmation_",
    )
    # Imported here, not at module scope: weasyprint costs ~0.9s to import
    # and admin autodiscovery loads this module on every startup, but only
    # PDF export ever needs it.
    from weasyprint import HTML

    HTML(string=html_content, base_url=str(template_path.parent)).write_pdf(
        tmp_pdf.name
    )
    return open(tmp_pdf.name, "rb"), year
