import secrets
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from django import forms
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.staticfiles import finders
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from .forms import RegisterForm, ServiceForm
from .models import ContactMessage, Service, ServiceDetail, UserProfile

User = get_user_model()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AuthenticationTests(TestCase):
    def setUp(self):
        self.password = secrets.token_urlsafe(24)
        self.user = User.objects.create_user('existing-user', password=self.password)

    def registration_data(self, username='new-user'):
        return {
            'username': username,
            'email': username + '@example.com',
            'role': UserProfile.Role.CUSTOMER,
            'first_name': 'New',
            'last_name': 'User',
            'password1': self.password,
            'password2': self.password,
        }

    def test_registration_uses_user_creation_form(self):
        self.assertTrue(issubclass(RegisterForm, UserCreationForm))

    def test_registration_creates_normal_user_and_logs_in(self):
        response = self.client.post(reverse('register'), self.registration_data())
        self.assertRedirects(response, reverse('service_list'))
        user = User.objects.get(username='new-user')
        self.assertTrue(user.check_password(self.password))
        self.assertNotEqual(user.password, self.password)
        self.assertEqual(user.email, 'new-user@example.com')
        self.assertEqual(user.first_name, 'New')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(int(self.client.session[SESSION_KEY]), user.pk)

    def test_registration_rejects_duplicate_username(self):
        response = self.client.post(reverse('register'), self.registration_data('existing-user'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('username', response.context['form'].errors)
        self.assertEqual(User.objects.count(), 1)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_registration_rejects_mismatched_passwords(self):
        data = self.registration_data()
        data['password2'] = secrets.token_urlsafe(24)
        response = self.client.post(reverse('register'), data)
        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='new-user').exists())

    def test_registration_rejects_weak_password(self):
        data = self.registration_data()
        data['password1'] = data['password2'] = '123'
        response = self.client.post(reverse('register'), data)
        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='new-user').exists())

    def test_login_accepts_valid_credentials(self):
        response = self.client.post(reverse('login'), {'username': self.user.username, 'password': self.password})
        self.assertRedirects(response, reverse('service_list'))
        self.assertEqual(int(self.client.session[SESSION_KEY]), self.user.pk)

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(reverse('login'), {'username': self.user.username, 'password': secrets.token_urlsafe(24)})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_returns_to_requested_service_page(self):
        destination = reverse('add_service')
        response = self.client.get(reverse('login'), {'next': destination})
        self.assertContains(response, 'name="next" value="' + destination + '"')
        response = self.client.post(reverse('login'), {
            'username': self.user.username, 'password': self.password, 'next': destination,
        })
        self.assertRedirects(response, destination)

    def test_login_does_not_redirect_to_external_site(self):
        response = self.client.post(reverse('login'), {
            'username': self.user.username, 'password': self.password,
            'next': 'https://example.org/untrusted',
        })
        self.assertRedirects(response, reverse('service_list'))

    def test_logged_in_user_skips_login_and_registration(self):
        self.client.force_login(self.user)
        for name in ('login', 'register'):
            with self.subTest(name=name):
                self.assertRedirects(self.client.get(reverse(name)), reverse('service_list'))

    def test_logout_requires_post_and_clears_session(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertIn(SESSION_KEY, self.client.session)
        self.assertRedirects(self.client.post(reverse('logout')), reverse('home'))
        self.assertNotIn(SESSION_KEY, self.client.session)
        response = self.client.get(reverse('service_list'))
        self.assertEqual(response.status_code, 302)

    def test_navigation_changes_after_login(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'href="' + reverse('login') + '"')
        self.assertContains(response, 'href="' + reverse('register') + '"')
        self.client.force_login(self.user)
        response = self.client.get(reverse('home'))
        self.assertContains(response, self.user.username)
        self.assertContains(response, 'action="' + reverse('logout') + '"')
        self.assertNotContains(response, 'href="' + reverse('login') + '"')
        self.assertNotContains(response, 'href="' + reverse('register') + '"')

    def test_authentication_forms_enforce_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse('register'), self.registration_data()).status_code, 403)
        self.assertEqual(client.post(reverse('login'), {}).status_code, 403)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('logout')).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ServiceCRUDTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', password=secrets.token_urlsafe(24))
        cls.other = User.objects.create_user('other', password=secrets.token_urlsafe(24))
        cls.service = Service.objects.create(user=cls.owner, name='Owner service', description='Owner description')
        cls.other_service = Service.objects.create(user=cls.other, name='Other service', description='Private other description')
        cls.legacy_service = Service.objects.create(name='Legacy unowned service', description='Legacy description')
        cls.detail = ServiceDetail.objects.create(service=cls.service, title='Stored detail', description='Stored detail description')

    def setUp(self):
        self.client.force_login(self.owner)

    def test_service_form_is_model_form_without_owner_field(self):
        self.assertTrue(issubclass(ServiceForm, forms.ModelForm))
        self.assertEqual(list(ServiceForm().fields), ['name', 'description'])

    def test_all_service_routes_require_login(self):
        self.client.logout()
        routes = [reverse('service_list'), reverse('add_service')]
        routes += [reverse(name, args=[self.service.pk]) for name in ('service_detail', 'service_update', 'service_delete')]
        for path in routes:
            for method in ('get', 'post'):
                with self.subTest(path=path, method=method):
                    response = getattr(self.client, method)(path)
                    self.assertRedirects(response, reverse('login') + '?next=' + path, fetch_redirect_response=False)

    def test_list_contains_only_current_users_services(self):
        response = self.client.get(reverse('service_list'))
        self.assertQuerySetEqual(response.context['services'], [self.service])
        self.assertContains(response, self.service.name)
        self.assertNotContains(response, self.other_service.name)
        self.assertNotContains(response, self.legacy_service.name)

    def test_list_displays_description_once_and_named_links(self):
        response = self.client.get(reverse('service_list'))
        self.assertContains(response, self.service.description, count=1)
        self.assertContains(response, '<h3>Description</h3>', html=True)
        self.assertNotContains(response, 'Service Details')
        self.assertNotContains(response, 'No details available.')
        self.assertNotContains(response, self.detail.description)
        for name in ('service_detail', 'service_update', 'service_delete'):
            self.assertContains(response, 'href="' + reverse(name, args=[self.service.pk]) + '"')
        self.assertContains(response, 'href="' + reverse('add_service') + '"')

    def test_detail_displays_description_without_removing_stored_details(self):
        response = self.client.get(reverse('service_detail', args=[self.service.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.description, count=1)
        self.assertNotContains(response, 'Service Details')
        self.assertNotContains(response, 'No details available.')
        self.assertNotContains(response, self.detail.description)
        self.assertTrue(ServiceDetail.objects.filter(pk=self.detail.pk).exists())

    def test_description_preserves_newlines_and_escapes_html(self):
        self.service.description = 'First line\n<script>alert(1)</script>'
        self.service.save()
        for name, args in (('service_list', []), ('service_detail', [self.service.pk])):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertContains(response, 'First line<br>&lt;script&gt;alert(1)&lt;/script&gt;', html=True)
                self.assertNotContains(response, '<script>alert(1)</script>')

    def test_create_and_update_share_template_and_instance(self):
        create = self.client.get(reverse('add_service'))
        update = self.client.get(reverse('service_update', args=[self.service.pk]))
        for response in (create, update):
            self.assertTemplateUsed(response, 'add_service.html')
        self.assertIsNone(create.context['form'].instance.pk)
        self.assertEqual(update.context['form'].instance.pk, self.service.pk)
        self.assertEqual(update.context['form'].initial['name'], self.service.name)
        self.assertContains(create, 'action="' + reverse('add_service') + '"')
        self.assertContains(update, 'action="' + reverse('service_update', args=[self.service.pk]) + '"')

    def test_create_assigns_current_user_and_ignores_forged_owner(self):
        response = self.client.post(reverse('add_service'), {
            'name': 'Created service', 'description': 'Created description', 'user': self.other.pk,
        })
        self.assertRedirects(response, reverse('service_list'))
        created = Service.objects.get(name='Created service')
        self.assertEqual(created.user, self.owner)
        self.assertFalse(self.owner.is_staff)

    def test_invalid_create_shows_errors_without_saving(self):
        before = Service.objects.count()
        response = self.client.post(reverse('add_service'), {'name': '', 'description': ''})
        self.assertEqual(response.status_code, 200)
        self.assertIn('name', response.context['form'].errors)
        self.assertIn('description', response.context['form'].errors)
        self.assertEqual(Service.objects.count(), before)

    def test_update_changes_same_record_and_preserves_owner_and_details(self):
        before = Service.objects.count()
        response = self.client.post(reverse('service_update', args=[self.service.pk]), {
            'name': 'Updated service', 'description': 'Updated description', 'user': self.other.pk,
        })
        self.assertRedirects(response, reverse('service_list'))
        self.service.refresh_from_db()
        self.assertEqual(self.service.name, 'Updated service')
        self.assertEqual(self.service.description, 'Updated description')
        self.assertEqual(self.service.user, self.owner)
        self.assertEqual(Service.objects.count(), before)
        self.assertTrue(ServiceDetail.objects.filter(pk=self.detail.pk).exists())

    def test_invalid_update_preserves_existing_record(self):
        response = self.client.post(reverse('service_update', args=[self.service.pk]), {'name': '', 'description': ''})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.service.refresh_from_db()
        self.assertEqual(self.service.name, 'Owner service')

    def test_delete_get_only_displays_confirmation(self):
        response = self.client.get(reverse('service_delete', args=[self.service.pk]))
        self.assertTemplateUsed(response, 'service_confirm_delete.html')
        self.assertContains(response, self.service.name)
        self.assertContains(response, 'action="' + reverse('service_delete', args=[self.service.pk]) + '"')
        self.assertContains(response, 'href="' + reverse('service_detail', args=[self.service.pk]) + '"')
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())

    def test_delete_post_removes_only_selected_service(self):
        response = self.client.post(reverse('service_delete', args=[self.service.pk]))
        self.assertRedirects(response, reverse('service_list'))
        self.assertFalse(Service.objects.filter(pk=self.service.pk).exists())
        self.assertTrue(Service.objects.filter(pk=self.other_service.pk).exists())
        self.assertTrue(Service.objects.filter(pk=self.legacy_service.pk).exists())

    def test_other_users_direct_get_and_post_requests_return_404(self):
        for name in ('service_detail', 'service_update', 'service_delete'):
            for method in ('get', 'post'):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(reverse(name, args=[self.other_service.pk]), {
                        'name': 'Unauthorized edit', 'description': 'Unauthorized description',
                    })
                    self.assertEqual(response.status_code, 404)
        self.other_service.refresh_from_db()
        self.assertEqual(self.other_service.name, 'Other service')
        self.assertEqual(self.other_service.user, self.other)

    def test_missing_and_unowned_services_return_404(self):
        for pk in (999999, self.legacy_service.pk):
            for name in ('service_detail', 'service_update', 'service_delete'):
                with self.subTest(pk=pk, name=name):
                    self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 404)

    def test_user_without_services_sees_empty_state(self):
        user = User.objects.create_user('empty-user')
        self.client.force_login(user)
        response = self.client.get(reverse('service_list'))
        self.assertContains(response, 'No Services Yet')
        self.assertContains(response, 'Create Your First Service')
        self.assertNotContains(response, self.service.name)

    def test_service_write_operations_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for name, args in (('add_service', []), ('service_update', [self.service.pk]), ('service_delete', [self.service.pk])):
            with self.subTest(name=name):
                self.assertEqual(client.post(reverse(name, args=args), {}).status_code, 403)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TwoUserWorkflowTests(TestCase):
    def test_two_registered_accounts_can_only_manage_their_own_services(self):
        clients = [Client(), Client()]
        records = []
        for index, client in enumerate(clients):
            username = 'workflow-user-' + str(index)
            password = secrets.token_urlsafe(24)
            response = client.post(reverse('register'), {
                'username': username, 'email': username + '@example.com',
                'role': UserProfile.Role.CUSTOMER,
                'password1': password, 'password2': password,
            })
            self.assertRedirects(response, reverse('service_list'))
            user = User.objects.get(username=username)
            self.assertFalse(user.is_staff)
            self.assertRedirects(client.post(reverse('logout')), reverse('home'))
            self.assertRedirects(client.post(reverse('login'), {'username': username, 'password': password}), reverse('service_list'))
            self.assertRedirects(client.post(reverse('add_service'), {
                'name': 'Workflow service ' + str(index), 'description': 'Personal description ' + str(index),
            }), reverse('service_list'))
            records.append(Service.objects.get(user=user))
        for index, client in enumerate(clients):
            own, other = records[index], records[1 - index]
            listing = client.get(reverse('service_list'))
            self.assertContains(listing, own.name)
            self.assertNotContains(listing, other.name)
            self.assertEqual(client.get(reverse('service_detail', args=[own.pk])).status_code, 200)
            for name in ('service_detail', 'service_update', 'service_delete'):
                for method in ('get', 'post'):
                    self.assertEqual(getattr(client, method)(reverse(name, args=[other.pk]), {
                        'name': 'Forbidden', 'description': 'Forbidden',
                    }).status_code, 404)
            self.assertRedirects(client.post(reverse('service_update', args=[own.pk]), {
                'name': 'Updated own service ' + str(index), 'description': 'Updated own description',
            }), reverse('service_list'))
            own.refresh_from_db()
            self.assertEqual(own.name, 'Updated own service ' + str(index))
        for client, own in zip(clients, records):
            self.assertEqual(client.get(reverse('service_delete', args=[own.pk])).status_code, 200)
            self.assertRedirects(client.post(reverse('service_delete', args=[own.pk])), reverse('service_list'))
        self.assertEqual(Service.objects.count(), 0)
        self.assertEqual(User.objects.count(), 2)


class ExistingWebsiteTests(TestCase):
    def test_public_pages_and_auth_forms_still_render(self):
        for name in ('home', 'about', 'services', 'contact', 'login', 'register'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_contact_form_still_saves_messages(self):
        response = self.client.post(reverse('contact'), {
            'name': 'Visitor', 'email': 'visitor@example.com', 'message': 'A childcare enquiry',
        })
        self.assertRedirects(response, reverse('contact'))
        self.assertTrue(ContactMessage.objects.filter(name='Visitor', message='A childcare enquiry').exists())

    def test_original_styles_and_images_are_available(self):
        for asset in ('style.css', 'nanny.gif', 'um-ahmed.png', 'um-khaled.png', 'um-abdullah.png'):
            with self.subTest(asset=asset):
                self.assertIsNotNone(finders.find(asset))

    def test_private_project_files_are_not_static_assets(self):
        for name in ('db.sqlite3', '.django-secret-key', 'nannins/settings.py', '.local-backups/before-crud-inventory.json'):
            with self.subTest(name=name):
                self.assertIsNone(finders.find(name))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccountRoleTests(TestCase):
    def registration_data(self, role=UserProfile.Role.CUSTOMER, username='role-user'):
        password = secrets.token_urlsafe(24)
        return {
            'username': username, 'email': username + '@example.com',
            'role': role, 'password1': password, 'password2': password,
        }

    def test_public_registration_offers_only_customer_and_nanny(self):
        response = self.client.get(reverse('register'))
        self.assertContains(response, 'name="role"')
        self.assertEqual(list(response.context['form'].fields['role'].choices), list(UserProfile.Role.choices))
        self.assertContains(response, 'value="customer"')
        self.assertContains(response, 'value="nanny"')
        self.assertNotContains(response, 'value="admin"')

    def test_customer_and_nanny_registration_store_the_selected_role(self):
        for role, label in UserProfile.Role.choices:
            with self.subTest(role=role):
                client = Client()
                response = client.post(reverse('register'), self.registration_data(role, 'new-' + role))
                self.assertRedirects(response, reverse('service_list'))
                user = User.objects.get(username='new-' + role)
                self.assertEqual(user.profile.role, role)
                self.assertEqual(user.profile.account_type_label, label)
                self.assertFalse(user.is_staff)
                self.assertFalse(user.is_superuser)
                self.assertContains(client.get(reverse('home')), label)

    def test_public_registration_rejects_admin_or_unknown_role(self):
        for role in ('admin', 'superuser', 'invalid', ''):
            with self.subTest(role=role):
                response = self.client.post(reverse('register'), self.registration_data(role))
                self.assertEqual(response.status_code, 200)
                self.assertIn('role', response.context['form'].errors)
                self.assertFalse(User.objects.filter(username='role-user').exists())

    def test_public_registration_ignores_forged_privilege_fields(self):
        data = self.registration_data(UserProfile.Role.NANNY)
        data.update({'is_staff': 'on', 'is_superuser': 'on', 'user_permissions': '1', 'groups': '1'})
        response = self.client.post(reverse('register'), data)
        self.assertRedirects(response, reverse('service_list'))
        user = User.objects.get(username='role-user')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.user_permissions.exists())
        self.assertFalse(user.groups.exists())
        self.assertEqual(user.profile.role, UserProfile.Role.NANNY)

    def test_profile_created_for_users_created_outside_registration(self):
        user = User.objects.create_user('created-directly')
        self.assertEqual(user.profile.role, UserProfile.Role.CUSTOMER)
        user.first_name = 'Changed'
        user.save()
        self.assertEqual(UserProfile.objects.filter(user=user).count(), 1)

    def test_form_deferred_save_keeps_selected_role(self):
        form = RegisterForm(self.registration_data(UserProfile.Role.NANNY))
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save(commit=False)
        self.assertIsNone(user.pk)
        self.assertFalse(User.objects.filter(username='role-user').exists())
        user.save()
        form.save_m2m()
        user.refresh_from_db()
        self.assertEqual(user.profile.role, UserProfile.Role.NANNY)

    def test_admin_role_follows_django_permissions(self):
        user = User.objects.create_user('staff-user', is_staff=True)
        self.assertEqual(user.profile.account_type_label, 'Admin')
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('home')), 'Admin Dashboard')
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        user.is_staff = False
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.profile.account_type_label, 'Customer')
        self.assertNotContains(self.client.get(reverse('home')), 'Admin Dashboard')

    def test_customer_and_nanny_cannot_access_admin_pages(self):
        for role in UserProfile.Role.values:
            user = User.objects.create_user('denied-' + role)
            user.profile.role = role
            user.profile.save()
            self.client.force_login(user)
            for name in ('admin:index', 'admin:auth_user_changelist'):
                with self.subTest(role=role, name=name):
                    response = self.client.get(reverse(name))
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response.url.startswith(reverse('admin:login')))
            self.assertNotContains(self.client.get(reverse('home')), 'Admin Dashboard')

    def test_both_roles_login_using_existing_login_page(self):
        for role in UserProfile.Role.values:
            data = self.registration_data(role, 'login-' + role)
            self.assertRedirects(self.client.post(reverse('register'), data), reverse('service_list'))
            self.client.post(reverse('logout'))
            response = self.client.post(reverse('login'), {'username': data['username'], 'password': data['password1']})
            self.assertRedirects(response, reverse('service_list'))
            self.assertContains(self.client.get(reverse('home')), UserProfile.Role(role).label)
            self.client.post(reverse('logout'))

    def test_nanny_and_customer_services_stay_private(self):
        clients, records = [], []
        for role in UserProfile.Role.values:
            client = Client()
            self.assertRedirects(client.post(reverse('register'), self.registration_data(role, 'private-' + role)), reverse('service_list'))
            self.assertRedirects(client.post(reverse('add_service'), {'name': role + ' service', 'description': role + ' description'}), reverse('service_list'))
            records.append(Service.objects.get(user__username='private-' + role))
            clients.append(client)
        for index, client in enumerate(clients):
            own, other = records[index], records[1 - index]
            self.assertContains(client.get(reverse('service_list')), own.name)
            self.assertNotContains(client.get(reverse('service_list')), other.name)
            for route in ('service_detail', 'service_update', 'service_delete'):
                for method in ('get', 'post'):
                    with self.subTest(role=own.user.profile.role, route=route, method=method):
                        self.assertEqual(getattr(client, method)(reverse(route, args=[other.pk]), {'name': 'Forbidden', 'description': 'Forbidden'}).status_code, 404)
        self.assertEqual(Service.objects.count(), 2)

    def test_superuser_can_manage_accounts_and_profile_types(self):
        admin = User.objects.create_superuser('role-admin', 'admin@example.com', secrets.token_urlsafe(24))
        target = User.objects.create_user('managed-user')
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('admin:auth_user_changelist')), 'managed-user')
        url = reverse('admin:auth_user_change', args=[target.pk])
        self.assertContains(self.client.get(url), 'name="profile-0-role"')
        response = self.client.post(url, {
            'username': target.username, 'is_active': 'on',
            'date_joined_0': target.date_joined.strftime('%Y-%m-%d'),
            'date_joined_1': target.date_joined.strftime('%H:%M:%S'),
            'profile-TOTAL_FORMS': '1', 'profile-INITIAL_FORMS': '1',
            'profile-MIN_NUM_FORMS': '1', 'profile-MAX_NUM_FORMS': '1',
            'profile-0-id': target.profile.pk, 'profile-0-user': target.pk,
            'profile-0-role': UserProfile.Role.NANNY, '_save': 'Save',
        })
        self.assertEqual(response.status_code, 302)
        target.refresh_from_db()
        self.assertEqual(target.profile.role, UserProfile.Role.NANNY)
        self.assertFalse(target.is_staff)
        self.assertFalse(target.is_superuser)

    def test_admin_user_creation_does_not_duplicate_profile(self):
        admin = User.objects.create_superuser('creating-admin', 'admin@example.com', secrets.token_urlsafe(24))
        self.client.force_login(admin)
        password = secrets.token_urlsafe(24)
        response = self.client.post(reverse('admin:auth_user_add'), {
            'username': 'admin-created-user', 'password1': password,
            'password2': password, 'usable_password': 'true', '_save': 'Save',
        })
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='admin-created-user')
        self.assertEqual(UserProfile.objects.filter(user=user).count(), 1)
        self.assertEqual(user.profile.role, UserProfile.Role.CUSTOMER)

    def test_inactive_nanny_cannot_login(self):
        password = secrets.token_urlsafe(24)
        user = User.objects.create_user('inactive-nanny', password=password, is_active=False)
        user.profile.role = UserProfile.Role.NANNY
        user.profile.save()
        response = self.client.post(reverse('login'), {'username': user.username, 'password': password})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertNotIn(SESSION_KEY, self.client.session)


class ExistingAccountRoleMigrationTests(TransactionTestCase):
    def test_existing_accounts_and_records_survive_role_migration(self):
        before = [('pages', '0004_contactmessage')]
        after = [('pages', '0008_marketplace')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            old_apps = executor.loader.project_state(before).apps
            OldUser = old_apps.get_model('auth', 'User')
            OldService = old_apps.get_model('pages', 'Service')
            OldDetail = old_apps.get_model('pages', 'ServiceDetail')
            customer = OldUser.objects.create(username='legacy-customer', password='!')
            admin = OldUser.objects.create(username='legacy-admin', password='!', is_staff=True, is_superuser=True)
            service = OldService.objects.create(user_id=customer.pk, name='Legacy service', description='Preserved description')
            detail = OldDetail.objects.create(service_id=service.pk, title='Legacy detail', description='Preserved detail')
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            new_apps = executor.loader.project_state(after).apps
            Profile = new_apps.get_model('pages', 'UserProfile')
            NewUser = new_apps.get_model('auth', 'User')
            self.assertEqual(Profile.objects.get(user_id=customer.pk).role, 'customer')
            self.assertEqual(Profile.objects.get(user_id=admin.pk).role, 'customer')
            self.assertTrue(NewUser.objects.get(pk=admin.pk).is_superuser)
            self.assertTrue(NewUser.objects.get(pk=admin.pk).is_staff)
            self.assertEqual(NewUser.objects.get(pk=customer.pk).password, '!')
            self.assertEqual(new_apps.get_model('pages', 'Service').objects.get(pk=service.pk).description, 'Preserved description')
            self.assertTrue(new_apps.get_model('pages', 'ServiceDetail').objects.filter(pk=detail.pk).exists())
        finally:
            MigrationExecutor(connection).migrate(after)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ProfilePhotoTests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=self.media.name))
        self.user = User.objects.create_user('photo-user', password=secrets.token_urlsafe(24))
        self.other = User.objects.create_user('other-photo-user')
        self.client.force_login(self.user)

    def photo(self, filename='photo.png', size=(40, 60), image_format='PNG', extra=b''):
        output = BytesIO()
        Image.new('RGB', size, '#5b4bc4').save(output, format=image_format)
        return SimpleUploadedFile(filename, output.getvalue() + extra, content_type='image/' + image_format.lower())

    def upload(self):
        response = self.client.post(reverse('profile'), {'avatar': self.photo()})
        self.assertRedirects(response, reverse('profile'))
        self.user.profile.refresh_from_db()
        return self.user.profile.avatar

    def test_profile_requires_login(self):
        self.client.logout()
        for method in ('get', 'post'):
            response = getattr(self.client, method)(reverse('profile'))
            self.assertRedirects(response, reverse('login') + '?next=' + reverse('profile'), fetch_redirect_response=False)

    def test_profile_page_offers_multipart_photo_form(self):
        response = self.client.get(reverse('profile'))
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="avatar"')
        self.assertContains(response, self.user.username)
        self.assertContains(response, 'Customer')
        self.assertContains(response, 'Save Photo')

    def test_uploaded_image_is_resized_and_reencoded(self):
        payload = b'<script>untrusted upload trailer</script>'
        response = self.client.post(reverse('profile'), {'avatar': self.photo(size=(600, 900), extra=payload)})
        self.assertRedirects(response, reverse('profile'))
        self.user.profile.refresh_from_db()
        avatar = self.user.profile.avatar
        self.assertTrue(avatar.name.startswith('avatars/'))
        self.assertTrue(avatar.name.endswith('.jpg'))
        with avatar.open('rb') as handle:
            stored = handle.read()
        self.assertNotIn(payload, stored)
        with Image.open(BytesIO(stored)) as image:
            self.assertEqual(image.format, 'JPEG')
            self.assertEqual(image.mode, 'RGB')
            self.assertLessEqual(max(image.size), 512)
        self.assertContains(self.client.get(reverse('home')), avatar.url)
        self.assertContains(self.client.get(reverse('profile')), avatar.url)

    def test_replace_photo_deletes_previous_file_after_commit(self):
        first = self.upload()
        first_name = first.name
        storage = first.storage
        with self.captureOnCommitCallbacks(execute=True):
            second = self.upload()
        self.assertNotEqual(first_name, second.name)
        self.assertFalse(storage.exists(first_name))
        self.assertTrue(storage.exists(second.name))

    def test_user_can_remove_photo(self):
        first = self.upload()
        old_name, storage = first.name, first.storage
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('profile'), {'avatar-clear': 'on'})
        self.assertRedirects(response, reverse('profile'))
        self.user.profile.refresh_from_db()
        self.assertFalse(self.user.profile.avatar)
        self.assertFalse(storage.exists(old_name))

    def test_saving_without_upload_keeps_current_photo(self):
        first = self.upload()
        response = self.client.post(reverse('profile'), {})
        self.assertRedirects(response, reverse('profile'))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.avatar.name, first.name)
        self.assertTrue(first.storage.exists(first.name))

    def test_invalid_file_preserves_current_photo(self):
        first = self.upload()
        response = self.client.post(reverse('profile'), {
            'avatar': SimpleUploadedFile('fake.jpg', b'not an image', content_type='image/jpeg'),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('avatar', response.context['form'].errors)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.avatar.name, first.name)
        self.assertTrue(first.storage.exists(first.name))

    def test_oversized_image_is_rejected(self):
        response = self.client.post(reverse('profile'), {'avatar': self.photo(extra=b'x' * (5 * 1024 * 1024))})
        self.assertEqual(response.status_code, 200)
        self.assertIn('avatar', response.context['form'].errors)
        self.assertFalse(list(Path(self.media.name).rglob('*.jpg')))

    def test_unsupported_image_format_is_rejected(self):
        response = self.client.post(reverse('profile'), {'avatar': self.photo(filename='image.gif', image_format='GIF')})
        self.assertEqual(response.status_code, 200)
        self.assertIn('avatar', response.context['form'].errors)

    def test_excessive_dimensions_are_rejected(self):
        response = self.client.post(reverse('profile'), {'avatar': self.photo(size=(4097, 1))})
        self.assertEqual(response.status_code, 200)
        self.assertIn('avatar', response.context['form'].errors)

    def test_upload_cannot_target_another_account_or_change_privileges(self):
        response = self.client.post(reverse('profile'), {
            'avatar': self.photo(), 'user': self.other.pk, 'user_id': self.other.pk,
            'role': 'admin', 'is_staff': 'on', 'is_superuser': 'on',
        })
        self.assertRedirects(response, reverse('profile'))
        self.user.refresh_from_db()
        self.other.refresh_from_db()
        self.assertTrue(self.user.profile.avatar)
        self.assertFalse(self.other.profile.avatar)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertEqual(self.user.profile.role, UserProfile.Role.CUSTOMER)

    def test_photo_upload_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('profile'), {'avatar': self.photo()}).status_code, 403)
        self.user.profile.refresh_from_db()
        self.assertFalse(self.user.profile.avatar)

    def test_every_account_type_can_manage_its_photo(self):
        for kind in ('customer', 'nanny', 'admin'):
            with self.subTest(kind=kind):
                user = User.objects.create_user('photo-' + kind, is_staff=(kind == 'admin'), is_superuser=(kind == 'admin'))
                if kind == 'nanny':
                    user.profile.role = UserProfile.Role.NANNY
                    user.profile.save()
                client = Client()
                client.force_login(user)
                self.assertRedirects(client.post(reverse('profile'), {'avatar': self.photo()}), reverse('profile'))
                user.profile.refresh_from_db()
                self.assertTrue(user.profile.avatar)

    def test_storage_uses_random_names_instead_of_uploaded_path(self):
        response = self.client.post(reverse('profile'), {'avatar': self.photo(filename='../../untrusted.png')})
        self.assertRedirects(response, reverse('profile'))
        self.user.profile.refresh_from_db()
        self.assertRegex(self.user.profile.avatar.name, r'^avatars/[a-f0-9]{32}\.jpg$')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InSiteAdministratorTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('dashboard-customer')
        self.nanny = User.objects.create_user('dashboard-nanny')
        self.nanny.profile.role = UserProfile.Role.NANNY
        self.nanny.profile.save()
        self.admin = User.objects.create_superuser('dashboard-admin', 'admin@example.com', secrets.token_urlsafe(24))
        self.service = Service.objects.create(user=self.nanny, name='Nanny private service', description='Admin overview')

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('login')))

    def test_customer_and_nanny_cannot_access_dashboard(self):
        for user in (self.customer, self.nanny):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 302)

    def test_staff_without_model_permissions_cannot_read_dashboard(self):
        user = User.objects.create_user('restricted-staff', is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 403)

    def test_administrator_sees_accounts_services_and_management_links(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin_dashboard.html')
        self.assertContains(response, 'Nannies')
        self.assertContains(response, self.customer.username)
        self.assertContains(response, self.nanny.username)
        self.assertContains(response, self.service.name)
        self.assertEqual(response.context['account_count'], 3)
        self.assertEqual(response.context['nanny_count'], 1)
        self.assertEqual(response.context['service_count'], 1)
        self.assertContains(response, reverse('admin:auth_user_change', args=[self.customer.pk]))
        self.assertContains(response, reverse('admin:pages_service_change', args=[self.service.pk]))
        self.assertContains(self.client.get(reverse('home')), 'href="' + reverse('admin_dashboard') + '"')

    def test_normal_service_pages_keep_ownership_checks_for_admin(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse('service_list')), self.service.name)
        for name in ('service_detail', 'service_update', 'service_delete'):
            self.assertEqual(self.client.get(reverse(name, args=[self.service.pk])).status_code, 404)

    def test_registering_a_particular_username_does_not_grant_admin(self):
        user = User.objects.create_user('v3mrf')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)


class SmartServiceValueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('smart-admin', is_staff=True)
        cls.other = User.objects.create_user('smart-other')
        Service.objects.bulk_create([
            Service(user=cls.other, name=f'Other service {i}', description='Other user data')
            for i in range(7)
        ])

    def test_admin_count_messages_and_colors_use_only_own_services(self):
        self.client.force_login(self.admin)
        cases = [
            (0, 'No services added yet.', 'red'),
            (1, 'Add more services.', 'orange'),
            (4, 'Add more services.', 'orange'),
            (5, 'Great! You have enough services.', 'green'),
            (7, 'Great! You have enough services.', 'green'),
        ]
        for count, message, color in cases:
            with self.subTest(count=count):
                Service.objects.filter(user=self.admin).delete()
                Service.objects.bulk_create([
                    Service(user=self.admin, name=f'My service {i}', description='My data')
                    for i in range(count)
                ])
                response = self.client.get(reverse('service_list'))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['smart_value'], count)
                self.assertEqual(response.context['message'], message)
                self.assertEqual(response.context['message_color'], color)
                self.assertContains(response, 'My Total Services')
                self.assertContains(response, message)
                self.assertContains(response, f'smart-message-{color}')
                self.assertNotContains(response, 'Other service 0')

    def test_customer_and_nanny_do_not_receive_smart_card_or_values(self):
        self.client.force_login(self.other)
        for role in UserProfile.Role.values:
            with self.subTest(role=role):
                self.other.profile.role = role
                self.other.profile.save(update_fields=['role'])
                response = self.client.get(reverse('service_list'))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Other service 0')
                self.assertNotContains(response, 'My Total Services')
                for key in ('smart_value', 'message', 'message_color'):
                    self.assertNotIn(key, response.context)
