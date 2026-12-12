from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.forms import inlineformset_factory
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, TemplateView, UpdateView
from django.views.generic.edit import ModelFormMixin
from gamebook.forms import CommentForm, FilterForm, GameForm
from gamebook.models import Comment, CommentFile, Game, GameFile
from gamebook.permissions import (
    can_delete_comment,
    can_edit_game,
    filter_visible_comments,
    filter_visible_games,
    is_editor,
)

pages = {"pages": {"gamebook": "Programy", "new_game": "Vytvořit nový"}}


class GamebookView(TemplateView):
    template_name = "gamebook/gamebook.html"
    extra_context = {"page": "gamebook", **pages}
    form_class = FilterForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        games = (
            filter_visible_games(self.request.user, Game.objects)
            .select_related(
                "contributor",
                "administration_unit",
                "physical_category",
                "mental_category",
                "game_length_category",
                "preparation_length_category",
                "material_requirement_category",
                "organizers_number_category",
            )
            .prefetch_related(
                "thumbs_up",
                "favourites",
                "watchers",
                "tags",
                "location_category",
                "participant_number_category",
                "participant_age_category",
            )
        )
        context["form"] = form = FilterForm(self.request.GET, user=self.request.user)
        form.hide_validation_classes = True

        # a value the form rejects (a stale link, a contributor whose games are
        # gone) drops that one filter: cleaned_data keeps the valid fields
        form.is_valid()
        data = form.cleaned_data
        for field, value in data.items():
            if not value:
                pass
            elif field == "order":
                games = games.order_by(data["order"])  # todo order by other fields
            elif field == "search_input":
                games = games.search(value)
            elif field.endswith("category") or field == "tags":
                games = games.filter(**{f"{field}__in": value})
            elif field == "only_my_games":
                games = games.filter(contributor=self.request.user)
            elif field == "only_my_favourites":
                games = games.filter(favourites=self.request.user)
            elif field == "only_watched_by_me":
                games = games.filter(watchers=self.request.user)
            elif field == "contributor":
                games = games.filter(contributor___str__icontains=value)
            else:
                games = games.filter(**{field: value})

        paginator = Paginator(games, 12)
        page = self.request.GET.get("page")
        try:
            games = paginator.page(page)
        except PageNotAnInteger:
            # If page is not an integer, deliver first page.
            games = paginator.page(1)
        except EmptyPage:
            # If page is out of range (e.g. 9999), deliver last page of results.
            games = paginator.page(paginator.num_pages)

        context["games"] = games
        context["url"] = self.request.get_full_path()
        return context


GameFileFormSet = inlineformset_factory(
    Game, GameFile, fields=["file"], extra=1, can_delete_extra=False
)
CommentFileFormSet = inlineformset_factory(
    Comment, CommentFile, fields=["file"], extra=1, can_delete=False
)


class FormsetHandlingMixin:
    formset_class = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("formset", self.formset_class(instance=self.object))
        return context

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)

        # when not ok, return form response
        if response.status_code != 302:
            messages.error(request, "Někde něco chybí, zkontroluj formulář")
            return response

        formset = self.formset_class(request.POST, request.FILES, instance=self.object)
        if formset.is_valid():
            formset.save()
            messages.info(request, "Úspěšně uloženo")
            return response

        messages.error(request, "Chyba v uložení souborů, mrkni na to")
        return self.render_to_response(self.get_context_data(formset=formset))


class GameFormMixin:
    model = Game
    form_class = GameForm
    formset_class = GameFileFormSet

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}


class NewGameView(LoginRequiredMixin, GameFormMixin, FormsetHandlingMixin, CreateView):
    extra_context = {"page": "new_game", **pages}

    def form_valid(self, form):
        if not form.instance.contributor_id:
            form.instance.contributor = self.request.user
        return super().form_valid(form)


class EditGameView(LoginRequiredMixin, GameFormMixin, FormsetHandlingMixin, UpdateView):
    extra_context = {**pages}

    def get_object(self, queryset=None):
        game = super().get_object(queryset)
        if not can_edit_game(self.request.user, game):
            raise PermissionDenied
        return game


class GameView(ModelFormMixin, DetailView):
    model = Game
    extra_context = {**pages}
    form_class = CommentForm
    formset_class = CommentFileFormSet

    def get_queryset(self):
        return filter_visible_games(self.request.user, Game.objects)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("formset", self.formset_class())
        context["comments"] = filter_visible_comments(
            self.request.user, self.object.comments.all()
        )
        return context

    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        form = self.get_form()
        self.object = self.get_object()
        if not form.is_valid():
            messages.error(request, "Chyba v uložení komentáře, zkontroluj data")
            return self.form_invalid(form)

        form.instance.author = self.request.user
        form.instance.game = self.object

        formset = self.formset_class(
            request.POST, request.FILES, instance=form.instance
        )
        if not formset.is_valid():
            messages.error(request, "Chyba v uložení komentáře, zkontroluj data")
            return self.render_to_response(self.get_context_data(formset=formset))

        form.save()
        formset.save()
        messages.info(request, "Komentář vytvořen")
        return self.form_valid(form)

    # PUT is a valid HTTP verb for creating (with a known URL) or editing an
    # object, note that browsers only support POST for now.
    def put(self, *args, **kwargs):
        return self.post(*args, **kwargs)


@require_POST
@login_required
def toggle(request, pk, what):
    game = get_object_or_404(filter_visible_games(request.user, Game.objects), pk=pk)
    on = True
    if what == "is_verified":
        if not is_editor(request.user):
            raise PermissionDenied
        game.is_verified = not game.is_verified
        game.save()
        on = game.is_verified

    elif what in ("thumbs_up", "favourites", "watchers"):
        queryset = getattr(game, what)
        if request.user in queryset.all():
            queryset.remove(request.user)
            on = False
        else:
            queryset.add(request.user)

    else:
        raise Http404

    return JsonResponse({"on": on})


@require_POST
@login_required
def delete_game(request, pk):
    game = get_object_or_404(filter_visible_games(request.user, Game.objects), pk=pk)
    if not can_edit_game(request.user, game):
        raise PermissionDenied
    game.delete()
    messages.info(request, f"Program {game.name} smazán")
    return redirect("gamebook")


@require_POST
@login_required
def delete_comment(request, pk):
    games = filter_visible_games(request.user, Game.objects.all())
    comment = get_object_or_404(
        filter_visible_comments(request.user, Comment.objects.filter(game__in=games)),
        pk=pk,
    )
    if not can_delete_comment(request.user, comment):
        raise PermissionDenied
    comment.delete()
    messages.info(request, "Komentář smazán")
    return redirect("game", pk=comment.game_id)
