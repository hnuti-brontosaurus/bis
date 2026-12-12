import gamebook
from django.urls import path

# from gamebook.filters import AdministrationUnitAutocomplete
from gamebook.views import (
    EditGameView,
    GamebookView,
    GameView,
    NewGameView,
    delete_comment,
    delete_game,
)

urlpatterns = [
    path("", GamebookView.as_view(), name="gamebook"),
    path("program/vytvorit/", NewGameView.as_view(), name="new_game"),
    path("program/<int:pk>/", GameView.as_view(), name="game"),
    path("program/<int:pk>/upravit/", EditGameView.as_view(), name="edit_game"),
    path("program/<int:pk>/prepnout/<str:what>/", gamebook.views.toggle),
    path("program/<int:pk>/smazat/", delete_game, name="delete_game"),
    path("komentar/<int:pk>/smazat/", delete_comment, name="delete_comment"),
    # path('autocomplete/administration_unit/', AdministrationUnitAutocomplete.as_view(),
    #      name='administration_unit_autocomplete'),
]
