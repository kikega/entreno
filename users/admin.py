from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, TrainerProfile, AthleteProfile, AthleteProgressLog
from .forms import CustomUserCreationForm, CustomUserChangeForm

from django.utils.translation import gettext_lazy as _

class CustomUserAdmin(UserAdmin):
    """
    Configuración personalizada del panel de administración para el modelo CustomUser.
    """
    add_form = CustomUserCreationForm

    form = CustomUserChangeForm
    model = CustomUser
    add_form_template = None
    list_display = ['email', 'is_staff', 'is_active']
    search_fields = ['email']
    ordering = ['email']

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        (_('Personal info'), {'fields': ('first_name', 'last_name', 'profile_picture')}),
        (_('Permissions'), {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
        (_('Important dates'), {'fields': ('last_login', 'date_joined')}),
    )
    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'last_name', 'password1', 'password2'),
        }),
    )

class AthleteProfileAdmin(admin.ModelAdmin):
    list_display = [
        'user',
        'sport',
        'weight',
        'fat_percentage',
        'lean_mass_percentage',
        'water_percentage',
        'bone_mass_kg',
        'visceral_fat_level',
    ]
    list_filter = ['sport', 'experience_level', 'training_goal']
    search_fields = ['user__email', 'user__first_name', 'user__last_name']


class AthleteProgressLogAdmin(admin.ModelAdmin):
    list_display = [
        'athlete',
        'date',
        'weight',
        'fat_percentage',
        'lean_mass_percentage',
        'water_percentage',
        'bone_mass_kg',
        'visceral_fat_level',
    ]
    list_filter = ['date']
    search_fields = ['athlete__user__email', 'athlete__user__first_name']
    date_hierarchy = 'date'


admin.site.register(CustomUser, CustomUserAdmin)
admin.site.register(TrainerProfile)
admin.site.register(AthleteProfile, AthleteProfileAdmin)
admin.site.register(AthleteProgressLog, AthleteProgressLogAdmin)
