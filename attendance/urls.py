from django.urls import path
from . import views

urlpatterns = [
    path('', views.entry_view, name='entry'),
    path('entry/', views.entry_view, name='entry_root'),
    path('entry/<str:date_str>/', views.entry_view, name='entry_date'),
    path('analytics/', views.analytics_view, name='analytics'),
    path('saturday-schedule/', views.saturday_schedule_view, name='saturday_schedule'),
    path('settings/', views.settings_view, name='settings'),
]
