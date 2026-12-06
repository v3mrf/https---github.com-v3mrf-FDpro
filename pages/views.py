
from django.shortcuts import render, redirect, get_object_or_404
from django.db import transaction

from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Service, UserProfile, NannyListing, Booking, Review
from . import marketplace_views
from .forms import ServiceForm, RegisterForm, ProfilePhotoForm
from .forms import ContactForm

# HOME
def home(request):
    return render(request, 'index.html')


# OUR NANNIES
def about(request):
    return marketplace_views.directory(request)


# REVIEWS
def services(request):
    return marketplace_views.reviews(request)


# CONTACT US
def contact(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('contact')

    else:
        form = ContactForm()

    return render(request, 'Contact Us.html', {
        'form': form
    })


# LOGIN
def login_page(request):

    if request.user.is_authenticated:
        return redirect('service_list')

    next_url = request.POST.get('next', request.GET.get('next', ''))
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = ''

    if request.method == 'POST':

        form = AuthenticationForm(
            request,
            data=request.POST
        )

        if form.is_valid():

            login(request, form.get_user())

            return redirect(next_url or 'service_list')

    else:
        form = AuthenticationForm(request)

    return render(request, 'login.html', {
        'form': form,
        'next': next_url,
    })


# REGISTER
def register_page(request):

    if request.user.is_authenticated:
        return redirect('service_list')

    if request.method == 'POST':

        form = RegisterForm(request.POST)

        if form.is_valid():

            with transaction.atomic():
                user = form.save()

            login(request, user)

            return redirect('service_list')

    else:
        form = RegisterForm()

    return render(request, 'register.html', {
        'form': form
    })


# LOGOUT
@login_required(login_url='login')
@require_POST
def logout_page(request):

    logout(request)

    return redirect('home')


# LIST
@login_required(login_url='login')
def service_list(request):

    services = Service.objects.filter(
        user=request.user
    )

    context = {'services': services}

    if request.user.is_staff:
        smart_value = services.count()
        if smart_value == 0:
            message = 'No services added yet.'
            message_color = 'red'
        elif smart_value < 5:
            message = 'Add more services.'
            message_color = 'orange'
        else:
            message = 'Great! You have enough services.'
            message_color = 'green'
        context.update({
            'smart_value': smart_value,
            'message': message,
            'message_color': message_color,
        })

    return render(request, 'service_list.html', context)


# CREATE
@login_required(login_url='login')
def add_service(request):

    if request.method == 'POST':

        form = ServiceForm(request.POST)

        if form.is_valid():

            service = form.save(commit=False)

            service.user = request.user

            service.save()

            return redirect('service_list')

    else:
        form = ServiceForm()

    return render(request, 'add_service.html', {
        'form': form
    })


# DETAIL
@login_required(login_url='login')
def service_detail(request, pk):

    service = get_object_or_404(
        Service,
        pk=pk,
        user=request.user
    )

    return render(request, 'service_detail.html', {
        'service': service
    })


# UPDATE
@login_required(login_url='login')
def service_update(request, pk):

    service = get_object_or_404(
        Service,
        pk=pk,
        user=request.user
    )

    if request.method == 'POST':

        form = ServiceForm(
            request.POST,
            instance=service
        )

        if form.is_valid():

            form.save()

            return redirect('service_list')

    else:
        form = ServiceForm(instance=service)

    return render(request, 'add_service.html', {
        'form': form
    })


# DELETE
@login_required(login_url='login')
def service_delete(request, pk):

    service = get_object_or_404(
        Service,
        pk=pk,
        user=request.user
    )

    if request.method == 'POST':

        service.delete()

        return redirect('service_list')

    return render(request, 'service_confirm_delete.html', {
        'service': service
    })


@login_required(login_url='login')
def profile(request):
    account, _ = UserProfile.objects.get_or_create(user=request.user)
    old_name = account.avatar.name
    storage = account.avatar.storage
    if request.method == 'POST':
        form = ProfilePhotoForm(request.POST, request.FILES, instance=account)
        if form.is_valid():
            with transaction.atomic():
                account = form.save()
                if old_name and old_name != account.avatar.name:
                    transaction.on_commit(lambda: storage.delete(old_name))
            messages.success(request, 'Your profile photo has been updated.')
            return redirect('profile')
    else:
        form = ProfilePhotoForm(instance=account)
    return render(request, 'profile.html', {'form': form, 'account': account})


@staff_member_required(login_url='login')
@permission_required(('auth.view_user', 'pages.view_service'), raise_exception=True)
def admin_dashboard(request):
    accounts = get_user_model().objects.select_related('profile').order_by('username')
    all_services = Service.objects.select_related('user').order_by('-pk')
    return render(request, 'admin_dashboard.html', {
        'accounts': accounts,
        'all_services': all_services,
        'account_count': accounts.count(),
        'nanny_count': accounts.filter(profile__role=UserProfile.Role.NANNY).count(),
        'demo_nanny_count': NannyListing.objects.filter(is_demo=True).count() if request.user.has_perm('pages.view_nannylisting') else 0,
        'pending_booking_count': Booking.objects.filter(status=Booking.Status.PENDING).count() if request.user.has_perm('pages.view_booking') else 0,
        'pending_review_count': Review.objects.filter(is_approved=False).count() if request.user.has_perm('pages.view_review') else 0,
        'service_count': all_services.count(),
        'listings': NannyListing.objects.select_related('user').order_by('is_published', 'name') if request.user.has_perm('pages.view_nannylisting') else [],
        'review_queue': Review.objects.select_related('nanny').order_by('is_approved', '-created_at')[:100] if request.user.has_perm('pages.view_review') else [],
        'booking_queue': Booking.objects.select_related('customer', 'nanny').all()[:100] if request.user.has_perm('pages.view_booking') else [],
    })
