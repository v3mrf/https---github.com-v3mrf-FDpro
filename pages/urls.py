
from django.urls import path
from . import views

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
