from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient


@override_settings(CSRF_TRUSTED_ORIGINS=["http://localhost:7357"])
class BlogMobileTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        media = override_settings(MEDIA_ROOT=temp.name)
        media.enable()
        self.addCleanup(media.disable)
        self.client = APIClient(enforce_csrf_checks=True)
        self.origin = {"HTTP_ORIGIN": "http://localhost:7357"}
        self.base = "/api/blog/articles/"
        self.user = get_user_model().objects.create_user("writer")
        self.reader = get_user_model().objects.create_user("reader")

    def login(self, user):
        self.client.force_login(user)
        r = self.client.get("/api/blog/session/", **self.origin)
        self.assertEqual(r.json()["viewer"]["id"], user.pk)
        return dict(self.origin, HTTP_X_CSRFTOKEN=r.json()["csrf"])

    def test_mobile_workflow(self):
        self.assertEqual(self.client.get(self.base).json()["articles"], [])
        data = {"title": "Test", "body": "Body", "topic": "recycling"}
        self.assertEqual(self.client.post(self.base, data).status_code, 401)
        headers = self.login(self.user)
        self.assertEqual(self.client.post(self.base, data, **self.origin).status_code, 403)
        image = BytesIO()
        Image.new("RGB", (2, 2)).save(image, "PNG")
        data["cover_image"] = SimpleUploadedFile("test.png", image.getvalue(), "image/png")
        response = self.client.post(self.base, data, **headers)
        self.assertEqual(response.status_code, 201, response.content)
        article = response.json()["article"]
        url = self.base + article["slug"] + "/"
        edited = self.client.patch(url, {"title": "Updated"}, format="json", **headers)
        self.assertEqual(edited.json()["article"]["cover_image"], article["cover_image"])
        headers = self.login(self.reader)
        self.assertEqual(self.client.patch(url, {"title": "Other"}, **headers).status_code, 403)
        self.assertEqual(self.client.delete(url, **headers).status_code, 403)
        for desired in (True, False, True):
            r = self.client.post(url + "save/", {"saved": desired}, format="json", **headers)
            self.assertEqual(r.json()["is_saved"], desired)
        comments = url + "comments/"
        self.assertEqual(self.client.post(comments, {"text": " "}, **headers).status_code, 400)
        parent = self.client.post(comments, {"text": "Hello"}, **headers).json()["comment"]["id"]
        self.assertEqual(self.client.post(comments, {"text": "Reply", "parent": parent}, **headers).status_code, 201)
        for liked in (True, False):
            r = self.client.post(f"{comments}{parent}/like/", {"liked": liked}, format="json", **headers)
            self.assertEqual(r.json()["like_count"], int(liked))
        self.assertEqual(len(self.client.get(url).json()["article"]["comments"][0]["replies"]), 1)
        headers = self.login(self.user)
        self.assertEqual(self.client.get("/api/blog/saved/").json()["saved_articles"], [])
        self.assertEqual(self.client.delete(url, **headers).status_code, 200)
        self.login(self.reader)
        saved = self.client.get("/api/blog/saved/").json()["saved_articles"]
        self.assertIsNone(saved[0]["article_slug"])