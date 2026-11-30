from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import NannySearchForm, NannyListingForm, BookingForm, ReviewForm, AccountManagementForm
from .models import NannyListing, Favorite, Booking, Review, UserProfile


def customer_only(user):
    if user.profile.role != UserProfile.Role.CUSTOMER or user.is_staff:
        raise PermissionDenied


def listings():
    return NannyListing.objects.select_related('user__profile').annotate(
        average_rating=Avg('reviews__rating', filter=Q(reviews__is_approved=True)),
        review_count=Count('reviews', filter=Q(reviews__is_approved=True)),
    )


def directory(request):
    form = NannySearchForm(request.GET)
    nannies = listings().filter(is_published=True).filter(Q(user__isnull=True) | Q(user__is_active=True))
    if form.is_valid():
        data = form.cleaned_data
        if data.get('q'):
            q = data['q']
            nannies = nannies.filter(Q(name__icontains=q) | Q(city__icontains=q) | Q(specialties__icontains=q))
        if data.get('max_rate') is not None:
            nannies = nannies.filter(hourly_rate__lte=data['max_rate'])
        if data.get('available'):
            nannies = nannies.filter(available=True)
        nannies = nannies.order_by({'rate': 'hourly_rate', 'experience': '-experience_years', 'rating': '-average_rating'}.get(data.get('sort'), 'name'), 'pk')
    saved = set(request.user.favorites.values_list('nanny_id', flat=True)) if request.user.is_authenticated else set()
    return render(request, 'nanies.html', {'nannies': nannies, 'search_form': form, 'saved_ids': saved})


def nanny_detail(request, pk):
    nanny = get_object_or_404(listings(), pk=pk)
    owner = request.user.is_authenticated and nanny.user_id == request.user.pk
    moderator = request.user.is_authenticated and request.user.is_staff and request.user.has_perm('pages.view_nannylisting')
    if (not nanny.is_published or (nanny.user_id and not nanny.user.is_active)) and not (owner or moderator):
        raise Http404
    approved_reviews = nanny.reviews.filter(is_approved=True).select_related('user__profile', 'nanny')
    is_saved = request.user.is_authenticated and Favorite.objects.filter(user=request.user, nanny=nanny).exists()
    can_review = request.user.is_authenticated and Booking.objects.filter(customer=request.user, nanny=nanny, status=Booking.Status.COMPLETED).exists()
    return render(request, 'nanny_detail.html', {'nanny': nanny, 'reviews': approved_reviews, 'is_saved': is_saved, 'can_review': can_review})


def reviews(request):
    items = Review.objects.filter(is_approved=True, nanny__is_published=True).filter(Q(nanny__user__isnull=True) | Q(nanny__user__is_active=True)).select_related('user__profile', 'nanny')
    return render(request, 'Reviews.html', {'reviews': items})


@login_required(login_url='login')
@require_POST
def favorite_toggle(request, pk):
    customer_only(request.user)
    nanny = get_object_or_404(NannyListing, pk=pk, is_published=True)
    favorite, created = Favorite.objects.get_or_create(user=request.user, nanny=nanny)
    if not created:
        favorite.delete()
    messages.success(request, 'Added to favorites.' if created else 'Removed from favorites.')
    return redirect('nanny_detail', pk=pk)


@login_required(login_url='login')
def favorites(request):
    customer_only(request.user)
    nannies = listings().filter(is_published=True, favorites__user=request.user).filter(Q(user__isnull=True) | Q(user__is_active=True))
    return render(request, 'favorites.html', {'nannies': nannies})


@login_required(login_url='login')
def nanny_edit(request):
    if request.user.profile.role != UserProfile.Role.NANNY:
        raise PermissionDenied
    nanny = NannyListing.objects.filter(user=request.user).first() or NannyListing(user=request.user)
    form = NannyListingForm(request.POST if request.method == 'POST' else None, instance=nanny)
    if request.method == 'POST' and form.is_valid():
        nanny = form.save(commit=False)
        nanny.user = request.user
        if set(form.changed_data) - {'available'}:
            nanny.is_published = False
        nanny.save()
        messages.success(request, 'Saved. Biography changes are reviewed by an administrator before publication.')
        return redirect('nanny_edit')
    return render(request, 'marketplace_form.html', {'form': form, 'heading': 'My Nanny CV & Availability', 'description': 'Set your biography, skills, languages, hourly rate and availability. Your profile photo is managed in My Profile.', 'nanny': nanny})


@login_required(login_url='login')
def booking_create(request, pk):
    customer_only(request.user)
    nanny = get_object_or_404(NannyListing.objects.select_related('user'), pk=pk, is_published=True, available=True)
    if nanny.user_id and not nanny.user.is_active:
        raise Http404
    form = BookingForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        booking = form.save(commit=False)
        booking.customer = request.user
        booking.nanny = nanny
        booking.save()
        messages.success(request, 'Booking request sent. It is pending confirmation; no payment has been made.')
        return redirect('my_bookings')
    return render(request, 'marketplace_form.html', {'form': form, 'heading': 'Request a Booking', 'description': nanny.name, 'nanny': nanny, 'booking_request': True})


@login_required(login_url='login')
def my_bookings(request):
    bookings = Booking.objects.filter(Q(customer=request.user) | Q(nanny__user=request.user)).select_related('customer', 'nanny')
    return render(request, 'bookings.html', {'bookings': bookings})


@login_required(login_url='login')
@require_POST
def booking_action(request, pk):
    action = request.POST.get('action')
    admin = request.user.is_staff and request.user.has_perm('pages.change_booking')
    with transaction.atomic():
        booking = get_object_or_404(Booking.objects.select_for_update().select_related('nanny'), pk=pk)
        customer = booking.customer_id == request.user.pk
        nanny = booking.nanny.user_id == request.user.pk and request.user.profile.role == UserProfile.Role.NANNY
        if not (admin or customer or nanny):
            raise Http404
        transitions = {
            'cancel': (Booking.Status.CANCELLED, {Booking.Status.PENDING, Booking.Status.ACCEPTED}, customer or admin),
            'accept': (Booking.Status.ACCEPTED, {Booking.Status.PENDING}, nanny or admin),
            'decline': (Booking.Status.DECLINED, {Booking.Status.PENDING}, nanny or admin),
            'complete': (Booking.Status.COMPLETED, {Booking.Status.ACCEPTED}, nanny or admin),
        }
        if action not in transitions:
            return HttpResponseBadRequest('Unknown booking action.')
        status, previous, allowed = transitions[action]
        if not allowed:
            raise PermissionDenied
        if booking.status not in previous:
            return HttpResponseBadRequest('This booking status can no longer be changed that way.')
        if action == 'accept':
            # Serialize confirmations for one provider, then reject overlap.
            NannyListing.objects.select_for_update().get(pk=booking.nanny_id)
            start = datetime.combine(booking.date, booking.time)
            end = start + timedelta(hours=booking.hours)
            conflicts = Booking.objects.filter(
                nanny=booking.nanny, status=Booking.Status.ACCEPTED,
                date__range=(booking.date - timedelta(days=1), booking.date + timedelta(days=1)),
            ).exclude(pk=booking.pk)
            for conflict in conflicts:
                other_start = datetime.combine(conflict.date, conflict.time)
                other_end = other_start + timedelta(hours=conflict.hours)
                if start < other_end and other_start < end:
                    return HttpResponseBadRequest('This nanny already has a confirmed booking during those hours.')
        if action == 'complete' and booking.date > timezone.localdate():
            return HttpResponseBadRequest('A future booking cannot be marked completed.')
        booking.status = status
        booking.save(update_fields=['status'])
    messages.success(request, 'Booking updated.')
    return redirect('admin_dashboard' if admin else 'my_bookings')


@login_required(login_url='login')
def review_create(request, pk):
    customer_only(request.user)
    nanny = get_object_or_404(NannyListing, pk=pk, is_published=True)
    if not Booking.objects.filter(customer=request.user, nanny=nanny, status=Booking.Status.COMPLETED).exists():
        raise PermissionDenied
    review = Review.objects.filter(user=request.user, nanny=nanny).first() or Review(user=request.user, nanny=nanny)
    form = ReviewForm(request.POST if request.method == 'POST' else None, instance=review)
    if request.method == 'POST' and form.is_valid():
        review = form.save(commit=False)
        review.user = request.user
        review.nanny = nanny
        review.author_name = request.user.get_full_name() or request.user.username
        review.is_approved = False
        review.is_demo = False
        review.save()
        messages.success(request, 'Your review has been submitted for moderation.')
        return redirect('nanny_detail', pk=pk)
    return render(request, 'marketplace_form.html', {'form': form, 'heading': 'Review Your Booking', 'description': nanny.name})


@staff_member_required(login_url='login')
@permission_required('auth.change_user', raise_exception=True)
def account_manage(request, pk):
    account = get_object_or_404(get_user_model().objects.select_related('profile'), pk=pk)
    if account.pk == request.user.pk or account.is_staff or account.is_superuser:
        raise PermissionDenied('Administrative accounts are protected. Use Django administration to manage administrative permissions.')
    form = AccountManagementForm(request.POST if request.method == 'POST' else None, initial={'role': account.profile.role, 'is_active': account.is_active})
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            account.is_active = form.cleaned_data['is_active']
            account.save(update_fields=['is_active'])
            account.profile.role = form.cleaned_data['role']
            account.profile.save(update_fields=['role'])
            if not account.is_active or account.profile.role != UserProfile.Role.NANNY:
                NannyListing.objects.filter(user=account).update(is_published=False)
        messages.success(request, 'Account updated.')
        return redirect('admin_dashboard')
    return render(request, 'marketplace_form.html', {'form': form, 'heading': 'Manage Account: ' + account.username, 'description': 'Change customer/nanny type or activate/deactivate the account. This form never grants administrator privileges.'})


@staff_member_required(login_url='login')
@permission_required('pages.change_nannylisting', raise_exception=True)
@require_POST
def listing_moderate(request, pk):
    nanny = get_object_or_404(NannyListing.objects.select_related('user__profile'), pk=pk)
    action = request.POST.get('action')
    if action not in ('publish', 'hide'):
        return HttpResponseBadRequest('Unknown publication action.')
    if action == 'publish' and nanny.user_id and (not nanny.user.is_active or nanny.user.profile.role != UserProfile.Role.NANNY):
        return HttpResponseBadRequest('Only an active nanny account can have a published profile.')
    nanny.is_published = action == 'publish'
    nanny.save(update_fields=['is_published'])
    messages.success(request, 'Nanny publication updated.')
    return redirect('admin_dashboard')


@staff_member_required(login_url='login')
@permission_required('pages.change_review', raise_exception=True)
@require_POST
def review_moderate(request, pk):
    review = get_object_or_404(Review, pk=pk)
    action = request.POST.get('action')
    if action not in ('approve', 'hide'):
        return HttpResponseBadRequest('Unknown moderation action.')
    review.is_approved = action == 'approve'
    review.save(update_fields=['is_approved'])
    messages.success(request, 'Review moderation updated.')
    return redirect('admin_dashboard')
