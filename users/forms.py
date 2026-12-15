from decimal import Decimal
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm, UserChangeForm, PasswordChangeForm
from django.utils.translation import gettext_lazy as _
from .models import CustomUser, AthleteProfile, AthleteProgressLog


def _validate_bioimpedance_cleaned_data(form, cleaned_data):
    """
    Valida rangos fisiológicos y coherencia cruzada entre parámetros de bioimpedancia
    (peso, % grasa, % masa magra, % agua corporal, masa ósea en kg y nivel de grasa visceral).
    """
    weight = cleaned_data.get('weight')
    fat = cleaned_data.get('fat_percentage')
    lean = cleaned_data.get('lean_mass_percentage')
    water = cleaned_data.get('water_percentage')
    bone = cleaned_data.get('bone_mass_kg')
    visceral = cleaned_data.get('visceral_fat_level')

    range_checks = [
        ('fat_percentage', fat, Decimal('2.00'), Decimal('70.00'), _('El porcentaje de grasa corporal debe estar entre 2% y 70%.')),
        ('lean_mass_percentage', lean, Decimal('20.00'), Decimal('98.00'), _('El porcentaje de masa magra debe estar entre 20% y 98%.')),
        ('water_percentage', water, Decimal('20.00'), Decimal('85.00'), _('El porcentaje de agua corporal debe estar entre 20% y 85%.')),
        ('bone_mass_kg', bone, Decimal('0.50'), Decimal('10.00'), _('La masa ósea (esqueleto) debe estar entre 0.5 kg y 10 kg.')),
        ('visceral_fat_level', visceral, Decimal('1.0'), Decimal('59.0'), _('El nivel de grasa visceral debe estar entre 1 y 59.')),
    ]
    for field_name, val, low, high, msg in range_checks:
        if val is not None and (val < low or val > high):
            form.add_error(field_name, msg)

    if fat is not None and lean is not None and (fat + lean) > Decimal('105.00'):
        form.add_error(
            'lean_mass_percentage',
            _('La suma de % Grasa y % Masa Magra no puede superar el 105%. Revisa los valores de tu báscula.'),
        )

    if weight is not None and bone is not None and weight > 0 and bone >= (weight * Decimal('0.25')):
        form.add_error(
            'bone_mass_kg',
            _('La masa ósea (esqueleto) no puede representar el 25% o más del peso corporal total.'),
        )

    return cleaned_data

class CustomUserCreationForm(UserCreationForm):
    """Formulario para la creación de nuevos usuarios utilizando email como credencial principal."""
    class Meta:
        model = CustomUser
        fields = ('email', 'first_name', 'last_name', 'profile_picture')

class CustomUserChangeForm(UserChangeForm):
    """Formulario para la edición de datos de usuario en la administración."""
    class Meta:
        model = CustomUser
        fields = ('email', 'first_name', 'last_name', 'profile_picture')

class CustomAuthenticationForm(AuthenticationForm):
    """Formulario de autenticación personalizado que sustituye el nombre de usuario por email."""
    username = forms.EmailField(

        label=_("Correo electrónico"),
        widget=forms.EmailInput(attrs={
            'autofocus': True,
            'autocomplete': 'username',
            'autocorrect': 'off',
            'autocapitalize': 'off',
            'spellcheck': 'false',
            'class': 'block w-full appearance-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-primary focus:outline-none transition shadow-sm',
        })
    )
    password = forms.CharField(
        label=_("Contraseña"),
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'current-password',
            'class': 'block w-full appearance-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-primary focus:outline-none transition shadow-sm',
        })
    )

    def clean_username(self):
        """Normaliza el correo a minúsculas y elimina espacios iniciales/finales."""
        username = self.cleaned_data.get('username')
        if username:
            return username.strip().lower()
        return username

class AthleteProfileForm(forms.ModelForm):
    """
    Formulario para actualizar la información antropométrica, deportiva y personal (nombre/apellidos/correo/foto) de un atleta.
    """
    first_name = forms.CharField(
        label=_("Nombre"),
        required=True,
        widget=forms.TextInput(attrs={'class': 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'})
    )
    last_name = forms.CharField(
        label=_("Apellidos"),
        required=True,
        widget=forms.TextInput(attrs={'class': 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'})
    )
    email = forms.EmailField(
        label=_("Correo electrónico"),
        required=False,
        widget=forms.EmailInput(attrs={'autocorrect': 'off', 'autocapitalize': 'off', 'spellcheck': 'false', 'class': 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'})
    )
    profile_picture = forms.ImageField(
        label=_("Fotografía de perfil"),
        required=False,
        widget=forms.FileInput(attrs={
            'id': 'profile_picture_input',
            'class': 'hidden',
            'accept': 'image/*',
        })
    )
    delete_profile_picture = forms.BooleanField(
        required=False,
        widget=forms.HiddenInput()
    )

    class Meta:
        model = AthleteProfile
        fields = [
            'weight',
            'height',
            'fat_percentage',
            'lean_mass_percentage',
            'water_percentage',
            'bone_mass_kg',
            'visceral_fat_level',
            'sport',
            'experience_level',
            'training_goal',
            'assigned_trainer',
        ]
        _num_cls = 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'
        _sel_cls = 'peer block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'
        widgets = {
            'weight': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '25', 'max': '300', 'inputmode': 'decimal', 'placeholder': 'Ej: 74.5'}),
            'height': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '100', 'max': '250', 'inputmode': 'decimal', 'placeholder': 'Ej: 178'}),
            'fat_percentage': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '2', 'max': '70', 'inputmode': 'decimal', 'placeholder': 'Ej: 14.5'}),
            'lean_mass_percentage': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '20', 'max': '98', 'inputmode': 'decimal', 'placeholder': 'Ej: 81.2'}),
            'water_percentage': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '20', 'max': '85', 'inputmode': 'decimal', 'placeholder': 'Ej: 58.4'}),
            'bone_mass_kg': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.01', 'min': '0.5', 'max': '10', 'inputmode': 'decimal', 'placeholder': 'Ej: 3.2'}),
            'visceral_fat_level': forms.NumberInput(attrs={'class': _num_cls, 'step': '0.5', 'min': '1', 'max': '59', 'inputmode': 'decimal', 'placeholder': 'Ej: 6'}),
            'sport': forms.Select(attrs={'class': _sel_cls}),
            'experience_level': forms.Select(attrs={'class': _sel_cls}),
            'training_goal': forms.Select(attrs={'class': _sel_cls}),
            'assigned_trainer': forms.Select(attrs={'class': _sel_cls}),
        }

    def __init__(self, *args, **kwargs):
        """Inicializa el formulario cargando el nombre, apellidos y correo actuales desde el modelo CustomUser del deportista."""
        super().__init__(*args, **kwargs)

        self.fields['assigned_trainer'].required = False
        self.fields['assigned_trainer'].empty_label = "Sin entrenador asignado"
        self.fields['assigned_trainer'].queryset = CustomUser.objects.filter(
            trainer_profile__isnull=False
        ).order_by('first_name', 'email')
        self.fields['assigned_trainer'].label_from_instance = (
            lambda obj: f"{obj.first_name} {obj.last_name}".strip() + f" ({obj.email})"
            if (obj.first_name or obj.last_name) else obj.email
        )

        if self.instance and self.instance.pk and self.instance.user:
            self.fields['first_name'].initial = self.instance.user.first_name
            self.fields['last_name'].initial = self.instance.user.last_name
            self.fields['email'].initial = self.instance.user.email

    def clean_assigned_trainer(self):
        """Si el campo assigned_trainer no fue enviado en el POST, conserva el entrenador actual de la instancia."""
        if 'assigned_trainer' not in self.data and self.instance and self.instance.pk:
            return self.instance.assigned_trainer
        return self.cleaned_data.get('assigned_trainer')

    def clean_email(self):
        """Valida y normaliza el correo electrónico del deportista, conservando el actual si no se envía."""
        email = self.cleaned_data.get('email')
        user = getattr(self.instance, 'user', None)
        if not email:
            return user.email if user else ''
        email = email.strip().lower()
        qs = CustomUser.objects.filter(email__iexact=email)
        if user and user.pk:
            qs = qs.exclude(pk=user.pk)
        if qs.exists():
            raise forms.ValidationError(_("Ya existe otro usuario registrado con este correo electrónico."))
        return email

    def clean(self):
        cleaned_data = super().clean()
        return _validate_bioimpedance_cleaned_data(self, cleaned_data)

    def save(self, commit=True):
        """Guarda el perfil de deportista y actualiza simultáneamente los datos personales en la entidad CustomUser del deportista."""
        athlete = super().save(commit=False)

        if commit:
            athlete.save()
            # Actualizar exclusivamente el usuario asociado al perfil del deportista
            user = athlete.user
            user.first_name = self.cleaned_data['first_name']
            user.last_name = self.cleaned_data['last_name']
            if self.cleaned_data.get('email'):
                user.email = self.cleaned_data['email']
            if self.cleaned_data.get('delete_profile_picture'):
                if user.profile_picture:
                    user.profile_picture.delete(save=False)
                user.profile_picture = None
            elif self.cleaned_data.get('profile_picture'):
                user.profile_picture = self.cleaned_data['profile_picture']
            user.save()
        return athlete


class TrainerUserForm(forms.ModelForm):
    """
    Formulario para actualizar datos personales básicos (nombre, apellidos y foto)
    para usuarios con rol de entrenador que no disponen de perfil de deportista.
    """
    first_name = forms.CharField(
        label=_("Nombre"),
        required=True,
        widget=forms.TextInput(attrs={'class': 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'})
    )
    last_name = forms.CharField(
        label=_("Apellidos"),
        required=True,
        widget=forms.TextInput(attrs={'class': 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-primary focus:ring-primary focus:outline-none transition shadow-sm'})
    )
    profile_picture = forms.ImageField(
        label=_("Fotografía de perfil"),
        required=False,
        widget=forms.FileInput(attrs={
            'id': 'profile_picture_input',
            'class': 'hidden',
            'accept': 'image/*',
        })
    )
    delete_profile_picture = forms.BooleanField(
        required=False,
        widget=forms.HiddenInput()
    )

    class Meta:
        model = CustomUser
        fields = ['first_name', 'last_name']

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get('delete_profile_picture'):
            if user.profile_picture:
                user.profile_picture.delete(save=False)
            user.profile_picture = None
        elif self.cleaned_data.get('profile_picture'):
            user.profile_picture = self.cleaned_data['profile_picture']
        if commit:
            user.save()
        return user


class AthleteProgressLogForm(forms.ModelForm):
    """
    Formulario para el registro de mediciones de bioimpedancia (peso, % grasa, % masa magra,
    % agua corporal, masa ósea/esqueleto en kg y nivel de grasa visceral) en una fecha determinada.
    """
    class Meta:
        model = AthleteProgressLog
        fields = [
            'weight',
            'fat_percentage',
            'lean_mass_percentage',
            'water_percentage',
            'bone_mass_kg',
            'visceral_fat_level',
            'date',
        ]
        _accent_cls = 'peer block w-full appearance-none rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-base text-slate-900 focus:border-accent focus:ring-accent focus:outline-none transition shadow-sm'
        widgets = {
            'weight': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.01', 'min': '25', 'max': '300', 'inputmode': 'decimal', 'required': 'required', 'placeholder': 'Ej: 74.5'}),
            'fat_percentage': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.01', 'min': '2', 'max': '70', 'inputmode': 'decimal', 'placeholder': 'Ej: 14.2'}),
            'lean_mass_percentage': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.01', 'min': '20', 'max': '98', 'inputmode': 'decimal', 'placeholder': 'Ej: 81.3'}),
            'water_percentage': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.01', 'min': '20', 'max': '85', 'inputmode': 'decimal', 'placeholder': 'Ej: 58.4'}),
            'bone_mass_kg': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.01', 'min': '0.5', 'max': '10', 'inputmode': 'decimal', 'placeholder': 'Ej: 3.2'}),
            'visceral_fat_level': forms.NumberInput(attrs={'class': _accent_cls, 'step': '0.5', 'min': '1', 'max': '59', 'inputmode': 'decimal', 'placeholder': 'Ej: 6'}),
            'date': forms.DateInput(attrs={'class': _accent_cls, 'type': 'date'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        return _validate_bioimpedance_cleaned_data(self, cleaned_data)


class CustomPasswordChangeForm(PasswordChangeForm):
    """
    Formulario personalizado para el cambio de contraseña de usuarios autenticados.
    Aplica widgets y estilos consistentes con Tailwind CSS y etiquetas en español.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['old_password'].label = _("Contraseña actual")
        self.fields['old_password'].widget.attrs.update({
            'class': 'block w-full appearance-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-primary focus:outline-none transition shadow-sm pr-11',
            'placeholder': 'Introduce tu contraseña actual',
            'autocomplete': 'current-password',
        })
        self.fields['new_password1'].label = _("Nueva contraseña")
        self.fields['new_password1'].widget.attrs.update({
            'class': 'block w-full appearance-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-primary focus:outline-none transition shadow-sm pr-11',
            'placeholder': 'Mínimo 8 caracteres',
            'autocomplete': 'new-password',
        })
        self.fields['new_password2'].label = _("Confirmar nueva contraseña")
        self.fields['new_password2'].widget.attrs.update({
            'class': 'block w-full appearance-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-base text-slate-900 focus:border-primary focus:outline-none transition shadow-sm pr-11',
            'placeholder': 'Repite la nueva contraseña',
            'autocomplete': 'new-password',
        })

