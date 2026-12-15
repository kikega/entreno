import io
import shutil
import tempfile
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CustomUser, AthleteProfile, TrainerProfile, AthleteProgressLog


class HomeArchitectureTests(TestCase):
    """Verifica el espacio unificado: capacidades sin selector de rol."""

    def _user(self, email):
        return CustomUser.objects.create_user(email=email, password='test12345')

    def test_home_requires_login(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/users/login/', response.url)

    def test_user_without_profile_goes_to_onboarding(self):
        self.client.force_login(self._user('nobody@test.com'))
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, reverse('users:onboarding'))

        page = self.client.get(reverse('users:onboarding'))
        self.assertContains(page, '¿Cómo vas a usar EntrenoPro?')

    def test_athlete_sees_athlete_context_without_selector(self):
        user = self._user('athlete@test.com')
        AthleteProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_tab'], 'athlete')
        self.assertNotContains(response, 'Cambiar de rol')
        self.assertNotContains(response, 'Seleccionar Rol')

    def test_trainer_sees_trainer_context(self):
        user = self._user('trainer@test.com')
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_tab'], 'trainer')

    def test_dual_user_default_tab_is_athlete_and_can_switch(self):
        user = self._user('dual@test.com')
        AthleteProfile.objects.create(user=user)
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('home'))
        self.assertEqual(response.context['active_tab'], 'athlete')  # default

        response = self.client.get(reverse('home') + '?tab=trainer')
        self.assertEqual(response.context['active_tab'], 'trainer')
        self.assertContains(response, 'Deportistas')

    def test_legacy_dashboard_urls_redirect_to_home(self):
        user = self._user('legacy@test.com')
        AthleteProfile.objects.create(user=user)
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('training:athlete_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('?tab=athlete', response.url)

        response = self.client.get(reverse('training:trainer_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('?tab=trainer', response.url)

    def test_onboarding_creates_profiles_self_service(self):
        user = self._user('selfservice@test.com')
        self.client.force_login(user)

        response = self.client.post(reverse('users:create_athlete_profile'))
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_athlete)

        response = self.client.post(reverse('users:create_trainer_profile'))
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_trainer)

    def test_menu_active_item_matches_current_section(self):
        """
        Cada opción del menú lateral/inferior marca únicamente la sección activa:
        - '/' -> 'home' (Resumen)
        - '/training/athlete/' (redirige a '/?tab=athlete') -> 'training:athlete_dashboard' (Mi entrenamiento)
        - '/training/trainer/' (redirige a '/?tab=trainer') -> 'training:trainer_dashboard' (Mis deportistas)
        - '/training/exercises/' -> 'training:exercise_list' (Catálogo)
        - '/users/profile/edit/' -> 'users:profile_edit' (Mi perfil y roles)
        """
        user = self._user('menu_active@test.com')
        AthleteProfile.objects.create(user=user)
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        def active_names(resp):
            return [item['url_name'] for item in resp.context['caps']['nav_items'] if item['active']]

        # 1. Resumen ('/')
        res_home = self.client.get(reverse('home'))
        self.assertEqual(active_names(res_home), ['home'])

        # 2. Mi entrenamiento ('/training/athlete/' -> '/?tab=athlete')
        res_athlete = self.client.get(reverse('training:athlete_dashboard'), follow=True)
        self.assertEqual(active_names(res_athlete), ['training:athlete_dashboard'])

        # 3. Subvista de deportista (Triage MMA / Bloque Activo)
        res_active_block = self.client.get(reverse('training:athlete_active_block'))
        self.assertEqual(active_names(res_active_block), ['training:athlete_dashboard'])

        # 4. Mis deportistas ('/training/trainer/' -> '/?tab=trainer')
        res_trainer = self.client.get(reverse('training:trainer_dashboard'), follow=True)
        self.assertEqual(active_names(res_trainer), ['training:trainer_dashboard'])

        # 5. Catálogo de ejercicios ('/training/exercises/')
        res_catalog = self.client.get(reverse('training:exercise_list'))
        self.assertEqual(active_names(res_catalog), ['training:exercise_list'])

        # 6. Mi perfil y roles ('/users/profile/edit/')
        res_profile = self.client.get(reverse('users:profile_edit'))
        self.assertEqual(active_names(res_profile), ['users:profile_edit'])


class RoleManagementTests(TestCase):
    """Pruebas de definición, conmutación y gestión de roles (Deportista, Entrenador y Dual)."""

    def _user(self, email):
        return CustomUser.objects.create_user(email=email, password='test12345')

    def test_user_role_properties(self):
        user = self._user('roleprops@test.com')
        self.assertEqual(user.role_label, 'Sin perfil')
        self.assertIn('Sin perfil activo', user.role_description)

        athlete_prof = AthleteProfile.objects.create(user=user)
        user.refresh_from_db()
        self.assertEqual(user.role_label, 'Deportista')
        self.assertIn('Perfil Deportista', user.role_description)

        TrainerProfile.objects.create(user=user)
        user.refresh_from_db()
        self.assertEqual(user.role_label, 'Entrenador y Deportista')
        self.assertIn('Perfil Dual', user.role_description)

        athlete_prof.delete()
        user.refresh_from_db()
        self.assertEqual(user.role_label, 'Entrenador')
        self.assertIn('Perfil Entrenador', user.role_description)

    def test_onboarding_creates_dual_profile(self):
        user = self._user('dual_onboard@test.com')
        self.client.force_login(user)

        response = self.client.post(reverse('users:create_dual_profile'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertTrue(user.is_athlete)
        self.assertTrue(user.is_trainer)
        self.assertTrue(user.is_dual)

    def test_become_athlete_view(self):
        user = self._user('trainer_to_dual@test.com')
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        # GET vista explicativa
        response = self.client.get(reverse('users:become_athlete'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Activar perfil de deportista')

        # POST activación
        response = self.client.post(reverse('users:become_athlete'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertTrue(user.is_athlete)
        self.assertTrue(user.is_dual)

    def test_remove_trainer_profile_when_dual(self):
        user = self._user('remove_trainer@test.com')
        AthleteProfile.objects.create(user=user)
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.post(reverse('users:remove_trainer_profile'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertFalse(user.is_trainer)
        self.assertTrue(user.is_athlete)

    def test_cannot_remove_trainer_profile_if_only_role(self):
        user = self._user('only_trainer@test.com')
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.post(reverse('users:remove_trainer_profile'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertTrue(user.is_trainer)

    def test_remove_athlete_profile_when_dual(self):
        user = self._user('remove_athlete@test.com')
        AthleteProfile.objects.create(user=user)
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.post(reverse('users:remove_athlete_profile'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertFalse(user.is_athlete)
        self.assertTrue(user.is_trainer)

    def test_cannot_remove_athlete_profile_if_only_role(self):
        user = self._user('only_athlete@test.com')
        AthleteProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.post(reverse('users:remove_athlete_profile'))
        self.assertEqual(response.status_code, 302)

        user.refresh_from_db()
        self.assertTrue(user.is_athlete)

    def test_profile_edit_view_trainer_only(self):
        user = self._user('pure_trainer@test.com')
        TrainerProfile.objects.create(user=user)
        self.client.force_login(user)

        response = self.client.get(reverse('users:profile_edit'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mi Perfil y Gestión de Roles')
        self.assertContains(response, 'Rol actual: Entrenador')

        # Actualizar datos personales
        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Vicente',
            'last_name': 'Del Bosque',
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.first_name, 'Vicente')
        self.assertEqual(user.last_name, 'Del Bosque')

    def test_profile_edit_view_athlete(self):
        user = self._user('athlete_editor@test.com')
        profile = AthleteProfile.objects.create(user=user, weight=70.0, height=175.0)
        self.client.force_login(user)

        response = self.client.get(reverse('users:profile_edit'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rol actual: Deportista')

        # Actualizar datos
        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Pau',
            'last_name': 'Gasol',
            'sport': 'crossfit',
            'experience_level': 'intermedio',
            'training_goal': 'hipertrofia',
            'weight': 82.5,
            'height': 185.0,
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        profile.refresh_from_db()
        self.assertEqual(user.first_name, 'Pau')
        self.assertEqual(float(profile.weight), 82.5)


class PasswordChangeTests(TestCase):
    """Pruebas del flujo de cambio de contraseña desde el perfil de usuario."""

    def setUp(self):
        self.initial_password = 'Password123!'
        self.user = CustomUser.objects.create_user(
            email='testpwd@entreno.pro',
            password=self.initial_password,
            first_name='Carlos',
            last_name='Sainz'
        )
        AthleteProfile.objects.create(user=self.user)

    def test_password_change_requires_login(self):
        """Los usuarios no autenticados son redirigidos al inicio de sesión."""
        response = self.client.get(reverse('users:password_change'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('users:login'), response.url)

    def test_profile_contains_password_change_link_and_section(self):
        """La página de perfil muestra el acceso y la sección de cambio de contraseña."""
        self.client.force_login(self.user)
        response = self.client.get(reverse('users:profile_edit'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('users:password_change'))
        self.assertContains(response, 'Seguridad y Acceso')
        self.assertContains(response, 'Cambiar contraseña')

    def test_password_change_page_loads_with_form(self):
        """La vista de cambio de contraseña carga correctamente con los campos requeridos."""
        self.client.force_login(self.user)
        response = self.client.get(reverse('users:password_change'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cambiar Contraseña')
        self.assertContains(response, 'Contraseña actual')
        self.assertContains(response, 'Nueva contraseña')
        self.assertContains(response, 'Confirmar nueva contraseña')
        self.assertContains(response, reverse('users:profile_edit'))

    def test_password_change_success(self):
        """Cambio exitoso de contraseña: se actualiza el hash, se mantiene la sesión y redirige al perfil."""
        self.client.force_login(self.user)
        new_password = 'NuevaPasswordSegura2026!'

        response = self.client.post(reverse('users:password_change'), {
            'old_password': self.initial_password,
            'new_password1': new_password,
            'new_password2': new_password,
        }, follow=True)

        self.assertRedirects(response, reverse('users:profile_edit'))

        # Verificar que la contraseña ha cambiado en la base de datos
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertFalse(self.user.check_password(self.initial_password))

        # Verificar que la sesión sigue activa (usuario autenticado)
        self.assertTrue('_auth_user_id' in self.client.session)
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.id)

        # Verificar que la redirección muestra el mensaje de confirmación
        self.assertContains(response, "Tu contraseña ha sido actualizada con éxito.")

    def test_password_change_fails_with_incorrect_old_password(self):
        """Falla si la contraseña actual no coincide."""
        self.client.force_login(self.user)
        response = self.client.post(reverse('users:password_change'), {
            'old_password': 'ContrasenaErronea123',
            'new_password1': 'NuevaValida999!',
            'new_password2': 'NuevaValida999!',
        })

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.initial_password))

    def test_password_change_fails_when_passwords_do_not_match(self):
        """Falla si la nueva contraseña y su confirmación no coinciden."""
        self.client.force_login(self.user)
        response = self.client.post(reverse('users:password_change'), {
            'old_password': self.initial_password,
            'new_password1': 'NuevaPassword123!',
            'new_password2': 'PasswordDiferente456!',
        })

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.initial_password))

    def test_password_change_fails_if_too_short(self):
        """Falla si la nueva contraseña no cumple los requisitos de longitud mínima."""
        self.client.force_login(self.user)
        response = self.client.post(reverse('users:password_change'), {
            'old_password': self.initial_password,
            'new_password1': 'abc',
            'new_password2': 'abc',
        })

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.initial_password))

    def test_password_change_done_page(self):
        """La vista de confirmación carga correctamente."""
        self.client.force_login(self.user)
        response = self.client.get(reverse('users:password_change_done'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '¡Contraseña actualizada!')


TEMP_MEDIA_ROOT = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ProfilePictureTests(TestCase):
    """Pruebas para la subida, visualización y eliminación de la fotografía de perfil de usuario."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def _create_image(self, name='avatar.jpg'):
        file = io.BytesIO()
        img = Image.new('RGB', (100, 100), color=(37, 99, 235))
        img.save(file, 'jpeg')
        file.seek(0)
        return SimpleUploadedFile(name, file.read(), content_type='image/jpeg')

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            email='fotousuario@entreno.pro',
            password='testPassword123!',
            first_name='Laura',
            last_name='García'
        )
        self.athlete_profile = AthleteProfile.objects.create(
            user=self.user,
            sport='crossfit',
            experience_level='avanzado',
            training_goal='potencia_explosiva'
        )

    def test_default_avatar_shows_user_icon_placeholder(self):
        """Si el usuario no tiene foto, se muestra el icono de usuario por defecto y no la imagen."""
        self.client.force_login(self.user)
        self.assertFalse(self.user.has_profile_picture)

        response = self.client.get(reverse('users:profile_edit'))
        self.assertEqual(response.status_code, 200)
        # Contiene el contenedor de placeholder de usuario
        self.assertContains(response, 'id="avatar-placeholder"')
        self.assertContains(response, 'Sin foto')

        # También en el menú base / barra lateral
        home_resp = self.client.get(reverse('home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, 'title="Usuario"')

    def test_athlete_can_upload_profile_picture(self):
        """Un deportista puede subir una fotografía desde su perfil."""
        self.client.force_login(self.user)
        image = self._create_image('laura.jpg')

        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Laura',
            'last_name': 'García',
            'sport': 'crossfit',
            'experience_level': 'avanzado',
            'training_goal': 'potencia_explosiva',
            'profile_picture': image,
        })
        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()
        self.assertTrue(self.user.has_profile_picture)
        self.assertIn('laura', self.user.profile_picture.name)

        # La página de perfil ahora debe renderizar la URL de la imagen
        profile_resp = self.client.get(reverse('users:profile_edit'))
        self.assertContains(profile_resp, self.user.profile_picture.url)

    def test_athlete_can_delete_profile_picture(self):
        """Un deportista puede eliminar su fotografía y volver al icono de usuario por defecto."""
        self.user.profile_picture = self._create_image('a_borrar.jpg')
        self.user.save()
        self.assertTrue(self.user.has_profile_picture)

        self.client.force_login(self.user)
        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Laura',
            'last_name': 'García',
            'sport': 'crossfit',
            'experience_level': 'avanzado',
            'training_goal': 'potencia_explosiva',
            'delete_profile_picture': '1',
        })
        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()
        self.assertFalse(self.user.has_profile_picture)
        self.assertFalse(bool(self.user.profile_picture))

    def test_trainer_can_upload_and_delete_profile_picture(self):
        """Un usuario entrenador sin perfil deportista también puede subir y eliminar su fotografía."""
        trainer = CustomUser.objects.create_user(
            email='entrenador@entreno.pro',
            password='testPassword123!',
            first_name='Sergio',
            last_name='Ramos'
        )
        TrainerProfile.objects.create(user=trainer)

        self.client.force_login(trainer)

        # Subida
        image = self._create_image('sergio.jpg')
        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Sergio',
            'last_name': 'Ramos',
            'profile_picture': image,
        })
        self.assertEqual(response.status_code, 302)

        trainer.refresh_from_db()
        self.assertTrue(trainer.has_profile_picture)
        self.assertIn('sergio', trainer.profile_picture.name)

        # Borrado
        del_response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Sergio',
            'last_name': 'Ramos',
            'delete_profile_picture': '1',
        })
        self.assertEqual(del_response.status_code, 302)

        trainer.refresh_from_db()
        self.assertFalse(trainer.has_profile_picture)


class BioimpedanceModelAndFormTests(TestCase):
    """Pruebas de persistencia, validación fisiológica y sincronización de bioimpedancia."""

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            email='bia_athlete@entreno.pro',
            password='Password123!',
            first_name='Elena',
            last_name='Torres',
        )
        self.profile = AthleteProfile.objects.create(
            user=self.user,
            weight=68.0,
            height=172.0,
            sport='crossfit',
            experience_level='avanzado',
            training_goal='potencia_explosiva',
        )

    def test_model_validators_reject_out_of_range_bioimpedance_values(self):
        from django.core.exceptions import ValidationError

        self.profile.water_percentage = 10.0
        with self.assertRaises(ValidationError):
            self.profile.full_clean()

        self.profile.water_percentage = 58.0
        self.profile.bone_mass_kg = 15.0
        with self.assertRaises(ValidationError):
            self.profile.full_clean()

        self.profile.bone_mass_kg = 3.1
        self.profile.visceral_fat_level = 70.0
        with self.assertRaises(ValidationError):
            self.profile.full_clean()

    def test_profile_edit_updates_all_bioimpedance_fields_and_syncs_log(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('users:profile_edit'), {
            'first_name': 'Elena',
            'last_name': 'Torres',
            'sport': 'crossfit',
            'experience_level': 'avanzado',
            'training_goal': 'potencia_explosiva',
            'weight': '67.50',
            'height': '172.00',
            'fat_percentage': '17.40',
            'lean_mass_percentage': '78.20',
            'water_percentage': '59.50',
            'bone_mass_kg': '2.95',
            'visceral_fat_level': '4.5',
        })
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(float(self.profile.water_percentage), 59.5)
        self.assertEqual(float(self.profile.bone_mass_kg), 2.95)
        self.assertEqual(float(self.profile.visceral_fat_level), 4.5)

        log = AthleteProgressLog.objects.filter(athlete=self.profile).first()
        self.assertIsNotNone(log)
        self.assertEqual(float(log.water_percentage), 59.5)
        self.assertEqual(float(log.bone_mass_kg), 2.95)
        self.assertEqual(float(log.visceral_fat_level), 4.5)

    def test_log_progress_saves_bioimpedance_and_preserves_optional_fields_on_weight_only(self):
        from datetime import date, timedelta

        self.client.force_login(self.user)
        day1 = date.today() - timedelta(days=2)
        day2 = date.today()

        # Medición completa
        resp1 = self.client.post(reverse('users:log_progress'), {
            'date': day1.isoformat(),
            'weight': '67.20',
            'fat_percentage': '17.00',
            'lean_mass_percentage': '78.50',
            'water_percentage': '60.10',
            'bone_mass_kg': '2.90',
            'visceral_fat_level': '4.0',
        })
        self.assertEqual(resp1.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(float(self.profile.water_percentage), 60.1)
        self.assertEqual(float(self.profile.bone_mass_kg), 2.9)
        self.assertEqual(float(self.profile.visceral_fat_level), 4.0)

        # Medición rápida solo peso: debe conservar agua, esqueleto y visceral en AthleteProfile
        resp2 = self.client.post(reverse('users:log_progress'), {
            'date': day2.isoformat(),
            'weight': '66.90',
        })
        self.assertEqual(resp2.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(float(self.profile.weight), 66.9)
        self.assertEqual(float(self.profile.water_percentage), 60.1)
        self.assertEqual(float(self.profile.bone_mass_kg), 2.9)
        self.assertEqual(float(self.profile.visceral_fat_level), 4.0)

    def test_log_progress_rejects_physiologically_inconsistent_values(self):
        from datetime import date

        self.client.force_login(self.user)
        # Grasa 60% + Magra 60% = 120% (> 105%)
        resp = self.client.post(reverse('users:log_progress'), {
            'date': date.today().isoformat(),
            'weight': '70.00',
            'fat_percentage': '60.00',
            'lean_mass_percentage': '60.00',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(AthleteProgressLog.objects.filter(athlete=self.profile).count(), 0)

        # Esqueleto 9.5 kg para peso 35 kg (> 25% del peso)
        resp2 = self.client.post(reverse('users:log_progress'), {
            'date': date.today().isoformat(),
            'weight': '35.00',
            'bone_mass_kg': '9.50',
        })
        self.assertEqual(resp2.status_code, 302)
        self.assertEqual(AthleteProgressLog.objects.filter(athlete=self.profile).count(), 0)



