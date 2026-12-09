from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache.backends.locmem import LocMemCache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient

from comparison.api_views import ComparisonPreviewThrottle
from comparison.models import SavedComparison


class ComparisonApiTests(APITestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.owner = get_user_model().objects.create_user(username="owner")
        self.other = get_user_model().objects.create_user(username="other")
        self.codes = ["001", "002"]
        self.payload = {"name": "Breakfast", "notes": "Compare sugar", "barcodes": self.codes}
        self.preview = reverse("comparison_api:preview")
        self.saved = reverse("comparison_api:saved_list")
        lookup = patch("comparison.services.get_product", side_effect={
            "001": {"product_name": "Milk", "nutriments": {"sugars_100g": 3}},
            "002": {"product_name": "Oat drink", "nutriments": {"sugars_100g": 5}},
        }.get)
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)

    def test_guest_preview_preserves_order_and_partial_results(self):
        response = self.client.get(self.preview, {"barcode": [*self.codes, "003"]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual([p["barcode"] for p in data["products"]], self.codes)
        self.assertEqual(data["unavailable_barcodes"], ["003"])
        rows = data["sections"][1]["rows"]
        sugar = next(row for row in rows if row["label"] == "Sugars")
        self.assertEqual([cell["is_better"] for cell in sugar["cells"]], [True, False])

    def test_preview_ranks_extended_green_grades(self):
        self.lookup.side_effect = {
            "001": {"ecoscore_grade": "f"},
            "002": {"ecoscore_grade": "a-plus"},
            "003": {"product_name": "Product without Green-Score"},
        }.get
        response = self.client.get(self.preview, {"barcode": [*self.codes, "003"]})
        self.assertEqual(response.status_code, 200)
        rows = response.json()["sections"][0]["rows"]
        green = next(row for row in rows if row["label"] == "Green-Score")
        self.assertEqual(green["cells"], [
            {"display": "F", "is_better": False},
            {"display": "A+", "is_better": True},
            {"display": "Not available", "is_better": False},
        ])

    def test_invalid_selection_is_rejected_before_lookup(self):
        self.client.force_login(self.owner)
        for codes in ([], ["001"], ["001"] * 2, ["1", "2", "3", "4"],
                      ["001", "１２"], ["1", "2" * 33], ["001", 2], ["001", None]):
            with self.subTest(codes=codes):
                response = self.client.post(self.saved, {**self.payload, "barcodes": codes}, format="json")
                self.assertEqual(response.status_code, 400)
        self.lookup.assert_not_called()

    def test_unavailable_products_cannot_be_saved(self):
        self.client.force_login(self.owner)
        response = self.client.post(self.saved, {**self.payload, "barcodes": ["001", "003"]}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["unavailable_barcodes"], ["003"])
        self.assertFalse(SavedComparison.objects.exists())

    def test_native_session_can_manage_and_reopen_its_saved_lineup(self):
        self.client.force_login(self.owner)
        result = self.client.post(self.saved, self.payload, format="json")
        self.assertEqual(result.status_code, 201)
        record = result.json()
        detail = reverse("comparison_api:saved_detail", args=[record["id"]])
        retry = self.client.post(self.saved, self.payload, format="json")
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json(), record)
        self.assertEqual(self.client.get(self.saved).json(), [record])
        self.assertEqual(self.client.get(detail).json()["products"][0]["name"], "Milk")
        self.assertEqual(self.client.patch(detail, {"barcodes": ["003", "004"]}, format="json").status_code, 400)
        edit = self.client.patch(detail, {"notes": "Updated"}, format="json")
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(edit.json()["notes"], "Updated")
        self.assertEqual(edit.json()["barcodes"], self.codes)
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)

    @override_settings(COMPARISON_WEB_ORIGINS=["http://localhost:7357"],
                       CSRF_TRUSTED_ORIGINS=["http://localhost:7357"])
    def test_browser_save_uses_token_from_trusted_frontend(self):
        url = reverse("comparison_api:csrf_token")
        origin = {"HTTP_ORIGIN": "http://localhost:7357"}
        self.assertEqual(self.client.get(url, **origin).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url, HTTP_ORIGIN="https://other.example").status_code, 403)
        token = self.client.get(url, **origin).json()["token"]
        self.assertEqual(self.client.post(self.saved, self.payload, format="json", **origin).status_code, 403)
        response = self.client.post(self.saved, self.payload, format="json",
                                    HTTP_X_CSRFTOKEN=token, **origin)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get(self.saved).json()[0]["name"], "Breakfast")

    def test_saved_records_are_private_and_browser_writes_require_csrf(self):
        obj = SavedComparison.objects.create(user=self.owner, **self.payload)
        detail = reverse("comparison_api:saved_detail", args=[obj.pk])
        self.assertEqual(self.client.get(self.saved).status_code, 403)
        self.assertEqual(self.client.post(self.saved, self.payload, format="json").status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.saved).json(), [])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.patch(detail, {"name": "Changed"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.delete(detail, HTTP_ORIGIN="https://example.org").status_code, 403)
        self.assertTrue(SavedComparison.objects.filter(pk=obj.pk).exists())

    def test_collection_query_count_is_constant_and_repeated_patch_skips_write(self):
        self.client.force_authenticate(user=self.owner)
        for size in (1, 25):
            existing = SavedComparison.objects.count()
            SavedComparison.objects.bulk_create([
                SavedComparison(user=self.owner, name="Pair", barcodes=[str(n), "1000"])
                for n in range(existing, size)
            ])
            with self.assertNumQueries(1):
                self.assertEqual(len(self.client.get(self.saved).json()), size)
        record = SavedComparison.objects.first()
        url = reverse("comparison_api:saved_detail", args=[record.pk])
        for notes, expected_writes in [("changed", 1), ("changed", 0)]:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.patch(url, {"notes": notes}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["notes"], notes)
            writes = [q["sql"] for q in queries if q["sql"].startswith("UPDATE")]
            self.assertEqual(len(writes), expected_writes)
            if writes:
                self.assertNotIn('"barcodes"', writes[0])

    def test_preview_throttle_limits_lookup_and_recovers_after_window(self):
        cache = LocMemCache("comparison-preview-unit-test", {})
        cache.clear()
        self.addCleanup(cache.clear)
        with (patch.object(ComparisonPreviewThrottle, "cache", cache),
              patch.object(ComparisonPreviewThrottle, "timer", staticmethod(lambda: 100))):
            for _ in range(60):
                self.assertEqual(self.client.get(self.preview, {"barcode": self.codes}).status_code, 200)
            calls = self.lookup.call_count
            blocked = self.client.get(self.preview, {"barcode": self.codes})
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked["Retry-After"], "60")
            self.assertEqual(self.lookup.call_count, calls)
            self.client.force_authenticate(self.owner)
            self.assertEqual(self.client.get(self.preview, {"barcode": self.codes}).status_code, 200)
            self.client.force_authenticate(None)
            with patch.object(ComparisonPreviewThrottle, "timer", staticmethod(lambda: 161)):
                self.assertEqual(self.client.get(self.preview, {"barcode": self.codes}).status_code, 200)
