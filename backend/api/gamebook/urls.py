from api.gamebook import views
from django.urls import include, path
from rest_framework import routers

router = routers.DefaultRouter()
router.register("games", views.GameViewSet, "games")
router.register("game_files", views.GameFileViewSet, "game_files")
router.register("comments", views.CommentViewSet, "comments")

urlpatterns = [
    path("", include(router.urls)),
    path("categories/", views.categories),
    path("contributors/", views.contributors),
    path("administration_units/", views.administration_units),
]
