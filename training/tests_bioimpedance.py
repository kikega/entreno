"""
Pruebas unitarias e integración para el sistema de Bioimpedancia Corporal:
  - Motor estadístico `analyze_bioimpedance` (índices derivados, puntuación ponderada de
    Salud y Forma Física con re-normalización, tendencias longitudinales OLS y alertas).
  - Sincronización en edición de entrenador y Triage MMA.
  - Vistas (Panel Deportista, Expediente Entrenador, Dashboard Visual AM) y exportación CSV con RBAC.
"""

from datetime import date, timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from training.analytics import analyze_bioimpedance, get_athlete_sport_metrics
from training.models import MMATriageProfile
from users.models import AthleteProfile, AthleteProgressLog, TrainerProfile

User = get_user_model()


class BioimpedanceAnalyticsAndViewsTests(TestCase):
    def setUp(self):
        self.trainer_user = User.objects.create_user(
            email="coach.bia@entreno.test",
            password="Password123!",
            first_name="Marta",
            last_name="Coach",
        )
        self.trainer = TrainerProfile.objects.create(user=self.trainer_user)

        self.other_trainer_user = User.objects.create_user(
            email="other.bia@entreno.test",
            password="Password123!",
            first_name="Intruso",
            last_name="Coach",
        )
        self.other_trainer = TrainerProfile.objects.create(user=self.other_trainer_user)

        self.athlete_user = User.objects.create_user(
            email="athlete.bia@entreno.test",
            password="Password123!",
            first_name="Diego",
            last_name="Navarro",
        )
        self.athlete = AthleteProfile.objects.create(
            user=self.athlete_user,
            assigned_trainer=self.trainer_user,
            sport="mma",
            weight=80.0,
            height=180.0,
            fat_percentage=14.0,
            lean_mass_percentage=81.5,
            water_percentage=60.0,
            bone_mass_kg=3.4,
            visceral_fat_level=5.0,
        )

    def test_empty_athlete_returns_safe_defaults(self):
        empty_user = User.objects.create_user(email="empty.bia@entreno.test", password="Password123!")
        empty_profile = AthleteProfile.objects.create(user=empty_user)
        result = analyze_bioimpedance(empty_profile)

        self.assertFalse(result["has_data"])
        self.assertIsNone(result["overall_score"])
        self.assertIsNone(result["health_score"])
        self.assertIsNone(result["fitness_score"])
        self.assertEqual(result["recorded_params_count"], 0)
        self.assertEqual(result["data_completeness_pct"], 0)
        self.assertEqual(result["alerts"], [])

    def test_partial_data_renormalizes_scores_and_tracks_completeness(self):
        partial_user = User.objects.create_user(email="partial.bia@entreno.test", password="Password123!")
        partial_profile = AthleteProfile.objects.create(
            user=partial_user,
            weight=75.0,
            height=175.0,
            fat_percentage=15.0,
            lean_mass_percentage=80.0,
        )
        result = analyze_bioimpedance(partial_profile)
        self.assertTrue(result["has_data"])
        self.assertEqual(result["recorded_params_count"], 2)
        self.assertEqual(result["data_completeness_pct"], 40)
        self.assertIsNotNone(result["health_score"])
        self.assertIsNotNone(result["fitness_score"])
        self.assertGreaterEqual(result["overall_score"], 90.0)

    def test_complete_bioimpedance_derived_indices_and_healthy_vs_risk_scores(self):
        bio_optimal = analyze_bioimpedance(self.athlete, max_1rm_records={"Sentadilla": 150.0})
        snap = bio_optimal["snapshot"]

        self.assertEqual(bio_optimal["recorded_params_count"], 5)
        self.assertEqual(bio_optimal["data_completeness_pct"], 100)
        # IMC = 80 / 1.8^2 = 24.7
        self.assertAlmostEqual(snap["bmi"], 24.7, places=1)
        # Grasa = 80 * 0.14 = 11.2 kg; Magra = 80 * 0.815 = 65.2 kg
        self.assertAlmostEqual(snap["fat_mass_kg"], 11.2, places=1)
        self.assertAlmostEqual(snap["lean_mass_kg"], 65.2, places=1)
        # FFMI = 65.2 / 3.24 = 20.1
        self.assertAlmostEqual(snap["ffmi"], 20.1, places=1)
        # Agua = 80 * 0.60 = 48.0 L
        self.assertAlmostEqual(snap["water_liters"], 48.0, places=1)
        # Hidratación FFM = 48.0 / (80 - 11.2) * 100 = 69.8%
        self.assertAlmostEqual(snap["lean_hydration_ratio"], 69.8, places=1)
        # Masa ósea % = 3.4 / 80 * 100 = 4.25%
        self.assertAlmostEqual(snap["bone_mass_percentage"], 4.25, places=2)
        # Fuerza relativa = 150 / 65.2 = 2.30
        self.assertAlmostEqual(snap["relative_strength_per_lean_kg"], 2.30, places=2)
        self.assertGreaterEqual(bio_optimal["overall_score"], 90.0)

        # Perfil de riesgo (deshidratación + grasa visceral alta + masa ósea baja)
        risk_user = User.objects.create_user(email="risk.bia@entreno.test", password="Password123!")
        risk_profile = AthleteProfile.objects.create(
            user=risk_user,
            weight=95.0,
            height=175.0,
            fat_percentage=32.0,
            lean_mass_percentage=60.0,
            water_percentage=43.0,
            bone_mass_kg=2.1,
            visceral_fat_level=17.0,
        )
        bio_risk = analyze_bioimpedance(risk_profile)
        self.assertLess(bio_risk["health_score"], 40.0)
        self.assertLess(bio_risk["fitness_score"], 45.0)
        self.assertLess(bio_risk["overall_score"], 45.0)

        alert_titles = [a["title"] for a in bio_risk["alerts"]]
        self.assertTrue(any("deshidratación" in t.lower() for t in alert_titles))
        self.assertTrue(any("visceral" in t.lower() for t in alert_titles))
        self.assertTrue(any("ósea" in t.lower() for t in alert_titles))

    def test_longitudinal_statistics_and_recomposition_and_water_drop_alerts(self):
        d1 = date.today() - timedelta(days=21)
        d2 = date.today() - timedelta(days=14)
        d3 = date.today() - timedelta(days=7)
        d4 = date.today()

        AthleteProgressLog.objects.create(
            athlete=self.athlete, date=d1, weight=82.0,
            fat_percentage=16.0, lean_mass_percentage=79.5,
            water_percentage=58.0, bone_mass_kg=3.35, visceral_fat_level=7.0,
        )
        AthleteProgressLog.objects.create(
            athlete=self.athlete, date=d2, weight=81.2,
            fat_percentage=15.4, lean_mass_percentage=80.1,
            water_percentage=59.0, bone_mass_kg=3.38, visceral_fat_level=6.5,
        )
        AthleteProgressLog.objects.create(
            athlete=self.athlete, date=d3, weight=80.5,
            fat_percentage=14.8, lean_mass_percentage=80.8,
            water_percentage=59.5, bone_mass_kg=3.40, visceral_fat_level=6.0,
        )
        AthleteProgressLog.objects.create(
            athlete=self.athlete, date=d4, weight=79.6,
            fat_percentage=14.0, lean_mass_percentage=81.5,
            water_percentage=57.5, bone_mass_kg=3.42, visceral_fat_level=5.5,
        )

        bio = analyze_bioimpedance(self.athlete)
        self.assertEqual(bio["logs_count"], 4)
        self.assertEqual(len(bio["series"]), 4)

        w_trend = bio["trends"]["weight"]
        self.assertEqual(w_trend["min"], 79.6)
        self.assertEqual(w_trend["max"], 82.0)
        self.assertAlmostEqual(w_trend["delta_total"], -2.4, places=2)
        self.assertLess(w_trend["slope_per_week"], 0)
        self.assertGreater(w_trend["std_dev"], 0)

        visc_trend = bio["trends"]["visceral_fat_level"]
        self.assertAlmostEqual(visc_trend["delta_total"], -1.5, places=2)
        self.assertLess(visc_trend["slope_per_week"], 0)

        # Entre d3 y d4: peso bajó 0.9 kg y agua bajó 2.0% -> alerta pérdida hídrica + caída hidratación + recomposición
        titles = [a["title"] for a in bio["alerts"]]
        self.assertTrue(any("Recomposición corporal positiva" in t for t in titles))
        self.assertTrue(any("pérdida hídrica" in t for t in titles))

    def test_trainer_edit_and_triage_preserve_bioimpedance(self):
        self.client.force_login(self.trainer_user)
        url = reverse("training:trainer_athlete_edit", kwargs={"pk": self.athlete.pk})
        resp = self.client.post(url, {
            "first_name": "Diego",
            "last_name": "Navarro",
            "email": self.athlete_user.email,
            "sport": "mma",
            "experience_level": "avanzado",
            "training_goal": "potencia_explosiva",
            "weight": "79.50",
            "height": "180.00",
            "fat_percentage": "13.50",
            "lean_mass_percentage": "82.00",
            "water_percentage": "61.00",
            "bone_mass_kg": "3.45",
            "visceral_fat_level": "4.5",
        })
        self.assertEqual(resp.status_code, 302)
        self.athlete.refresh_from_db()
        log = AthleteProgressLog.objects.get(athlete=self.athlete, date=date.today())
        self.assertEqual(float(log.water_percentage), 61.0)
        self.assertEqual(float(log.bone_mass_kg), 3.45)
        self.assertEqual(float(log.visceral_fat_level), 4.5)

        # Triage submission sincronizando peso en ayunas debe conservar agua/hueso/visceral
        triage = MMATriageProfile.objects.create(
            athlete=self.athlete,
            fasting_weight_kg=79.10,
        )
        triage.submit_by_athlete()
        log.refresh_from_db()
        self.assertEqual(float(log.weight), 79.1)
        self.assertEqual(float(log.water_percentage), 61.0)
        self.assertEqual(float(log.bone_mass_kg), 3.45)
        self.assertEqual(float(log.visceral_fat_level), 4.5)

    def test_views_and_bioimpedance_csv_export_with_rbac(self):
        AthleteProgressLog.objects.create(
            athlete=self.athlete,
            date=date.today(),
            weight=80.0,
            fat_percentage=14.0,
            lean_mass_percentage=81.5,
            water_percentage=60.0,
            bone_mass_kg=3.40,
            visceral_fat_level=5.0,
        )

        # 1. Panel deportista
        self.client.force_login(self.athlete_user)
        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, "Análisis Estadístico de Forma Física y Salud")
        self.assertContains(home_resp, "bioimpedanceHealthChart")
        self.assertContains(home_resp, "Masa Ósea (Esqueleto)")
        self.assertContains(home_resp, "Grasa Visceral")

        # 2. Expediente entrenador y Dashboard Visual AM
        self.client.force_login(self.trainer_user)
        detail_resp = self.client.get(reverse("training:athlete_detail", kwargs={"pk": self.athlete.pk}))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "Ficha Corporal y Bioimpedancia")
        self.assertContains(detail_resp, "Esqueleto")
        self.assertContains(detail_resp, "Grasa Visceral")

        dash_resp = self.client.get(reverse("training:am_visual_dashboard", kwargs={"pk": self.athlete.pk}))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, "Telemetría de Bioimpedancia: Salud Metabólica y Forma Física")
        self.assertContains(dash_resp, "amBioimpedanceChart")

        # 3. Export CSV bioimpedancia (entrenador asignado y propio atleta -> 200)
        csv_url = reverse("training:export_bioimpedance_csv", kwargs={"pk": self.athlete.pk})
        csv_resp = self.client.get(csv_url)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        csv_text = csv_resp.content.decode("utf-8-sig")
        self.assertIn("Agua_pct", csv_text)
        self.assertIn("Masa_Osea_kg", csv_text)
        self.assertIn("Grasa_Visceral", csv_text)
        self.assertIn("Indice_Salud", csv_text)
        self.assertIn("Indice_Forma_Fisica", csv_text)

        self.client.force_login(self.athlete_user)
        self.assertEqual(self.client.get(csv_url).status_code, 200)

        # 4. Entrenador ajeno -> 404
        self.client.force_login(self.other_trainer_user)
        self.assertEqual(self.client.get(csv_url).status_code, 404)
