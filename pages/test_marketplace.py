import secrets
from datetime import timedelta
from io import StringIO
from pathlib import Path

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Booking, Favorite, NannyListing, Review, Service, UserProfile

User = get_user_model()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MarketplaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.customer = User.objects.create_user('market-customer', password=cls.password)
        cls.other = User.objects.create_user('market-other', password=cls.password)
        cls.nanny_user = User.objects.create_user('market-nanny', password=cls.password)
        cls.nanny_user.profile.role = UserProfile.Role.NANNY
        cls.nanny_user.profile.save()
        cls.other_nanny = User.objects.create_user('other-nanny')
        cls.other_nanny.profile.role = UserProfile.Role.NANNY
        cls.other_nanny.profile.save()
        cls.admin = User.objects.create_superuser('market-admin', 'admin@example.com', cls.password)
        cls.listing = NannyListing.objects.create(user=cls.nanny_user, name='Published Nanny', bio='A full biography', city='Salmiya', experience_years=7, specialties='Reading and drawing', languages='Arabic, English', hourly_rate='5.00', is_published=True)
        cls.hidden = NannyListing.objects.create(user=cls.other_nanny, name='Hidden Nanny', bio='Private CV', city='Hawally', specialties='Games', hourly_rate='3.00')

    def login(self, user=None):
        self.client.force_login(user or self.customer)

    def booking(self, **changes):
        data = dict(customer=self.customer, nanny=self.listing, date=timezone.localdate(), time='10:00', hours=2)
        data.update(changes)
        return Booking.objects.create(**data)

    def booking_data(self, **changes):
        data = {'date': str(timezone.localdate()), 'time': '10:00', 'hours': 2, 'message': 'A reading activity'}
        data.update(changes)
        return data

    def cv_data(self, **changes):
        data = {'name': self.listing.name, 'bio': self.listing.bio, 'city': self.listing.city, 'experience_years': 7, 'specialties': self.listing.specialties, 'languages': self.listing.languages, 'hourly_rate': '5.00', 'available': 'on'}
        data.update(changes)
        return data

    def test_directory_shows_only_published_active_profiles(self):
        response = self.client.get(reverse('about'))
        self.assertContains(response, self.listing.name)
        self.assertNotContains(response, self.hidden.name)
        self.nanny_user.is_active = False
        self.nanny_user.save()
        self.assertNotContains(self.client.get(reverse('about')), self.listing.name)
        self.assertEqual(self.client.get(reverse('nanny_detail', args=[self.listing.pk])).status_code, 404)

    def test_directory_search_rate_and_availability_filters(self):
        self.assertContains(self.client.get(reverse('about'), {'q': 'Reading'}), self.listing.name)
        self.assertNotContains(self.client.get(reverse('about'), {'q': 'does-not-exist'}), self.listing.name)
        self.assertNotContains(self.client.get(reverse('about'), {'max_rate': '4.00'}), self.listing.name)
        self.listing.available = False
        self.listing.save()
        self.assertNotContains(self.client.get(reverse('about'), {'available': 'on'}), self.listing.name)
        self.assertEqual(self.client.get(reverse('about'), {'max_rate': 'invalid'}).status_code, 200)

    def test_hidden_cv_is_available_only_to_owner_and_moderator(self):
        url = reverse('nanny_detail', args=[self.hidden.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login(self.other_nanny)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_rating_and_public_reviews_exclude_unapproved_reviews(self):
        Review.objects.create(nanny=self.listing, user=self.customer, author_name='Approved reviewer', text='Approved text', rating=4, is_approved=True)
        Review.objects.create(nanny=self.listing, user=self.other, author_name='Pending reviewer', text='Pending private text', rating=1)
        response = self.client.get(reverse('nanny_detail', args=[self.listing.pk]))
        self.assertEqual(response.context['nanny'].average_rating, 4)
        self.assertEqual(response.context['nanny'].review_count, 1)
        self.assertContains(response, 'Approved text')
        self.assertNotContains(response, 'Pending private text')
        self.assertNotContains(self.client.get(reverse('services')), 'Pending private text')

    def test_favorites_are_private_and_toggle_without_duplicates(self):
        self.login()
        url = reverse('favorite_toggle', args=[self.listing.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), reverse('nanny_detail', args=[self.listing.pk]))
        self.assertEqual(Favorite.objects.filter(user=self.customer, nanny=self.listing).count(), 1)
        self.assertContains(self.client.get(reverse('favorites')), self.listing.name)
        self.login(self.other)
        self.assertNotContains(self.client.get(reverse('favorites')), self.listing.name)
        self.login()
        self.client.post(url)
        self.assertFalse(Favorite.objects.filter(user=self.customer).exists())

    def test_nanny_cannot_use_customer_favorite_or_booking_actions(self):
        self.login(self.nanny_user)
        self.assertEqual(self.client.get(reverse('favorites')).status_code, 403)
        self.assertEqual(self.client.post(reverse('favorite_toggle', args=[self.listing.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data()).status_code, 403)

    def test_customer_cannot_edit_a_nanny_cv(self):
        self.login()
        self.assertEqual(self.client.get(reverse('nanny_edit')).status_code, 403)
        self.assertEqual(self.client.post(reverse('nanny_edit'), self.cv_data()).status_code, 403)

    def test_nanny_cv_edit_resets_publication_and_ignores_forged_owner(self):
        self.login(self.nanny_user)
        response = self.client.post(reverse('nanny_edit'), self.cv_data(bio='Updated biography', user=self.other_nanny.pk, is_published='on', is_demo='on', demo_photo='fake.png'))
        self.assertRedirects(response, reverse('nanny_edit'))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.bio, 'Updated biography')
        self.assertEqual(self.listing.user, self.nanny_user)
        self.assertFalse(self.listing.is_published)
        self.assertFalse(self.listing.is_demo)
        self.assertEqual(self.listing.demo_photo, '')
        self.hidden.refresh_from_db()
        self.assertEqual(self.hidden.bio, 'Private CV')

    def test_availability_change_alone_keeps_cv_approval(self):
        self.login(self.nanny_user)
        data = self.cv_data()
        data.pop('available')
        self.client.post(reverse('nanny_edit'), data)
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.available)
        self.assertTrue(self.listing.is_published)

    def test_new_nanny_can_create_only_one_cv(self):
        self.hidden.delete()
        self.login(self.other_nanny)
        for _ in range(2):
            self.assertRedirects(self.client.post(reverse('nanny_edit'), self.cv_data(name='New CV')), reverse('nanny_edit'))
        self.assertEqual(NannyListing.objects.filter(user=self.other_nanny).count(), 1)
        self.assertFalse(NannyListing.objects.get(user=self.other_nanny).is_published)

    def test_booking_creation_assigns_current_customer_and_pending_status(self):
        self.login()
        response = self.client.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data(customer=self.other.pk, nanny=self.hidden.pk, status='completed'))
        self.assertRedirects(response, reverse('my_bookings'))
        booking = Booking.objects.get()
        self.assertEqual(booking.customer, self.customer)
        self.assertEqual(booking.nanny, self.listing)
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_booking_rejects_past_dates_and_invalid_hours(self):
        self.login()
        for values in ({'date': str(timezone.localdate() - timedelta(days=1))}, {'hours': 0}, {'hours': 13}):
            response = self.client.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data(**values))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(Booking.objects.exists())

    def test_unpublished_or_unavailable_profiles_cannot_be_booked(self):
        self.login()
        self.assertEqual(self.client.post(reverse('booking_create', args=[self.hidden.pk]), self.booking_data()).status_code, 404)
        self.listing.available = False
        self.listing.save()
        self.assertEqual(self.client.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data()).status_code, 404)

    def test_booking_list_is_private_to_its_participants(self):
        booking = self.booking()
        self.login(self.other)
        self.assertNotContains(self.client.get(reverse('my_bookings')), self.listing.name)
        self.login(self.nanny_user)
        self.assertContains(self.client.get(reverse('my_bookings')), self.listing.name)
        self.assertEqual(self.client.get(reverse('my_bookings')).context['bookings'].get().pk, booking.pk)

    def test_customer_cannot_accept_or_complete_own_request(self):
        booking = self.booking()
        self.login()
        self.assertEqual(self.client.post(reverse('booking_action', args=[booking.pk]), {'action': 'accept'}).status_code, 403)
        booking.status = Booking.Status.ACCEPTED
        booking.save()
        self.assertEqual(self.client.post(reverse('booking_action', args=[booking.pk]), {'action': 'complete'}).status_code, 403)

    def test_other_accounts_cannot_change_booking_status(self):
        booking = self.booking()
        for user in (self.other, self.other_nanny):
            self.login(user)
            self.assertEqual(self.client.post(reverse('booking_action', args=[booking.pk]), {'action': 'accept'}).status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.PENDING)

    def test_nanny_can_accept_decline_and_complete_their_requests(self):
        first, second = self.booking(), self.booking()
        self.login(self.nanny_user)
        url = reverse('booking_action', args=[first.pk])
        self.assertRedirects(self.client.post(url, {'action': 'accept'}), reverse('my_bookings'))
        self.assertRedirects(self.client.post(url, {'action': 'complete'}), reverse('my_bookings'))
        first.refresh_from_db()
        self.assertEqual(first.status, Booking.Status.COMPLETED)
        self.client.post(reverse('booking_action', args=[second.pk]), {'action': 'decline'})
        second.refresh_from_db()
        self.assertEqual(second.status, Booking.Status.DECLINED)

    def test_customer_cancellation_and_invalid_transition(self):
        booking = self.booking()
        self.login()
        url = reverse('booking_action', args=[booking.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url, {'action': 'cancel'}), reverse('my_bookings'))
        self.assertEqual(self.client.post(url, {'action': 'cancel'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'action': 'unknown'}).status_code, 400)

    def test_future_booking_cannot_be_completed(self):
        booking = self.booking(status=Booking.Status.ACCEPTED, date=timezone.localdate() + timedelta(days=1))
        self.login(self.nanny_user)
        self.assertEqual(self.client.post(reverse('booking_action', args=[booking.pk]), {'action': 'complete'}).status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.ACCEPTED)

    def test_review_requires_a_completed_booking(self):
        self.login()
        url = reverse('review_create', args=[self.listing.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.booking(status=Booking.Status.ACCEPTED)
        self.assertEqual(self.client.post(url, {'rating': 5, 'text': 'Too early'}).status_code, 403)
        self.assertFalse(Review.objects.exists())

    def test_review_cannot_forge_approval_author_or_demo_status(self):
        self.booking(status=Booking.Status.COMPLETED)
        self.login()
        response = self.client.post(reverse('review_create', args=[self.listing.pk]), {'rating': 5, 'text': 'A real booking review', 'is_approved': 'on', 'is_demo': 'on', 'user': self.other.pk, 'author_name': 'Forged'})
        self.assertRedirects(response, reverse('nanny_detail', args=[self.listing.pk]))
        review = Review.objects.get()
        self.assertEqual(review.user, self.customer)
        self.assertEqual(review.author_name, self.customer.username)
        self.assertFalse(review.is_demo)
        self.assertFalse(review.is_approved)
        self.assertNotContains(self.client.get(reverse('services')), review.text)

    def test_review_edit_updates_same_record_and_requires_reapproval(self):
        self.booking(status=Booking.Status.COMPLETED)
        review = Review.objects.create(user=self.customer, nanny=self.listing, author_name='Original', text='Original', rating=4, is_approved=True)
        self.login()
        self.client.post(reverse('review_create', args=[self.listing.pk]), {'rating': 5, 'text': 'Updated review'})
        self.assertEqual(Review.objects.count(), 1)
        review.refresh_from_db()
        self.assertEqual(review.text, 'Updated review')
        self.assertFalse(review.is_approved)

    def test_review_rating_bounds_are_validated(self):
        self.booking(status=Booking.Status.COMPLETED)
        self.login()
        for rating in (0, 6):
            response = self.client.post(reverse('review_create', args=[self.listing.pk]), {'rating': rating, 'text': 'Invalid score'})
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(Review.objects.exists())

    def test_native_admin_can_change_account_role_and_status_without_granting_staff(self):
        self.login(self.admin)
        response = self.client.post(reverse('account_manage', args=[self.other.pk]), {'role': 'nanny', 'is_active': 'on', 'is_staff': 'on', 'is_superuser': 'on'})
        self.assertRedirects(response, reverse('admin_dashboard'))
        self.other.refresh_from_db()
        self.assertEqual(self.other.profile.role, UserProfile.Role.NANNY)
        self.assertFalse(self.other.is_staff)
        self.assertFalse(self.other.is_superuser)
        self.client.post(reverse('account_manage', args=[self.other.pk]), {'role': 'nanny'})
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_active)
        client = Client()
        client.post(reverse('login'), {'username': self.other.username, 'password': self.password})
        self.assertNotIn('_auth_user_id', client.session)

    def test_native_admin_cannot_lock_out_self_or_other_administrators(self):
        self.login(self.admin)
        self.assertEqual(self.client.post(reverse('account_manage', args=[self.admin.pk]), {'role': 'customer'}).status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin.is_superuser)

    def test_deactivating_a_nanny_hides_the_public_profile(self):
        self.login(self.admin)
        self.client.post(reverse('account_manage', args=[self.nanny_user.pk]), {'role': 'nanny'})
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.is_published)

    def test_admin_can_publish_hide_and_moderate_reviews(self):
        self.login(self.admin)
        url = reverse('listing_moderate', args=[self.hidden.pk])
        self.assertRedirects(self.client.post(url, {'action': 'publish'}), reverse('admin_dashboard'))
        self.hidden.refresh_from_db()
        self.assertTrue(self.hidden.is_published)
        self.client.post(url, {'action': 'hide'})
        self.hidden.refresh_from_db()
        self.assertFalse(self.hidden.is_published)
        review = Review.objects.create(nanny=self.listing, author_name='Pending', text='Pending review text', rating=5)
        self.client.post(reverse('review_moderate', args=[review.pk]), {'action': 'approve'})
        self.assertContains(self.client.get(reverse('services')), review.text)
        self.client.post(reverse('review_moderate', args=[review.pk]), {'action': 'hide'})
        self.assertNotContains(self.client.get(reverse('services')), review.text)

    def test_inactive_nanny_cannot_be_published(self):
        self.other_nanny.is_active = False
        self.other_nanny.save()
        self.login(self.admin)
        self.assertEqual(self.client.post(reverse('listing_moderate', args=[self.hidden.pk]), {'action': 'publish'}).status_code, 400)

    def test_ordinary_accounts_and_unprivileged_staff_cannot_moderate(self):
        self.login()
        for name, pk, data in (('account_manage', self.other.pk, {'role': 'nanny'}), ('listing_moderate', self.hidden.pk, {'action': 'publish'})):
            self.assertEqual(self.client.post(reverse(name, args=[pk]), data).status_code, 302)
        staff = User.objects.create_user('staff-no-permissions', is_staff=True)
        self.login(staff)
        self.assertEqual(self.client.post(reverse('account_manage', args=[self.other.pk]), {'role': 'nanny'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('listing_moderate', args=[self.hidden.pk]), {'action': 'publish'}).status_code, 403)

    def test_new_post_actions_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertEqual(client.post(reverse('favorite_toggle', args=[self.listing.pk])).status_code, 403)
        self.assertEqual(client.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data()).status_code, 403)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse('listing_moderate', args=[self.hidden.pk]), {'action': 'publish'}).status_code, 403)

    def test_full_customer_nanny_and_admin_booking_review_workflow(self):
        customer, nanny, admin = Client(), Client(), Client()
        customer.force_login(self.customer)
        nanny.force_login(self.nanny_user)
        admin.force_login(self.admin)
        self.assertRedirects(customer.post(reverse('booking_create', args=[self.listing.pk]), self.booking_data()), reverse('my_bookings'))
        booking = Booking.objects.get()
        self.assertRedirects(nanny.post(reverse('booking_action', args=[booking.pk]), {'action': 'accept'}), reverse('my_bookings'))
        self.assertRedirects(nanny.post(reverse('booking_action', args=[booking.pk]), {'action': 'complete'}), reverse('my_bookings'))
        self.assertRedirects(customer.post(reverse('review_create', args=[self.listing.pk]), {'rating': 5, 'text': 'Workflow completed review'}), reverse('nanny_detail', args=[self.listing.pk]))
        review = Review.objects.get()
        self.assertNotContains(self.client.get(reverse('services')), review.text)
        self.assertRedirects(admin.post(reverse('review_moderate', args=[review.pk]), {'action': 'approve'}), reverse('admin_dashboard'))
        self.assertContains(self.client.get(reverse('services')), review.text)

    def test_demo_seed_is_idempotent_labelled_and_does_not_create_users(self):
        user_count = User.objects.count()
        service = Service.objects.create(user=self.customer, name='Preserved local service', description='Preserved description')
        for _ in range(2):
            call_command('seed_demo_data', stdout=StringIO())
        self.assertEqual(NannyListing.objects.filter(is_demo=True).count(), 10)
        self.assertEqual(Review.objects.filter(is_demo=True).count(), 20)
        self.assertEqual(User.objects.count(), user_count)
        service.refresh_from_db()
        self.assertEqual(service.description, 'Preserved description')
        self.assertContains(self.client.get(reverse('about')), 'Fictional demo')
        self.assertContains(self.client.get(reverse('services')), 'Fictional demo review')
        demos = NannyListing.objects.filter(is_demo=True)
        for demo in demos:
            self.assertTrue(demo.bio)
            self.assertTrue(demo.is_published)
            self.assertEqual(demo.reviews.filter(is_demo=True).count(), 2)
        images = list((Path(__file__).parent / 'static/demo').glob('*.png'))
        self.assertEqual(len(images), 16)
        for image in images:
            with Image.open(image) as picture:
                picture.verify()


    def test_nanny_cannot_accept_overlapping_confirmed_bookings(self):
        self.booking(status=Booking.Status.ACCEPTED, time='10:00', hours=2)
        pending = self.booking(customer=self.other, time='11:00', hours=2)
        self.login(self.nanny_user)
        self.assertEqual(self.client.post(reverse('booking_action', args=[pending.pk]), {'action': 'accept'}).status_code, 400)
        pending.refresh_from_db()
        self.assertEqual(pending.status, Booking.Status.PENDING)

    def test_adjacent_bookings_can_be_accepted(self):
        self.booking(status=Booking.Status.ACCEPTED, time='10:00', hours=2)
        pending = self.booking(customer=self.other, time='12:00', hours=2)
        self.login(self.nanny_user)
        self.assertRedirects(self.client.post(reverse('booking_action', args=[pending.pk]), {'action': 'accept'}), reverse('my_bookings'))
        pending.refresh_from_db()
        self.assertEqual(pending.status, Booking.Status.ACCEPTED)

    def test_overnight_booking_overlap_is_rejected(self):
        self.booking(status=Booking.Status.ACCEPTED, time='23:00', hours=2)
        pending = self.booking(customer=self.other, date=timezone.localdate() + timedelta(days=1), time='00:30', hours=1)
        self.login(self.nanny_user)
        self.assertEqual(self.client.post(reverse('booking_action', args=[pending.pk]), {'action': 'accept'}).status_code, 400)
