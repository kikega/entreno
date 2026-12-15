from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from training.models import Exercise
from users.models import TrainerProfile

User = get_user_model()


class YouTubeVideoModalTests(TestCase):
    """Pruebas del popup nativo de vídeos de YouTube y los enlaces marcados en el catálogo."""

    def setUp(self):
        self.user = User.objects.create_user(
            email='trainer_video@entreno.pro',
            password='PasswordSegura2026!',
            first_name='Coach',
            last_name='Video',
        )
        self.trainer = TrainerProfile.objects.create(user=self.user)

        self.ex_with_video = Exercise.objects.create(
            name='Sentadilla Trasera "Barra Alta"',
            category='fuerza',
            movement_pattern='dominante_rodilla',
            sport_tags=['powerlifting'],
            video_url='https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1m30s',
            created_by=self.trainer,
        )
        self.ex_without_video = Exercise.objects.create(
            name='Plancha Frontal',
            category='fuerza',
            movement_pattern='core',
            sport_tags=['fitness'],
            video_url='',
            created_by=self.trainer,
        )

    def test_exercise_list_renders_video_modal_dialog_and_trigger_attributes(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('training:exercise_list'), {'mine': '1'})
        self.assertEqual(response.status_code, 200)

        # Diálogo global de vídeo y enlace externo a YouTube
        self.assertContains(response, 'id="videoPlayerDialog"')
        self.assertContains(response, 'id="videoPlayerFrameWrap"')
        self.assertContains(response, 'id="videoPlayerExternalLink"')
        self.assertContains(response, 'Ver en YouTube')
        self.assertContains(response, 'js/video_modal.js')

        # Enlace del ejercicio con atributos del modal y href original preservado
        self.assertContains(response, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ&amp;t=1m30s')
        self.assertContains(response, 'data-video-modal')
        self.assertContains(response, 'data-video-title="Sentadilla Trasera &quot;Barra Alta&quot;"')

    def test_exercise_detail_modal_marks_video_link_only_when_present(self):
        self.client.force_login(self.user)

        res_with = self.client.get(
            reverse('training:exercise_detail_modal', kwargs={'pk': self.ex_with_video.pk})
        )
        self.assertEqual(res_with.status_code, 200)
        self.assertContains(res_with, 'data-video-modal')
        self.assertContains(res_with, 'data-video-title="Sentadilla Trasera &quot;Barra Alta&quot;"')
        self.assertContains(res_with, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ&amp;t=1m30s')

        res_without = self.client.get(
            reverse('training:exercise_detail_modal', kwargs={'pk': self.ex_without_video.pk})
        )
        self.assertEqual(res_without.status_code, 200)
        self.assertNotContains(res_without, 'data-video-modal')

    def test_exercise_xlookup_meta_marks_video_link_with_escaped_title(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse('training:exercise_xlookup_meta'),
            {'exercise_id': self.ex_with_video.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-video-modal')
        self.assertContains(response, 'data-video-title="Sentadilla Trasera &quot;Barra Alta&quot;"')
        self.assertContains(response, 'https://www.youtube.com/watch?v=dQw4w9WgXcQ&amp;t=1m30s')

    def test_cookies_policy_mentions_on_demand_youtube_nocookie(self):
        response = self.client.get(reverse('cookies_policy'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'youtube-nocookie.com')
