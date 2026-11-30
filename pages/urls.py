
from django.urls import path
from . import views, marketplace_views as market

urlpatterns = [

    # MAIN PAGES
    path('', views.home, name='home'),

    path('about/', views.about, name='about'),

    path('services/', views.services, name='services'),

    path('contact/', views.contact, name='contact'),

    # USER AUTHENTICATION
    path('login/', views.login_page, name='login'),

    path('register/', views.register_page, name='register'),

    path('logout/', views.logout_page, name='logout'),

    path('account/', views.profile, name='profile'),

    path('dashboard/', views.admin_dashboard, name='admin_dashboard'),

    path('nannies/<int:pk>/', market.nanny_detail, name='nanny_detail'),
    path('nannies/<int:pk>/favorite/', market.favorite_toggle, name='favorite_toggle'),
    path('favorites/', market.favorites, name='favorites'),
    path('nanny/my-cv/', market.nanny_edit, name='nanny_edit'),
    path('nannies/<int:pk>/book/', market.booking_create, name='booking_create'),
    path('bookings/', market.my_bookings, name='my_bookings'),
    path('bookings/<int:pk>/action/', market.booking_action, name='booking_action'),
    path('nannies/<int:pk>/review/', market.review_create, name='review_create'),
    path('dashboard/accounts/<int:pk>/', market.account_manage, name='account_manage'),
    path('dashboard/nannies/<int:pk>/moderate/', market.listing_moderate, name='listing_moderate'),
    path('dashboard/reviews/<int:pk>/moderate/', market.review_moderate, name='review_moderate'),

    # LIST
    path('service-list/', views.service_list, name='service_list'),

    # CREATE
    path('add-service/', views.add_service, name='add_service'),

    # DETAIL
    path('service/<int:pk>/', views.service_detail, name='service_detail'),

    # UPDATE
    path('service/<int:pk>/update/', views.service_update, name='service_update'),

    # DELETE
    path('service/<int:pk>/delete/', views.service_delete, name='service_delete'),

]
