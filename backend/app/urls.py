from django.contrib import admin
from django.urls import path
from . import views
from django.conf import settings
from django.conf.urls.static import static
urlpatterns = [
    path('',views.home, name="home"),
    path('about/',views.about, name="about"),
    path('registration/',views.registration, name="registration"),
    path('login/',views.signin, name="login"),
    path('logout/', views.custom_logout, name="logout"),
    path('user_dashboard/', views.user_dashboard, name="user_dashboard"),
    path('driver_dashboard/', views.driver_dashboard, name="driver_dashboard"),
    path('admin_dashboard/', views.admin_dashboard, name="admin_dashboard"),
    path('admin_chat/<int:driver_id>/', views.admin_chat, name="admin_chat"),
    path('driver_chat/', views.driver_chat, name="driver_chat"),
    path('driver_profile/', views.driver_profile, name="driver_profile"),
    path('manage_drivers/', views.manage_drivers, name="manage_drivers"),
    path('all_incidents/', views.all_incidents, name="all_incidents"),
    path('delete_incident/<int:incident_id>/', views.delete_incident, name="delete_incident"),

]+ static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
