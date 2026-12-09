from django.urls import path
from profiles import api_views

urlpatterns = [
    path("", api_views.api_auth_root, name="api_auth_root"),
    path("login/", api_views.api_login, name="api_login"),
    path("register/", api_views.api_register, name="api_register"),
    path("logout/", api_views.api_logout, name="api_logout"),
    path("profile/", api_views.api_profile, name="api_profile"),
    path(
        "profile/picture/delete/",
        api_views.api_profile_picture_delete,
        name="api_profile_picture_delete",
    ),
    path(
        "profile/delete/",
        api_views.api_profile_delete,
        name="api_profile_delete",
    ),
    path(
        "password/change/",
        api_views.api_change_password,
        name="api_change_password",
    ),
    path("saved/", api_views.api_saved_list, name="api_saved_list"),
    path(
        "saved/<str:item_type>/<int:pk>/remove/",
        api_views.api_saved_remove,
        name="api_saved_remove",
    ),
    path("history/", api_views.api_history_list, name="api_history_list"),
    path(
        "history/<int:item_id>/delete/",
        api_views.api_history_delete,
        name="api_history_delete",
    ),
    path("history/clear/", api_views.api_history_clear, name="api_history_clear"),
]