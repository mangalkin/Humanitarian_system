from django.urls import path
from . import views
from django.contrib import admin

urlpatterns = [
    # НОВИЙ МАРШРУТ ДЛЯ ГОЛОВНОЇ СТОРІНКИ (ЛЕНДІНГУ)
    path('', views.home_page, name='home'),
    
    # Змінюємо адресу дашборду з '' на 'dashboard/'
    path('dashboard/', views.coordinator_dashboard, name='dashboard'),
    path('login/', views.custom_login, name='login'),
    path('logout/', views.custom_logout, name='logout'),
    path('register/', views.register_user, name='register'),
    path('profile/', views.profile_view, name='profile'),
    path('request/<int:request_id>/', views.request_detail, name='request_detail'),
    path('applicant/', views.applicant_dashboard, name='applicant_dashboard'), 
    path('warehouse/', views.warehouse_dashboard, name='warehouse_dashboard'),
    path('export/csv/', views.export_analytics_csv, name='export_csv'),
    path('analytics/', views.analytics_dashboard, name='analytics'),
    path('analytics/export/', views.export_analytics_csv, name='export_analytics'),
    path('applicant/request/<int:request_id>/', views.applicant_request_detail, name='applicant_request_detail'),
]