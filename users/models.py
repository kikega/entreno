from decimal import Decimal
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
from .managers import CustomUserManager

class CustomUser(AbstractUser):
    """
    Modelo de usuario personalizado donde el correo electrónico es el identificador único para autenticación.
    """
    username = None

    email = models.EmailField(_('correo electrónico'), unique=True)
    profile_picture = models.ImageField(
        _('fotografía de perfil'),
        upload_to='profile_pics/',
        blank=True,
        null=True
    )

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = CustomUserManager()

    class Meta:
        verbose_name = _('usuario')
        verbose_name_plural = _('usuarios')

    def __str__(self):
        """Devuelve el correo electrónico como representación del usuario."""
        return self.email

    @property
    def has_profile_picture(self):
        """Indica si el usuario cuenta con una foto de perfil asignada."""
        return bool(self.profile_picture and hasattr(self.profile_picture, 'url'))

    @property
    def is_trainer(self):
        """Indica si el usuario dispone de perfil de entrenador (capacidad, no modo)."""
        return hasattr(self, 'trainer_profile')

    @property
    def is_athlete(self):
        """Indica si el usuario dispone de perfil de deportista (capacidad, no modo)."""
        return hasattr(self, 'athlete_profile')

    @property
    def is_dual(self):
        """Indica si el usuario combina ambas capacidades: entrenador y deportista."""
        return self.is_trainer and self.is_athlete

    @property
    def display_name(self):
        """Nombre visible del usuario con fallback al correo electrónico."""
        return self.first_name or self.email.split('@')[0]

    @property
    def role_label(self):
        """Devuelve una etiqueta legible del rol o combinación de roles."""
        if self.is_dual:
            return "Entrenador y Deportista"
        if self.is_trainer:
            return "Entrenador"
        if self.is_athlete:
            return "Deportista"
        return "Sin perfil"

    @property
    def role_description(self):
        """Devuelve una explicación detallada del rol o combinación de roles activos."""
        if self.is_dual:
            return (
                "Perfil Dual: Cuentas con ambas facetas activas. Puedes diseñar planes para tus deportistas, "
                "usar todo el catálogo para autoplanificarte entrenamientos y ejecutarlos en vivo con cronómetro y registro de marcas."
            )
        if self.is_trainer:
            return (
                "Perfil Entrenador: Diseñas y asignas planes a tus deportistas, gestionas el catálogo de ejercicios "
                "y analizas las métricas de carga y riesgo (ACWR)."
            )
        if self.is_athlete:
            return (
                "Perfil Deportista: Sigues tu programación de entrenamiento personal, registras series y pesos en vivo "
                "y monitoreas tu progreso morfológico y de fuerza."
            )
        return "Sin perfil activo. Configura tu cuenta para empezar."


class TrainerProfile(models.Model):
    """
    Perfil ampliado para usuarios con rol de Entrenador en la plataforma.
    """
    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name='trainer_profile', verbose_name=_('usuario'))

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('perfil de entrenador')
        verbose_name_plural = _('perfiles de entrenador')

    def __str__(self):
        """Devuelve la identificación del perfil del entrenador."""
        return f"Entrenador: {self.user.email}"


class AthleteProfile(models.Model):
    """
    Perfil ampliado para deportistas. Almacena características físicas y de bioimpedancia
    (peso, altura, % grasa, % masa magra, % agua corporal, masa ósea/esqueleto en kg y nivel de grasa visceral),
    deporte principal, nivel de experiencia, objetivo y asignación de entrenador.
    """
    SPORT_CHOICES = [

        ('mma', 'MMA (Artes Marciales Mixtas)'),
        ('karate', 'Karate'),
        ('bjj', 'Jiu-Jitsu Brasileño (BJJ)'),
        ('crossfit', 'CrossFit'),
        ('hyrox', 'Hyrox'),
        ('weight_loss', 'Pérdida de Peso / Acondicionamiento'),
        ('otro', 'Otro'),
    ]

    EXPERIENCE_CHOICES = [
        ('principiante', 'Principiante'),
        ('intermedio', 'Intermedio'),
        ('avanzado', 'Avanzado'),
        ('elite', 'Élite / Competición'),
    ]

    GOAL_CHOICES = [
        ('fuerza_maxima', 'Fuerza Máxima'),
        ('potencia_explosiva', 'Potencia Explosiva'),
        ('resistencia_muscular', 'Resistencia Muscular'),
        ('hipertrofia', 'Hipertrofia'),
        ('perdida_grasa', 'Pérdida de Grasa / Déficit'),
        ('acondicionamiento_combate', 'Capacidad Acondicionamiento de Combate'),
    ]

    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name='athlete_profile', verbose_name=_('usuario'))
    weight = models.DecimalField(_('peso (kg)'), max_digits=5, decimal_places=2, null=True, blank=True)
    height = models.DecimalField(_('altura (cm)'), max_digits=5, decimal_places=2, null=True, blank=True)
    fat_percentage = models.DecimalField(_('porcentaje masa grasa (%)'), max_digits=5, decimal_places=2, null=True, blank=True)
    lean_mass_percentage = models.DecimalField(_('porcentaje masa magra (%)'), max_digits=5, decimal_places=2, null=True, blank=True)
    water_percentage = models.DecimalField(
        _('porcentaje de agua corporal (%)'),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('20.00')), MaxValueValidator(Decimal('85.00'))],
    )
    bone_mass_kg = models.DecimalField(
        _('masa ósea / esqueleto (kg)'),
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.50')), MaxValueValidator(Decimal('10.00'))],
    )
    visceral_fat_level = models.DecimalField(
        _('nivel de grasa visceral'),
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('1.0')), MaxValueValidator(Decimal('59.0'))],
    )
    sport = models.CharField(_('deporte principal'), max_length=50, choices=SPORT_CHOICES, default='otro')
    experience_level = models.CharField(_('nivel de experiencia'), max_length=50, choices=EXPERIENCE_CHOICES, default='intermedio')
    training_goal = models.CharField(_('objetivo principal'), max_length=50, choices=GOAL_CHOICES, default='potencia_explosiva')
    assigned_trainer = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_athletes', verbose_name=_('entrenador asignado'))
    trainer_confirmed = models.BooleanField(_('entrenador confirmado'), default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('perfil de deportista')
        verbose_name_plural = _('perfiles de deportista')

    def __str__(self):
        """Devuelve la identificación del perfil del deportista."""
        return f"Deportista: {self.user.email}"


class AthleteProgressLog(models.Model):
    """
    Registro histórico de avance antropométrico y de bioimpedancia (peso, % grasa, % masa magra,
    % agua corporal, masa ósea en kg y nivel de grasa visceral) por fecha para un deportista.
    """
    athlete = models.ForeignKey(AthleteProfile, on_delete=models.CASCADE, related_name='progress_logs', verbose_name=_('deportista'))

    date = models.DateField(_('fecha'), default=timezone.now)
    weight = models.DecimalField(_('peso (kg)'), max_digits=5, decimal_places=2)
    fat_percentage = models.DecimalField(_('porcentaje masa grasa (%)'), max_digits=5, decimal_places=2, null=True, blank=True)
    lean_mass_percentage = models.DecimalField(_('porcentaje masa magra (%)'), max_digits=5, decimal_places=2, null=True, blank=True)
    water_percentage = models.DecimalField(
        _('porcentaje de agua corporal (%)'),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('20.00')), MaxValueValidator(Decimal('85.00'))],
    )
    bone_mass_kg = models.DecimalField(
        _('masa ósea / esqueleto (kg)'),
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.50')), MaxValueValidator(Decimal('10.00'))],
    )
    visceral_fat_level = models.DecimalField(
        _('nivel de grasa visceral'),
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('1.0')), MaxValueValidator(Decimal('59.0'))],
    )

    class Meta:
        verbose_name = _('registro de progreso')
        verbose_name_plural = _('registros de progreso')
        ordering = ['-date']
        unique_together = ('athlete', 'date')

    def __str__(self):
        """Devuelve la fecha y el peso registrado para el deportista."""
        return f"{self.athlete.user.email} - {self.date}: {self.weight} kg"

