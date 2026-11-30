
from django.shortcuts import render, redirect, get_object_or_404
from django.db import transaction

from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Service
from .forms import ServiceForm, RegisterForm
from .forms import ContactForm

# HOME
def home(request):
    return render(request, 'index.html')


# OUR NANNIES
def about(request):
    return render(request, 'nanies.html')


# REVIEWS
def services(request):
    return render(request, 'Reviews.html')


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

    return render(request, 'service_list.html', {
        'services': services
    })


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
