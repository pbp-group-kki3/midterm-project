import datetime
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from food_of_the_day.models import MealOfTheDay, MealComment, SavedMeal


SAMPLE_RECIPE = {
    'id': 715497,
    'title': 'Cauliflower pasta',
    'image': 'https://img.spoonacular.com/recipes/715497-556x370.jpg',
    'readyInMinutes': 45,
    'servings': 2,
    'healthScore': 19,
    'sourceName': 'Spoonacular Test',
    'sourceUrl': 'https://spoonacular.com/recipes/cauliflower-pasta-715497',
    'nutrition': {
        'nutrients': [
            {'name': 'Calories', 'amount': 584, 'unit': 'kcal'},
            {'name': 'Protein', 'amount': 19, 'unit': 'g'},
            {'name': 'Fat', 'amount': 20, 'unit': 'g'},
            {'name': 'Vitamin C', 'amount': 40, 'unit': 'mg', 'percentOfDailyNeeds': 45},
        ]
    },
    'extendedIngredients': [
        {'original': '1 tbsp butter'},
        {'original': '2 cups cauliflower florets'},
    ],
    'analyzedInstructions': [
        {'steps': [{'step': 'Boil pasta and roast cauliflower.'}]}
    ],
}


class FoodOfTheDayApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='aryan', password='testpassword123')
        self.other_user = User.objects.create_user(username='other', password='testpassword123')

        today = timezone.localdate()
        yesterday = today - datetime.timedelta(days=1)

        self.today_meal = MealOfTheDay.objects.create(date=today, recipe_id=715497)
        self.past_meal = MealOfTheDay.objects.create(date=yesterday, recipe_id=715497)

    @patch('food_of_the_day.api_views.get_recipe', return_value=SAMPLE_RECIPE)
    def test_meal_list_returns_today_and_enriched_past_meals(self, mock_get_recipe):
        response = self.client.get(reverse('api_meal_list'))
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data['today']['id'], self.today_meal.id)
        self.assertEqual(data['today']['recipe']['title'], 'Cauliflower pasta')
        self.assertEqual(len(data['past_meals']), 1)
        past = data['past_meals'][0]
        self.assertEqual(past['id'], self.past_meal.id)
        self.assertEqual(past['title'], 'Cauliflower pasta')
        self.assertEqual(past['ready_in_minutes'], 45)
        self.assertEqual(past['servings'], 2)

    @patch('food_of_the_day.api_views.get_recipe', return_value=SAMPLE_RECIPE)
    def test_meal_detail_returns_recipe_and_comments(self, mock_get_recipe):
        MealComment.objects.create(user=self.user, meal=self.today_meal, text='Great recipe!')
        response = self.client.get(reverse('api_meal_detail', args=[self.today_meal.id]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['recipe']['title'], 'Cauliflower pasta')
        self.assertEqual(len(data['comments']), 1)
        self.assertEqual(data['comments'][0]['text'], 'Great recipe!')

    def test_unauthenticated_save_and_comment_rejected(self):
        save_res = self.client.post(reverse('api_toggle_save_meal', args=[self.today_meal.id]))
        self.assertIn(save_res.status_code, (401, 403))

        comment_res = self.client.post(
            reverse('api_meal_comments', args=[self.today_meal.id]),
            data={'text': 'Unauthorized comment'},
            content_type='application/json',
        )
        self.assertIn(comment_res.status_code, (401, 403))

    @patch('food_of_the_day.api_views.get_recipe', return_value=SAMPLE_RECIPE)
    def test_authenticated_toggle_save_and_list(self, mock_get_recipe):
        self.client.force_login(self.user)
        save_url = reverse('api_toggle_save_meal', args=[self.today_meal.id])

        res_save = self.client.post(save_url, data={}, content_type='application/json')
        self.assertEqual(res_save.status_code, 201)
        self.assertTrue(res_save.json()['saved'])
        self.assertTrue(SavedMeal.objects.filter(user=self.user, meal=self.today_meal).exists())

        res_saved_list = self.client.get(reverse('api_saved_meals'))
        self.assertEqual(res_saved_list.status_code, 200)
        saved_items = res_saved_list.json()
        self.assertEqual(len(saved_items), 1)
        self.assertEqual(saved_items[0]['recipe_title'], 'Cauliflower pasta')

        res_unsave = self.client.post(save_url, data={}, content_type='application/json')
        self.assertEqual(res_unsave.status_code, 200)
        self.assertFalse(res_unsave.json()['saved'])

    def test_authenticated_comment_create_and_owner_delete_via_post_or_delete(self):
        self.client.force_login(self.user)
        comments_url = reverse('api_meal_comments', args=[self.today_meal.id])

        res_create = self.client.post(
            comments_url,
            data={'text': 'Toasted breadcrumbs worked great!'},
            content_type='application/json',
        )
        self.assertEqual(res_create.status_code, 201)
        comment_id = res_create.json()['id']

        # Other user cannot delete
        self.client.force_login(self.other_user)
        delete_url = reverse('api_delete_comment', args=[comment_id])
        res_other_del = self.client.post(delete_url, data={}, content_type='application/json')
        self.assertEqual(res_other_del.status_code, 404)

        # Owner can delete via POST (used by CookieRequest on web)
        self.client.force_login(self.user)
        res_owner_del = self.client.post(delete_url, data={}, content_type='application/json')
        self.assertEqual(res_owner_del.status_code, 200)
        self.assertTrue(res_owner_del.json()['deleted'])
        self.assertFalse(MealComment.objects.filter(id=comment_id).exists())
