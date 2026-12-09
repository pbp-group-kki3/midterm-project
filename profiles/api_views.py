from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.reverse import reverse

from blog.models import SavedArticle
from comparison.models import SavedComparison
from main.models import FavoriteProduct, ViewHistory
from profiles.models import Profile
from profiles.preferences import ALLERGY_CHOICES, DIET_CHOICES
from profiles.saved import SAVED_CATEGORIES, saved_items
from profiles.serializers import ProfileSerializer, RegisterSerializer


class CsrfExemptSessionAuthentication(SessionAuthentication):
    def enforce_csrf(self, request):
        return


@api_view(["GET"])
@permission_classes([AllowAny])
def api_auth_root(request):
    return Response(
        {
            "login": reverse("api_login", request=request),
            "register": reverse("api_register", request=request),
            "logout": reverse("api_logout", request=request),
            "profile": reverse("api_profile", request=request),
            "profile_picture_delete": reverse(
                "api_profile_picture_delete", request=request
            ),
            "profile_delete": reverse("api_profile_delete", request=request),
            "password_change": reverse("api_change_password", request=request),
            "saved": reverse("api_saved_list", request=request),
            "history": reverse("api_history_list", request=request),
            "history_clear": reverse("api_history_clear", request=request),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "POST"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([AllowAny])
def api_login(request):
    if request.method == "GET":
        return Response(
            {
                "authenticated": request.user.is_authenticated,
                "username": (
                    request.user.username if request.user.is_authenticated else None
                ),
                "post_payload_example": {
                    "username": "your_username",
                    "password": "your_password",
                },
            },
            status=status.HTTP_200_OK,
        )

    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""

    user = authenticate(request, username=username, password=password)
    if user is None:
        return Response(
            {
                "status": False,
                "message": "Invalid username or password.",
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    if not user.is_active:
        return Response(
            {
                "status": False,
                "message": "Account is disabled.",
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    login(request, user)
    profile, _ = Profile.objects.get_or_create(user=user)
    return Response(
        {
            "status": True,
            "message": "Login successful!",
            "username": user.username,
            "email": user.email,
            "profile": ProfileSerializer(profile, context={"request": request}).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "POST"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([AllowAny])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def api_register(request):
    if request.method == "GET":
        return Response(
            {
                "available_diets": [k for k, _ in DIET_CHOICES],
                "available_allergies": [k for k, _ in ALLERGY_CHOICES],
                "post_payload_example": {
                    "username": "newuser",
                    "email": "newuser@example.com",
                    "password": "strongpassword123",
                    "password2": "strongpassword123",
                    "diet": ["halal"],
                    "allergies": ["Peanuts"],
                },
            },
            status=status.HTTP_200_OK,
        )

    serializer = RegisterSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                "status": False,
                "message": "Registration failed.",
                "errors": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    user = serializer.save()
    return Response(
        {
            "status": True,
            "message": "Account created successfully!",
            "username": user.username,
            "email": user.email,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "POST"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([AllowAny])
def api_logout(request):
    if request.method == "GET":
        return Response(
            {
                "authenticated": request.user.is_authenticated,
                "username": (
                    request.user.username if request.user.is_authenticated else None
                ),
                "detail": "Click POST below to log out.",
            },
            status=status.HTTP_200_OK,
        )

    username = request.user.username if request.user.is_authenticated else ""
    logout(request)
    return Response(
        {
            "status": True,
            "message": "Logged out successfully!",
            "username": username,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "POST", "PUT", "PATCH"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def api_profile(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)

    if request.method == "GET":
        serializer = ProfileSerializer(profile, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    serializer = ProfileSerializer(
        profile,
        data=request.data,
        partial=True,
        context={"request": request},
    )
    if serializer.is_valid():
        serializer.save()
        return Response(
            {
                "status": True,
                "message": "Profile updated successfully.",
                "profile": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    return Response(
        {
            "status": False,
            "message": "Invalid profile data.",
            "errors": serializer.errors,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


@api_view(["POST", "DELETE"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_profile_picture_delete(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if profile.profile_picture:
        profile.profile_picture.delete(save=True)

    return Response(
        {
            "status": True,
            "message": "Profile picture removed.",
            "initial": request.user.username[:1].upper(),
            "profile": ProfileSerializer(profile, context={"request": request}).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_change_password(request):
    current_password = request.data.get("current_password", "")
    new_password = request.data.get("new_password", "")
    confirm_password = request.data.get("confirm_password", "")

    if not request.user.check_password(current_password):
        return Response(
            {"status": False, "message": "Current password is incorrect."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if new_password != confirm_password:
        return Response(
            {"status": False, "message": "New passwords do not match."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        validate_password(new_password, request.user)
    except ValidationError as exc:
        return Response(
            {"status": False, "message": " ".join(exc.messages)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    request.user.set_password(new_password)
    request.user.save()
    update_session_auth_hash(request, request.user)
    return Response(
        {"status": True, "message": "Password changed successfully."},
        status=status.HTTP_200_OK,
    )


@api_view(["POST", "DELETE"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_profile_delete(request):
    user = request.user
    logout(request)
    user.delete()
    return Response(
        {"status": True, "message": "Account deleted successfully."},
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_saved_list(request):
    valid_categories = {key for key, _ in SAVED_CATEGORIES}
    category = request.query_params.get("category", "all").lower()
    if category not in valid_categories:
        category = "all"

    raw_items = saved_items(request.user, category)
    serialized = [
        {
            "id": item.get("id"),
            "item_type": item.get("item_type"),
            "title": item["title"],
            "type": item["type"],
            "metadata": item["metadata"],
            "created_at": item["created_at"].isoformat()
            if item.get("created_at")
            else None,
            "open_url": item.get("open_url"),
            "remove_url": item.get("remove_url"),
        }
        for item in raw_items
    ]

    return Response(
        {
            "category": category,
            "count": len(serialized),
            "items": serialized,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST", "DELETE"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_saved_remove(request, item_type, pk):
    item_type = item_type.lower()

    if item_type == "product":
        obj = get_object_or_404(FavoriteProduct, pk=pk, user=request.user)
    elif item_type == "comparison":
        obj = get_object_or_404(SavedComparison, pk=pk, user=request.user)
    elif item_type == "article":
        obj = get_object_or_404(SavedArticle, pk=pk, user=request.user)
    elif item_type == "meal":
        from food_of_the_day.models import SavedMeal

        obj = get_object_or_404(SavedMeal, pk=pk, user=request.user)
    else:
        return Response(
            {"status": False, "message": f"Unknown saved item type: {item_type}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    obj.delete()
    return Response(
        {"status": True, "message": "Saved item removed."},
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_history_list(request):
    records = ViewHistory.objects.filter(user=request.user).order_by("-viewed_at")
    items = [
        {
            "id": record.pk,
            "barcode": record.barcode,
            "product_name": record.product_name or "Unknown Product",
            "viewed_at": record.viewed_at.isoformat() if record.viewed_at else None,
        }
        for record in records
    ]
    return Response(
        {"count": len(items), "items": items},
        status=status.HTTP_200_OK,
    )


@api_view(["POST", "DELETE"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_history_delete(request, item_id):
    record = get_object_or_404(ViewHistory, pk=item_id, user=request.user)
    record.delete()
    return Response(
        {"status": True, "message": "History item removed."},
        status=status.HTTP_200_OK,
    )


@api_view(["POST", "DELETE"])
@authentication_classes([CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def api_history_clear(request):
    ViewHistory.objects.filter(user=request.user).delete()
    return Response(
        {"status": True, "message": "Viewing history cleared."},
        status=status.HTTP_200_OK,
    )