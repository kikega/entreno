import math
from datetime import date, timedelta
from django.utils import timezone
from django.db.models import Sum, Avg, F
from typing import Dict, Any, Optional, Tuple, List

def calculate_1rm_brzycki(weight_kg: float, reps: int) -> float:
    """
    Calcula la estimación de 1RM mediante la fórmula de Brzycki.
    """
    if reps <= 0 or weight_kg <= 0:
        return 0.0
    if reps == 1:
        return round(float(weight_kg), 2)
    # Brzycki formula: weight / (1.0278 - 0.0278 * reps)
    denom = 1.0278 - (0.0278 * reps)
    if denom <= 0:
        return round(float(weight_kg * 1.5), 2)
    return round(float(weight_kg) / denom, 2)


def calculate_srpe(duration_minutes: float, rpe: float) -> float:
    """
    Calcula la Carga Interna (sRPE = Duración en min * RPE).
    """
    if not duration_minutes or not rpe:
        return 0.0
    return round(float(duration_minutes) * float(rpe), 2)


# Categorías y patrones de movimiento con carga ponderada (aplican cálculos de 1RM / %carga relativa).
RM_BASED_CATEGORIES = {'fuerza', 'potencia', 'velocidad'}
RM_BASED_PATTERNS = {
    'empuje_horizontal', 'empuje_vertical', 'traccion_horizontal',
    'traccion_vertical', 'dominante_cadera', 'dominante_rodilla',
    'potencia_olimpica', 'isometria_agarre',
}


def is_rm_based_exercise(planned_exercise) -> bool:
    """
    Determina si un ejercicio (PlannedExercise) usa cargas con RM calculable.
    Se basa en la categoría y el patrón de movimiento del ejercicio base.
    """
    exercise = planned_exercise.exercise
    if exercise.category in RM_BASED_CATEGORIES:
        return True
    return exercise.movement_pattern in RM_BASED_PATTERNS


def estimate_1rm(weight_kg, reps) -> float:
    """Estima el 1RM de una serie vía Brzycki con conversión segura de tipos."""
    try:
        weight = float(weight_kg) if weight_kg is not None else 0.0
    except (ValueError, TypeError):
        weight = 0.0
    try:
        reps_i = int(reps or 0)
    except (ValueError, TypeError):
        reps_i = 0
    if weight <= 0 or reps_i <= 0:
        return 0.0
    return calculate_1rm_brzycki(weight, reps_i)


def pct_of_1rm(weight_kg, est_1rm) -> float:
    """Devuelve el % de la carga respecto al 1RM, redondeado a 1 decimal."""
    weight = float(weight_kg) if weight_kg is not None else 0.0
    if est_1rm and est_1rm > 0:
        return round((weight / est_1rm) * 100, 1)
    return 0.0


def exercise_1rm_evolution(athlete_profile, exclude_logged=None) -> Dict[str, list]:
    """
    Devuelve la evolución del mejor 1RM estimado por ejercicio a lo largo del tiempo.
    Formato: { 'nombre_ejercicio': [ {'date': '2026-01-01', '1rm': 120.0}, ... ] }
    Ordenado cronológicamente usando el mejor 1RM de cada ejercicio en cada sesión.
    """
    from training.models import LoggedSet

    qs = LoggedSet.objects.filter(
        logged_exercise__workout_session__athlete=athlete_profile
    )
    if exclude_logged:
        qs = qs.exclude(logged_exercise=exclude_logged)
    qs = qs.select_related(
        'logged_exercise__workout_session',
        'logged_exercise__planned_exercise__exercise',
    ).order_by('logged_exercise__workout_session__date_completed', 'set_number')

    # Acumular mejor 1RM por (ejercicio, sesión)
    best_by_key: Dict[tuple, dict] = {}
    for s in qs:
        planned = s.logged_exercise.planned_exercise
        if not is_rm_based_exercise(planned):
            continue
        est = estimate_1rm(s.weight_kg, s.reps)
        if est <= 0:
            continue
        session = s.logged_exercise.workout_session
        key = (planned.exercise.name, session.pk)
        meta = best_by_key.setdefault(key, {
            'date': session.date_completed.strftime('%Y-%m-%d'),
            'best': 0.0,
        })
        if est > meta['best']:
            meta['best'] = est

    # Agrupar por nombre en orden cronológico
    evolution: Dict[str, list] = {}
    for (name, _session_pk), meta in best_by_key.items():
        evolution.setdefault(name, []).append({'date': meta['date'], '1rm': round(meta['best'], 1)})
    for name in evolution:
        evolution[name].sort(key=lambda p: p['date'])
    return evolution


def calculate_acwr(athlete_profile, target_date=None) -> Dict[str, Any]:
    """
    Calcula la Relación Carga Aguda:Crónica (ACWR) para el deportista.
    - Carga Aguda: Suma de sRPE en los últimos 7 días.
    - Carga Crónica: Promedio semanal de sRPE en los últimos 28 días.
    - Ratio ACWR = Carga Aguda / Carga Crónica.
    - Zonas de Riesgo:
        - < 0.8: Carga baja (Riesgo de desacondicionamiento)
        - 0.8 - 1.3: Zona Óptima ("Sweet Spot")
        - 1.31 - 1.49: Carga Elevada
        - >= 1.5: Zona de Alto Riesgo de Lesión ("Danger Zone")
    """
    if target_date is None:
        target_date = timezone.now().date()

    from training.models import WorkoutSession

    date_7d_ago = target_date - timedelta(days=7)
    date_28d_ago = target_date - timedelta(days=28)

    sessions_7d = WorkoutSession.objects.filter(
        athlete=athlete_profile,
        date_completed__date__gte=date_7d_ago,
        date_completed__date__lte=target_date
    )

    sessions_28d = WorkoutSession.objects.filter(
        athlete=athlete_profile,
        date_completed__date__gte=date_28d_ago,
        date_completed__date__lte=target_date
    )

    acute_load = 0.0
    for s in sessions_7d:
        duration = s.duration_minutes or 45
        rpe = s.session_rpe or 7.0
        acute_load += calculate_srpe(duration, rpe)

    chronic_total = 0.0
    for s in sessions_28d:
        duration = s.duration_minutes or 45
        rpe = s.session_rpe or 7.0
        chronic_total += calculate_srpe(duration, rpe)

    # Promedio semanal en 28 días (4 semanas)
    chronic_load = chronic_total / 4.0 if chronic_total > 0 else 1.0

    acwr_ratio = round(acute_load / chronic_load, 2) if chronic_load > 0 else 1.0

    if acwr_ratio < 0.8:
        risk_status = 'bajo'
        status_label = 'Subentrenamiento (Desacondicionamiento)'
        status_color = 'amber'
    elif 0.8 <= acwr_ratio <= 1.3:
        risk_status = 'optimo'
        status_label = 'Zona Óptima de Carga (Sweet Spot)'
        status_color = 'emerald'
    elif 1.3 < acwr_ratio < 1.5:
        risk_status = 'elevado'
        status_label = 'Carga Elevada (Precaución)'
        status_color = 'orange'
    else:
        risk_status = 'alto'
        status_label = 'Alto Riesgo de Lesión (> 1.5 ACWR)'
        status_color = 'rose'

    return {
        'acute_load': round(acute_load, 1),
        'chronic_load': round(chronic_load, 1),
        'acwr_ratio': acwr_ratio,
        'risk_status': risk_status,
        'status_label': status_label,
        'status_color': status_color,
    }


def get_athlete_sport_metrics(athlete_profile) -> Dict[str, Any]:
    """
    Recopila métricas globales del deportista para el dashboard del entrenador y el deportista.
    """
    from training.models import LoggedSet, WorkoutSession

    acwr_data = calculate_acwr(athlete_profile)
    completed_sessions = WorkoutSession.objects.filter(athlete=athlete_profile).count()

    # Cálculo de Volumen Total acumulado (series * reps * weight)
    # select_related evita el problema de N+1 queries al iterar por cientos de series
    sets = (
        LoggedSet.objects
        .filter(logged_exercise__workout_session__athlete=athlete_profile)
        .select_related('logged_exercise__planned_exercise__exercise')
    )
    total_volume_kg = 0.0
    max_1rm_records = {}

    for s in sets:
        vol = float(s.weight_kg) * s.reps
        total_volume_kg += vol
        e_name = s.logged_exercise.planned_exercise.exercise.name
        est_1rm = calculate_1rm_brzycki(float(s.weight_kg), s.reps)
        if e_name not in max_1rm_records or est_1rm > max_1rm_records[e_name]:
            max_1rm_records[e_name] = est_1rm

    bioimpedance = analyze_bioimpedance(athlete_profile, max_1rm_records=max_1rm_records)

    return {
        'acwr': acwr_data,
        'completed_sessions': completed_sessions,
        'total_volume_kg': round(total_volume_kg, 1),
        'max_1rm_records': max_1rm_records,
        'bioimpedance': bioimpedance,
        'sport': athlete_profile.get_sport_display(),
        'experience_level': athlete_profile.get_experience_level_display(),
        'training_goal': athlete_profile.get_training_goal_display(),
    }


def build_am_historical_ledger(
    athlete_profile,
    block_id: Optional[int] = None,
    session_block: Optional[str] = None,
    pain_filter: Optional[str] = None,
    limit: Optional[int] = 200,
) -> list[Dict[str, Any]]:
    """
    Construye el `Registro_Historico` estructurado del Sistema AM (§4.4):
    Cada fila representa una serie real registrada (`LoggedSet`) o un ejercicio omitido
    por lesión (`pain_status='omitted_injury'`), incluyendo:
      - Fecha, Bloque del Macrociclo, Semana, Día, Bloque Concurrente (B1..B5)
      - Ejercicio Prescrito vs Ejercicio Ejecutado (Opción A / Opción B / Omitido)
      - Nivel del Semáforo de Disposición Diaria (1 a 5) y Esquema activo
      - Serie #, Peso (kg), Repeticiones, RPE Real, Tonelaje (kg), 1RM Brzycki (kg) y sRPE de sesión.
    """
    from training.models import LoggedExercise

    logged_qs = (
        LoggedExercise.objects
        .filter(workout_session__athlete=athlete_profile)
        .select_related(
            'workout_session__workout_plan__macrocycle_block',
            'planned_exercise__exercise',
            'substituted_exercise',
        )
        .prefetch_related('sets')
        .order_by('-workout_session__date_completed', 'planned_exercise__order', 'id')
    )

    if block_id:
        logged_qs = logged_qs.filter(
            workout_session__workout_plan__macrocycle_block_id=block_id
        )
    if pain_filter:
        logged_qs = logged_qs.filter(pain_status=pain_filter)

    ledger: list[Dict[str, Any]] = []
    for le in logged_qs:
        session = le.workout_session
        plan = session.workout_plan
        macro_block = plan.macrocycle_block if plan else None
        planned = le.planned_exercise
        eff_block = planned.effective_session_block if planned else ''

        if session_block and eff_block != session_block:
            continue

        prescribed_ex = planned.exercise if planned else None
        executed_ex = le.active_exercise
        session_srpe = calculate_srpe(session.duration_minutes or 0, float(session.session_rpe or 0))
        date_str = session.date_completed.strftime('%Y-%m-%d') if session.date_completed else ''

        sets_list = list(le.sets.all().order_by('set_number', 'id'))
        if sets_list:
            for s in sets_list:
                w_kg = round(float(s.weight_kg or 0.0), 1)
                reps_i = int(s.reps or 0)
                rpe_f = round(float(s.rpe or 0.0), 1) if s.rpe is not None else None
                tonnage = round(w_kg * reps_i, 1)
                est_1rm = calculate_1rm_brzycki(w_kg, reps_i) if w_kg > 0 and reps_i > 0 else 0.0
                ledger.append({
                    'date': date_str,
                    'session_id': session.id,
                    'plan_id': plan.id if plan else None,
                    'plan_name': plan.name if plan else '',
                    'block_title': macro_block.title if macro_block else 'Plan Independiente',
                    'block_number': macro_block.block_number if macro_block else None,
                    'week_number': plan.week_number if plan else None,
                    'day_number': plan.day_number if plan else None,
                    'session_block': eff_block or 'General',
                    'session_block_short': planned.session_block_short if planned else 'GEN',
                    'prescribed_exercise': prescribed_ex.name if prescribed_ex else '',
                    'executed_exercise': executed_ex.name if executed_ex else '',
                    'pain_status': le.pain_status,
                    'pain_status_label': le.get_pain_status_display(),
                    'readiness_level': session.readiness_level,
                    'readiness_scheme': session.readiness_scheme,
                    'set_number': s.set_number,
                    'weight_kg': w_kg,
                    'reps': reps_i,
                    'rpe': rpe_f,
                    'tonnage_kg': tonnage,
                    'est_1rm_kg': est_1rm,
                    'session_srpe': session_srpe,
                })
        elif le.pain_status == 'omitted_injury':
            # Registrar explícitamente la omisión por lesión en el libro histórico
            ledger.append({
                'date': date_str,
                'session_id': session.id,
                'plan_id': plan.id if plan else None,
                'plan_name': plan.name if plan else '',
                'block_title': macro_block.title if macro_block else 'Plan Independiente',
                'block_number': macro_block.block_number if macro_block else None,
                'week_number': plan.week_number if plan else None,
                'day_number': plan.day_number if plan else None,
                'session_block': eff_block or 'General',
                'session_block_short': planned.session_block_short if planned else 'GEN',
                'prescribed_exercise': prescribed_ex.name if prescribed_ex else '',
                'executed_exercise': 'OMITIDO_POR_LESION',
                'pain_status': le.pain_status,
                'pain_status_label': 'OMITIDO_POR_LESION',
                'readiness_level': session.readiness_level,
                'readiness_scheme': session.readiness_scheme,
                'set_number': 0,
                'weight_kg': 0.0,
                'reps': 0,
                'rpe': None,
                'tonnage_kg': 0.0,
                'est_1rm_kg': 0.0,
                'session_srpe': session_srpe,
            })

        if limit and len(ledger) >= limit:
            return ledger[:limit]

    return ledger


def build_am_visual_dashboard(athlete_profile) -> Dict[str, Any]:
    """
    Construye el `Dashboard_Visual` integral del Sistema AM (§4.4 / Fase 6):
      1. KPIs globales (ACWR, Tonelaje Total, sRPE medio, % Disposición Verde, Alertas Articulares).
      2. Evolución semanal de Tonelaje (kg) y Carga Interna (sRPE) con barras normalizadas para gráfico SVG.
      3. Distribución del Semáforo de Disposición Diaria (Verde 3-5, Amarillo 2, Rojo 1).
      4. Telemetría del Árbol Autónomo de Dolor Articular (Normal, Opción A, Opción B, OMITIDO_POR_LESION).
      5. Evolución de 1RM Estimado (Brzycki) y Récords Personales por ejercicio.
      6. Progreso de adherencia por bloque del Macrociclo activo.
    """
    from training.models import LoggedExercise, Macrocycle, WorkoutSession

    sport_metrics = get_athlete_sport_metrics(athlete_profile)
    rm_evolution = exercise_1rm_evolution(athlete_profile)

    sessions = list(
        WorkoutSession.objects
        .filter(athlete=athlete_profile)
        .select_related('workout_plan__macrocycle_block')
        .order_by('date_completed', 'id')
    )

    readiness_counts = {
        'green': 0,   # Niveles 3, 4, 5
        'yellow': 0,  # Nivel 2 (Fatiga Moderada)
        'red': 0,     # Nivel 1 (Colapso Sistémico)
    }
    srpe_values = []
    weekly_buckets: Dict[str, Dict[str, Any]] = {}

    for s in sessions:
        lvl = int(s.readiness_level or 4)
        if lvl >= 3:
            readiness_counts['green'] += 1
        elif lvl == 2:
            readiness_counts['yellow'] += 1
        else:
            readiness_counts['red'] += 1

        srpe = calculate_srpe(s.duration_minutes or 45, float(s.session_rpe or 7.0))
        srpe_values.append(srpe)

        plan = s.workout_plan
        if plan and plan.macrocycle_block_id and plan.week_number:
            w_key = f"B{plan.macrocycle_block.block_number}·S{plan.week_number}"
            w_label = f"Bloque {plan.macrocycle_block.block_number} · Semana {plan.week_number}"
        else:
            iso_year, iso_week, _ = s.date_completed.isocalendar()
            w_key = f"{iso_year}-W{iso_week:02d}"
            w_label = f"Sem {iso_week} ({iso_year})"

        bucket = weekly_buckets.setdefault(w_key, {
            'key': w_key,
            'label': w_label,
            'srpe_total': 0.0,
            'tonnage_kg': 0.0,
            'sessions_count': 0,
        })
        bucket['srpe_total'] = round(bucket['srpe_total'] + srpe, 1)
        bucket['sessions_count'] += 1

    # Tonelaje y telemetría articular desde LoggedExercise / LoggedSet
    logged_exercises = list(
        LoggedExercise.objects
        .filter(workout_session__athlete=athlete_profile)
        .select_related(
            'workout_session__workout_plan__macrocycle_block',
            'planned_exercise__exercise',
            'substituted_exercise',
        )
        .prefetch_related('sets')
    )

    pain_counts = {
        'normal': 0,
        'option_a': 0,
        'option_b': 0,
        'omitted_injury': 0,
    }
    pain_incidents = []
    tonnage_by_block_code: Dict[str, float] = {
        'B1_Movilidad': 0.0,
        'B2_Velocidad': 0.0,
        'B3_Potencia': 0.0,
        'B4_Principal': 0.0,
        'B4_Accesorio': 0.0,
        'B5_Cardio': 0.0,
    }

    for le in logged_exercises:
        p_status = le.pain_status or 'normal'
        pain_counts[p_status] = pain_counts.get(p_status, 0) + 1
        s = le.workout_session
        plan = s.workout_plan
        eff_block = le.planned_exercise.effective_session_block if le.planned_exercise else ''

        if p_status != 'normal':
            pain_incidents.append({
                'date': s.date_completed.strftime('%Y-%m-%d') if s.date_completed else '',
                'prescribed_exercise': le.planned_exercise.exercise.name if le.planned_exercise else '',
                'active_exercise': le.active_exercise.name if le.active_exercise else '',
                'pain_status': p_status,
                'pain_status_label': le.get_pain_status_display(),
                'session_block': eff_block,
            })

        if plan and plan.macrocycle_block_id and plan.week_number:
            w_key = f"B{plan.macrocycle_block.block_number}·S{plan.week_number}"
        else:
            iso_year, iso_week, _ = s.date_completed.isocalendar()
            w_key = f"{iso_year}-W{iso_week:02d}"

        ex_tonnage = 0.0
        for st in le.sets.all():
            ex_tonnage += float(st.weight_kg or 0.0) * int(st.reps or 0)
        ex_tonnage = round(ex_tonnage, 1)

        if w_key in weekly_buckets:
            weekly_buckets[w_key]['tonnage_kg'] = round(
                weekly_buckets[w_key]['tonnage_kg'] + ex_tonnage, 1
            )
        if eff_block in tonnage_by_block_code:
            tonnage_by_block_code[eff_block] = round(
                tonnage_by_block_code[eff_block] + ex_tonnage, 1
            )

    weekly_series = list(weekly_buckets.values())[-8:]
    max_weekly_tonnage = max((w['tonnage_kg'] for w in weekly_series), default=0.0) or 1.0
    max_weekly_srpe = max((w['srpe_total'] for w in weekly_series), default=0.0) or 1.0
    for w in weekly_series:
        w['tonnage_pct'] = max(6, int(round((w['tonnage_kg'] / max_weekly_tonnage) * 100))) if w['tonnage_kg'] > 0 else 0
        w['srpe_pct'] = max(6, int(round((w['srpe_total'] / max_weekly_srpe) * 100))) if w['srpe_total'] > 0 else 0

    total_sessions_count = len(sessions)
    green_readiness_pct = (
        round((readiness_counts['green'] / total_sessions_count) * 100, 1)
        if total_sessions_count > 0
        else 100.0
    )
    avg_srpe = round(sum(srpe_values) / len(srpe_values), 1) if srpe_values else 0.0

    # Adherencia por bloques del Macrociclo activo
    active_macrocycle = (
        Macrocycle.objects.filter(athlete=athlete_profile, is_active=True)
        .prefetch_related('blocks__workout_plans')
        .order_by('-created_at')
        .first()
    )
    macrocycle_adherence = []
    if active_macrocycle:
        for blk in active_macrocycle.blocks.all().order_by('block_number'):
            plans = list(blk.workout_plans.all())
            total_p = len(plans)
            comp_p = sum(1 for p in plans if p.is_completed)
            pct = int(round((comp_p / total_p) * 100)) if total_p > 0 else 0
            macrocycle_adherence.append({
                'block': blk,
                'total_plans': total_p,
                'completed_plans': comp_p,
                'adherence_pct': pct,
            })

    # Récords 1RM ordenados de mayor a menor
    pr_table = [
        {'exercise_name': name, 'max_1rm_kg': round(val, 1)}
        for name, val in sorted(
            sport_metrics['max_1rm_records'].items(),
            key=lambda kv: kv[1],
            reverse=True,
        )
    ]

    return {
        'metrics': sport_metrics,
        'acwr': sport_metrics['acwr'],
        'bioimpedance': sport_metrics['bioimpedance'],
        'total_sessions': total_sessions_count,
        'avg_srpe': avg_srpe,
        'green_readiness_pct': green_readiness_pct,
        'readiness_counts': readiness_counts,
        'pain_counts': pain_counts,
        'pain_Swap_total': pain_counts['option_a'] + pain_counts['option_b'] + pain_counts['omitted_injury'],
        'pain_incidents': pain_incidents[:15],
        'weekly_series': weekly_series,
        'tonnage_by_block': tonnage_by_block_code,
        'rm_evolution': rm_evolution,
        'pr_table': pr_table,
        'active_macrocycle': active_macrocycle,
        'macrocycle_adherence': macrocycle_adherence,
    }


# ==============================================================================
# MOTOR DE ANÁLISIS ESTADÍSTICO DE BIOIMPEDANCIA (SALUD Y FORMA FÍSICA)
# ==============================================================================

_MONTH_LABELS_ES = [
    'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun',
    'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic',
]


def _safe_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _bone_mass_reference_band(weight_kg: Optional[float]) -> Tuple[float, float]:
    """
    Devuelve el rango clínico de referencia de masa ósea (kg) ajustado por peso corporal
    según bandas estándar de bioimpedancia (Tanita / BIA clínica).
    """
    if weight_kg is None or weight_kg <= 0:
        return (2.3, 3.6)
    if weight_kg < 50.0:
        return (1.8, 2.6)
    if weight_kg <= 75.0:
        return (2.3, 3.4)
    return (2.9, 4.3)


def _linear_slope_per_week(points: List[Tuple[date, float]]) -> Optional[float]:
    """
    Calcula la pendiente lineal por mínimos cuadrados ordinarios (OLS) expresada en
    unidades por semana (7 días). Devuelve None si hay menos de 2 fechas distintas.
    """
    if len(points) < 2:
        return None
    t0 = points[0][0]
    xs = [(dt - t0).days / 7.0 for dt, _ in points]
    ys = [v for _, v in points]
    if xs[-1] - xs[0] <= 0:
        return None
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 1e-12:
        return None
    numer = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return round(numer / denom, 2)


def _metric_series_stats(points: List[Tuple[date, float]]) -> Dict[str, Any]:
    """
    Calcula estadísticas descriptivas y longitudinales sobre una serie cronológica
    de mediciones (media, mín, máx, desviación estándar poblacional, deltas y pendiente semanal).
    """
    if not points:
        return {
            'count': 0,
            'latest': None,
            'previous': None,
            'min': None,
            'max': None,
            'mean': None,
            'std_dev': None,
            'delta_last': None,
            'delta_total': None,
            'slope_per_week': None,
        }
    vals = [v for _, v in points]
    n = len(vals)
    mean_v = sum(vals) / n
    std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vals) / n) if n >= 2 else 0.0
    latest = vals[-1]
    previous = vals[-2] if n >= 2 else None
    delta_last = round(latest - previous, 2) if previous is not None else None
    delta_total = round(latest - vals[0], 2) if n >= 2 else None
    return {
        'count': n,
        'latest': round(latest, 2),
        'previous': round(previous, 2) if previous is not None else None,
        'min': round(min(vals), 2),
        'max': round(max(vals), 2),
        'mean': round(mean_v, 2),
        'std_dev': round(std_v, 2),
        'delta_last': delta_last,
        'delta_total': delta_total,
        'slope_per_week': _linear_slope_per_week(points),
    }


def _score_visceral_fat(val: Optional[float]) -> Dict[str, Any]:
    if val is None:
        return {
            'score': None,
            'status': 'sin_datos',
            'status_label': 'Sin datos',
            'color': 'slate',
            'reference_range': '1 – 9 óptimo',
        }
    if val <= 9.0:
        score = 100.0 if val <= 7.0 else (95.0 if val <= 8.0 else 90.0)
        return {
            'score': score,
            'status': 'optimo',
            'status_label': 'Óptimo · Riesgo bajo',
            'color': 'emerald',
            'reference_range': '1 – 9 óptimo',
        }
    if val <= 12.0:
        score = round(85.0 - ((val - 10.0) / 2.0) * 10.0, 1)
        return {
            'score': score,
            'status': 'aceptable',
            'status_label': 'Aceptable · Límite superior',
            'color': 'sky',
            'reference_range': '1 – 9 óptimo',
        }
    if val <= 15.0:
        score = round(60.0 - ((val - 13.0) / 2.0) * 15.0, 1)
        return {
            'score': score,
            'status': 'precaucion',
            'status_label': 'Elevado · Vigilar salud metabólica',
            'color': 'amber',
            'reference_range': '1 – 9 óptimo',
        }
    score = max(15.0, round(40.0 - (val - 16.0) * 2.5, 1))
    return {
        'score': score,
        'status': 'alerta',
        'status_label': 'Muy elevado · Riesgo alto',
        'color': 'rose',
        'reference_range': '1 – 9 óptimo',
    }


def _score_water_percentage(val: Optional[float]) -> Dict[str, Any]:
    if val is None:
        return {
            'score': None,
            'status': 'sin_datos',
            'status_label': 'Sin datos',
            'color': 'slate',
            'reference_range': '50% – 65% óptimo',
        }
    if 55.0 <= val <= 65.0:
        return {
            'score': 100.0,
            'status': 'optimo',
            'status_label': 'Hidratación óptima',
            'color': 'emerald',
            'reference_range': '50% – 65% óptimo',
        }
    if 50.0 <= val < 55.0:
        return {
            'score': 88.0,
            'status': 'optimo',
            'status_label': 'Hidratación saludable',
            'color': 'emerald',
            'reference_range': '50% – 65% óptimo',
        }
    if 65.0 < val <= 68.0:
        return {
            'score': 86.0,
            'status': 'aceptable',
            'status_label': 'Alta · Perfil atlético',
            'color': 'sky',
            'reference_range': '50% – 65% óptimo',
        }
    if 45.0 <= val < 50.0:
        return {
            'score': 58.0,
            'status': 'precaucion',
            'status_label': 'Hidratación baja',
            'color': 'amber',
            'reference_range': '50% – 65% óptimo',
        }
    if val > 68.0:
        return {
            'score': 68.0,
            'status': 'precaucion',
            'status_label': 'Muy alta · Vigilar retención',
            'color': 'amber',
            'reference_range': '50% – 65% óptimo',
        }
    return {
        'score': 28.0,
        'status': 'alerta',
        'status_label': 'Deshidratación · Alerta',
        'color': 'rose',
        'reference_range': '50% – 65% óptimo',
    }


def _score_fat_percentage(val: Optional[float]) -> Dict[str, Any]:
    if val is None:
        return {
            'score': None,
            'status': 'sin_datos',
            'status_label': 'Sin datos',
            'color': 'slate',
            'reference_range': '8% – 18% atlético',
        }
    if 8.0 <= val <= 18.0:
        return {
            'score': 100.0,
            'status': 'optimo',
            'status_label': 'Atlético / Óptimo',
            'color': 'emerald',
            'reference_range': '8% – 18% atlético',
        }
    if 6.0 <= val < 8.0 or 18.0 < val <= 22.0:
        return {
            'score': 85.0,
            'status': 'aceptable',
            'status_label': 'Saludable / Fitness',
            'color': 'sky',
            'reference_range': '8% – 18% atlético',
        }
    if val < 6.0:
        return {
            'score': 65.0,
            'status': 'precaucion',
            'status_label': 'Grasa esencial muy baja',
            'color': 'amber',
            'reference_range': '8% – 18% atlético',
        }
    if 22.0 < val <= 26.0:
        return {
            'score': 65.0,
            'status': 'precaucion',
            'status_label': 'Moderadamente elevada',
            'color': 'amber',
            'reference_range': '8% – 18% atlético',
        }
    if 26.0 < val <= 30.0:
        return {
            'score': 45.0,
            'status': 'precaucion',
            'status_label': 'Elevada · Sobrepeso lipídico',
            'color': 'amber',
            'reference_range': '8% – 18% atlético',
        }
    return {
        'score': 25.0,
        'status': 'alerta',
        'status_label': 'Alta · Riesgo metabólico',
        'color': 'rose',
        'reference_range': '8% – 18% atlético',
    }


def _score_lean_mass(val: Optional[float], ffmi: Optional[float] = None) -> Dict[str, Any]:
    if val is None:
        return {
            'score': None,
            'status': 'sin_datos',
            'status_label': 'Sin datos',
            'color': 'slate',
            'reference_range': '≥ 75% atlético',
        }
    if val >= 78.0:
        base_score = 100.0
        status = 'optimo'
        label = 'Alta · Desarrollo atlético'
        color = 'emerald'
    elif val >= 70.0:
        base_score = 86.0
        status = 'aceptable'
        label = 'Saludable / Sólida'
        color = 'sky'
    elif val >= 62.0:
        base_score = 65.0
        status = 'precaucion'
        label = 'Mejorable'
        color = 'amber'
    else:
        base_score = 42.0
        status = 'alerta'
        label = 'Baja · Priorizar fuerza'
        color = 'rose'

    if ffmi is not None and ffmi >= 20.0:
        base_score = min(100.0, base_score + 5.0)

    return {
        'score': base_score,
        'status': status,
        'status_label': label,
        'color': color,
        'reference_range': '≥ 75% atlético',
    }


def _score_bone_mass(val: Optional[float], weight_kg: Optional[float]) -> Dict[str, Any]:
    low_ref, high_ref = _bone_mass_reference_band(weight_kg)
    ref_text = f'{low_ref:.1f} – {high_ref:.1f} kg'
    if val is None:
        return {
            'score': None,
            'status': 'sin_datos',
            'status_label': 'Sin datos',
            'color': 'slate',
            'reference_range': ref_text,
            'low_ref': low_ref,
            'high_ref': high_ref,
        }
    if val > high_ref:
        return {
            'score': 100.0,
            'status': 'optimo',
            'status_label': 'Estructura ósea robusta',
            'color': 'emerald',
            'reference_range': ref_text,
            'low_ref': low_ref,
            'high_ref': high_ref,
        }
    if val >= low_ref:
        return {
            'score': 96.0,
            'status': 'optimo',
            'status_label': 'Densidad ósea óptima',
            'color': 'emerald',
            'reference_range': ref_text,
            'low_ref': low_ref,
            'high_ref': high_ref,
        }
    if val >= low_ref * 0.85:
        return {
            'score': 68.0,
            'status': 'precaucion',
            'status_label': 'Ligeramente baja',
            'color': 'amber',
            'reference_range': ref_text,
            'low_ref': low_ref,
            'high_ref': high_ref,
        }
    return {
        'score': 38.0,
        'status': 'alerta',
        'status_label': 'Masa ósea baja',
        'color': 'rose',
        'reference_range': ref_text,
        'low_ref': low_ref,
        'high_ref': high_ref,
    }


def _weighted_score(scores: Dict[str, Optional[float]], weights: Dict[str, float]) -> Optional[float]:
    """Calcula una media ponderada re-normalizando automáticamente los pesos disponibles."""
    total_weight = 0.0
    weighted_sum = 0.0
    for key, w in weights.items():
        val = scores.get(key)
        if val is not None:
            weighted_sum += val * w
            total_weight += w
    if total_weight <= 0:
        return None
    return round(weighted_sum / total_weight, 1)


def _classify_bmi(bmi: Optional[float]) -> str:
    if bmi is None:
        return 'Sin datos'
    if bmi < 18.5:
        return 'Bajo peso'
    if bmi < 25.0:
        return 'Normopeso'
    if bmi < 30.0:
        return 'Sobrepeso'
    return 'Obesidad'


def _classify_ffmi(ffmi: Optional[float]) -> str:
    if ffmi is None:
        return 'Sin datos'
    if ffmi < 17.5:
        return 'Bajo'
    if ffmi < 20.0:
        return 'Medio'
    if ffmi < 22.5:
        return 'Atlético'
    return 'Alto / Élite'


def _classify_overall_score(score: Optional[float]) -> Tuple[str, str]:
    if score is None:
        return ('Sin datos de bioimpedancia', 'slate')
    if score >= 85.0:
        return ('Óptimo / Élite', 'emerald')
    if score >= 70.0:
        return ('Bueno / Saludable', 'sky')
    if score >= 55.0:
        return ('Mejorable', 'amber')
    return ('Requiere Atención', 'rose')


def analyze_bioimpedance(
    athlete_profile,
    max_1rm_records: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Motor de análisis estadístico de bioimpedancia corporal para forma física y salud.
    Integra peso, altura, % grasa, % masa magra, % agua corporal, masa ósea (esqueleto en kg)
    y nivel de grasa visceral para calcular:
      - Snapshot actual e índices derivados (IMC, FFMI, agua en L, hidratación FFM,
        % masa ósea, ratios músculo/grasa y músculo/hueso, fuerza relativa por kg magro).
      - Clasificación clínica por parámetro y semáforo.
      - Índices compuestos ponderados (0–100): Salud Metabólica y Estructural,
        Forma Física Atlética e Índice Global (con re-normalización automática).
      - Estadísticas longitudinales (media, mín/máx, σ, deltas y tendencia lineal semanal).
      - Serie cronológica lista para gráficos y exportación CSV.
      - Alertas automáticas clínicas y deportivas.
    """
    logs = list(athlete_profile.progress_logs.all().order_by('date'))

    # Series por métrica (solo puntos no nulos)
    pts_weight: List[Tuple[date, float]] = []
    pts_fat: List[Tuple[date, float]] = []
    pts_lean: List[Tuple[date, float]] = []
    pts_water: List[Tuple[date, float]] = []
    pts_bone: List[Tuple[date, float]] = []
    pts_visceral: List[Tuple[date, float]] = []

    height_cm = _safe_float(athlete_profile.height)
    height_m = (height_cm / 100.0) if (height_cm and height_cm > 0) else None

    health_weights = {'visceral': 0.40, 'water': 0.25, 'bone': 0.20, 'fat': 0.15}
    fitness_weights = {'lean': 0.40, 'fat': 0.30, 'water': 0.20, 'bone': 0.10}

    series: List[Dict[str, Any]] = []
    for log in logs:
        w = _safe_float(log.weight)
        f = _safe_float(log.fat_percentage)
        l_pct = _safe_float(log.lean_mass_percentage)
        wat = _safe_float(log.water_percentage)
        b = _safe_float(log.bone_mass_kg)
        visc = _safe_float(log.visceral_fat_level)

        if w is not None:
            pts_weight.append((log.date, w))
        if f is not None:
            pts_fat.append((log.date, f))
        if l_pct is not None:
            pts_lean.append((log.date, l_pct))
        if wat is not None:
            pts_water.append((log.date, wat))
        if b is not None:
            pts_bone.append((log.date, b))
        if visc is not None:
            pts_visceral.append((log.date, visc))

        # Calcular índices derivados e scores históricos para cada fecha
        row_bmi = round(w / (height_m ** 2), 1) if (w and height_m) else None
        row_fat_kg = round(w * (f / 100.0), 2) if (w and f is not None) else None
        row_lean_kg = (
            round(w * (l_pct / 100.0), 2)
            if (w and l_pct is not None)
            else (round(w - row_fat_kg, 2) if (w and row_fat_kg is not None) else None)
        )
        row_ffmi = round(row_lean_kg / (height_m ** 2), 1) if (row_lean_kg and height_m) else None
        row_water_l = round(w * (wat / 100.0), 2) if (w and wat is not None) else None
        row_bone_pct = round((b / w) * 100.0, 2) if (w and b is not None and w > 0) else None

        row_scores = {
            'visceral': _score_visceral_fat(visc)['score'],
            'water': _score_water_percentage(wat)['score'],
            'fat': _score_fat_percentage(f)['score'],
            'lean': _score_lean_mass(l_pct, row_ffmi)['score'],
            'bone': _score_bone_mass(b, w)['score'],
        }
        row_health = _weighted_score(row_scores, health_weights)
        row_fitness = _weighted_score(row_scores, fitness_weights)

        series.append({
            'date': log.date.strftime('%Y-%m-%d'),
            'label': f"{log.date.day} {_MONTH_LABELS_ES[log.date.month - 1]}",
            'weight': round(w, 2) if w is not None else None,
            'bmi': row_bmi,
            'fat_percentage': round(f, 2) if f is not None else None,
            'fat_mass_kg': row_fat_kg,
            'lean_mass_percentage': round(l_pct, 2) if l_pct is not None else None,
            'lean_mass_kg': row_lean_kg,
            'ffmi': row_ffmi,
            'water_percentage': round(wat, 2) if wat is not None else None,
            'water_liters': row_water_l,
            'bone_mass_kg': round(b, 2) if b is not None else None,
            'bone_mass_percentage': row_bone_pct,
            'visceral_fat_level': round(visc, 1) if visc is not None else None,
            'health_score': row_health,
            'fitness_score': row_fitness,
        })

    # Snapshot actual: último valor registrado en logs, con fallback al perfil del atleta
    weight_kg = pts_weight[-1][1] if pts_weight else _safe_float(athlete_profile.weight)
    fat_pct = pts_fat[-1][1] if pts_fat else _safe_float(athlete_profile.fat_percentage)
    lean_pct = pts_lean[-1][1] if pts_lean else _safe_float(athlete_profile.lean_mass_percentage)
    water_pct = pts_water[-1][1] if pts_water else _safe_float(athlete_profile.water_percentage)
    bone_kg = pts_bone[-1][1] if pts_bone else _safe_float(athlete_profile.bone_mass_kg)
    visceral_lvl = pts_visceral[-1][1] if pts_visceral else _safe_float(athlete_profile.visceral_fat_level)

    # Cálculos derivados del snapshot actual
    bmi = round(weight_kg / (height_m ** 2), 1) if (weight_kg and height_m) else None
    fat_mass_kg = round(weight_kg * (fat_pct / 100.0), 2) if (weight_kg and fat_pct is not None) else None
    if weight_kg and lean_pct is not None:
        lean_mass_kg = round(weight_kg * (lean_pct / 100.0), 2)
    elif weight_kg and fat_mass_kg is not None:
        lean_mass_kg = round(weight_kg - fat_mass_kg, 2)
    else:
        lean_mass_kg = None

    ffmi = round(lean_mass_kg / (height_m ** 2), 1) if (lean_mass_kg and height_m) else None
    ffmi_normalized = round(ffmi + 6.1 * (1.8 - height_m), 1) if (ffmi is not None and height_m) else None
    water_liters = round(weight_kg * (water_pct / 100.0), 2) if (weight_kg and water_pct is not None) else None

    ffm_kg_for_hydration = (
        (weight_kg - fat_mass_kg)
        if (weight_kg and fat_mass_kg is not None and weight_kg > fat_mass_kg)
        else lean_mass_kg
    )
    lean_hydration_ratio = (
        round((water_liters / ffm_kg_for_hydration) * 100.0, 1)
        if (water_liters is not None and ffm_kg_for_hydration and ffm_kg_for_hydration > 0)
        else None
    )
    bone_mass_percentage = (
        round((bone_kg / weight_kg) * 100.0, 2)
        if (bone_kg is not None and weight_kg and weight_kg > 0)
        else None
    )
    muscle_to_fat_ratio = (
        round(lean_mass_kg / fat_mass_kg, 2)
        if (lean_mass_kg is not None and fat_mass_kg and fat_mass_kg > 0)
        else None
    )
    muscle_to_bone_ratio = (
        round(lean_mass_kg / bone_kg, 2)
        if (lean_mass_kg is not None and bone_kg and bone_kg > 0)
        else None
    )

    best_1rm = max(max_1rm_records.values(), default=0.0) if max_1rm_records else 0.0
    relative_strength_per_lean_kg = (
        round(best_1rm / lean_mass_kg, 2)
        if (best_1rm > 0 and lean_mass_kg and lean_mass_kg > 0)
        else None
    )

    # Clasificación y puntuación individual por parámetro
    fat_eval = _score_fat_percentage(fat_pct)
    lean_eval = _score_lean_mass(lean_pct, ffmi)
    water_eval = _score_water_percentage(water_pct)
    bone_eval = _score_bone_mass(bone_kg, weight_kg)
    visceral_eval = _score_visceral_fat(visceral_lvl)

    param_scores = {
        'fat': fat_eval['score'],
        'lean': lean_eval['score'],
        'water': water_eval['score'],
        'bone': bone_eval['score'],
        'visceral': visceral_eval['score'],
    }
    recorded_params_count = sum(1 for v in param_scores.values() if v is not None)
    data_completeness_pct = int(round((recorded_params_count / 5.0) * 100))

    health_score = _weighted_score(param_scores, health_weights)
    fitness_score = _weighted_score(param_scores, fitness_weights)
    if health_score is not None and fitness_score is not None:
        overall_score = round((health_score + fitness_score) / 2.0, 1)
    else:
        overall_score = health_score if health_score is not None else fitness_score

    overall_label, overall_color = _classify_overall_score(overall_score)
    health_label, health_color = _classify_overall_score(health_score)
    fitness_label, fitness_color = _classify_overall_score(fitness_score)

    # Estadísticas longitudinales
    trends = {
        'weight': _metric_series_stats(pts_weight),
        'fat_percentage': _metric_series_stats(pts_fat),
        'lean_mass_percentage': _metric_series_stats(pts_lean),
        'water_percentage': _metric_series_stats(pts_water),
        'bone_mass_kg': _metric_series_stats(pts_bone),
        'visceral_fat_level': _metric_series_stats(pts_visceral),
    }

    # Alertas clínicas y deportivas automáticas
    alerts: List[Dict[str, str]] = []
    if water_pct is not None and water_pct < 45.0:
        alerts.append({
            'level': 'rose',
            'title': 'Alerta de deshidratación severa',
            'message': f'Agua corporal en {water_pct:.1f}% (< 45%). Prioriza reposición hídrica y electrolitos antes de cargas intensas.',
        })
    elif water_pct is not None and water_pct < 50.0:
        alerts.append({
            'level': 'amber',
            'title': 'Hidratación por debajo del rango óptimo',
            'message': f'Agua corporal en {water_pct:.1f}% (óptimo 50–65%). Incrementa ingesta de agua para sostener rendimiento y recuperación.',
        })
    elif trends['water_percentage']['delta_last'] is not None and trends['water_percentage']['delta_last'] <= -2.0:
        alerts.append({
            'level': 'amber',
            'title': 'Caída rápida de hidratación',
            'message': f"El agua corporal descendió {abs(trends['water_percentage']['delta_last']):.1f}% respecto a la última medición.",
        })

    if visceral_lvl is not None and visceral_lvl >= 16.0:
        alerts.append({
            'level': 'rose',
            'title': 'Grasa visceral en zona de alto riesgo',
            'message': f'Nivel visceral {visceral_lvl:.1f} (≥ 16). Priorizar déficit calórico controlado, trabajo aeróbico y control clínico.',
        })
    elif visceral_lvl is not None and visceral_lvl >= 13.0:
        alerts.append({
            'level': 'amber',
            'title': 'Grasa visceral elevada',
            'message': f'Nivel visceral {visceral_lvl:.1f} (óptimo 1–9). Conviene reforzar acondicionamiento metabólico y calidad nutricional.',
        })

    low_bone_ref = bone_eval['low_ref']
    if bone_kg is not None and bone_kg < low_bone_ref:
        alerts.append({
            'level': 'amber' if bone_kg >= low_bone_ref * 0.85 else 'rose',
            'title': 'Masa ósea por debajo del rango esperado',
            'message': f'Esqueleto en {bone_kg:.2f} kg (referencia {bone_eval["reference_range"]} para tu peso). Refuerza fuerza con carga axial y revisa aporte de calcio y vitamina D.',
        })

    if (
        trends['weight']['delta_last'] is not None
        and trends['water_percentage']['delta_last'] is not None
        and trends['weight']['delta_last'] <= -0.8
        and trends['water_percentage']['delta_last'] <= -1.5
    ):
        alerts.append({
            'level': 'sky',
            'title': 'Descenso de peso asociado a pérdida hídrica',
            'message': (
                f"Bajaste {abs(trends['weight']['delta_last']):.1f} kg mientras el agua cayó "
                f"{abs(trends['water_percentage']['delta_last']):.1f}%. Gran parte de la variación puede ser deshidratación temporal."
            ),
        })

    if (
        trends['fat_percentage']['delta_last'] is not None
        and trends['lean_mass_percentage']['delta_last'] is not None
        and trends['fat_percentage']['delta_last'] < 0
        and trends['lean_mass_percentage']['delta_last'] >= 0
        and (water_pct is None or water_pct >= 50.0)
    ):
        alerts.append({
            'level': 'emerald',
            'title': 'Recomposición corporal positiva',
            'message': (
                f"Reducción de grasa ({trends['fat_percentage']['delta_last']:+.1f}%) con masa magra "
                f"({trends['lean_mass_percentage']['delta_last']:+.1f}%) y estado hídrico favorable."
            ),
        })

    if lean_hydration_ratio is not None and (lean_hydration_ratio < 68.0 or lean_hydration_ratio > 78.0):
        alerts.append({
            'level': 'amber',
            'title': 'Ratio de hidratación de masa magra atípico',
            'message': f'Hidratación de FFM en {lean_hydration_ratio:.1f}% (fisiológico 68–76%). Realiza las mediciones siempre en condiciones estandarizadas (ayunas).',
        })

    def _delta_direction(delta: Optional[float], lower_is_better: bool = False) -> Optional[str]:
        if delta is None or abs(delta) < 0.05:
            return 'estable' if delta is not None else None
        if lower_is_better:
            return 'mejorando' if delta < 0 else 'empeorando'
        return 'mejorando' if delta > 0 else 'empeorando'

    status_cards = {
        'fat': {
            'label': 'Grasa Corporal',
            'value': round(fat_pct, 1) if fat_pct is not None else None,
            'unit': '%',
            'secondary_text': f'{fat_mass_kg:.1f} kg de grasa' if fat_mass_kg is not None else 'Sin peso base',
            'delta': trends['fat_percentage']['delta_last'],
            'delta_direction': _delta_direction(trends['fat_percentage']['delta_last'], lower_is_better=True),
            **fat_eval,
        },
        'lean': {
            'label': 'Masa Magra / Músculo',
            'value': round(lean_pct, 1) if lean_pct is not None else None,
            'unit': '%',
            'secondary_text': (
                f'{lean_mass_kg:.1f} kg · FFMI {ffmi:.1f}'
                if (lean_mass_kg is not None and ffmi is not None)
                else (f'{lean_mass_kg:.1f} kg magros' if lean_mass_kg is not None else 'Sin peso base')
            ),
            'delta': trends['lean_mass_percentage']['delta_last'],
            'delta_direction': _delta_direction(trends['lean_mass_percentage']['delta_last'], lower_is_better=False),
            **lean_eval,
        },
        'water': {
            'label': 'Agua Corporal',
            'value': round(water_pct, 1) if water_pct is not None else None,
            'unit': '%',
            'secondary_text': (
                f'{water_liters:.1f} L · FFM {lean_hydration_ratio:.0f}%'
                if (water_liters is not None and lean_hydration_ratio is not None)
                else (f'{water_liters:.1f} L totales' if water_liters is not None else 'Hidratación corporal')
            ),
            'delta': trends['water_percentage']['delta_last'],
            'delta_direction': _delta_direction(trends['water_percentage']['delta_last'], lower_is_better=False),
            **water_eval,
        },
        'bone': {
            'label': 'Masa Ósea (Esqueleto)',
            'value': round(bone_kg, 2) if bone_kg is not None else None,
            'unit': 'kg',
            'secondary_text': f'{bone_mass_percentage:.1f}% del peso corporal' if bone_mass_percentage is not None else 'Soporte estructural',
            'delta': trends['bone_mass_kg']['delta_last'],
            'delta_direction': _delta_direction(trends['bone_mass_kg']['delta_last'], lower_is_better=False),
            **bone_eval,
        },
        'visceral': {
            'label': 'Grasa Visceral',
            'value': round(visceral_lvl, 1) if visceral_lvl is not None else None,
            'unit': 'niv.',
            'secondary_text': 'Escala metabólica 1–59',
            'delta': trends['visceral_fat_level']['delta_last'],
            'delta_direction': _delta_direction(trends['visceral_fat_level']['delta_last'], lower_is_better=True),
            **visceral_eval,
        },
    }

    has_data = any(
        v is not None for v in (weight_kg, fat_pct, lean_pct, water_pct, bone_kg, visceral_lvl)
    )

    return {
        'has_data': has_data,
        'logs_count': len(logs),
        'recorded_params_count': recorded_params_count,
        'data_completeness_pct': data_completeness_pct,
        'overall_score': overall_score,
        'overall_label': overall_label,
        'overall_color': overall_color,
        'health_score': health_score,
        'health_label': health_label,
        'health_color': health_color,
        'fitness_score': fitness_score,
        'fitness_label': fitness_label,
        'fitness_color': fitness_color,
        'snapshot': {
            'weight_kg': round(weight_kg, 2) if weight_kg is not None else None,
            'height_cm': round(height_cm, 1) if height_cm is not None else None,
            'bmi': bmi,
            'bmi_label': _classify_bmi(bmi),
            'fat_percentage': round(fat_pct, 2) if fat_pct is not None else None,
            'fat_mass_kg': fat_mass_kg,
            'lean_mass_percentage': round(lean_pct, 2) if lean_pct is not None else None,
            'lean_mass_kg': lean_mass_kg,
            'ffmi': ffmi,
            'ffmi_normalized': ffmi_normalized,
            'ffmi_label': _classify_ffmi(ffmi),
            'water_percentage': round(water_pct, 2) if water_pct is not None else None,
            'water_liters': water_liters,
            'lean_hydration_ratio': lean_hydration_ratio,
            'bone_mass_kg': round(bone_kg, 2) if bone_kg is not None else None,
            'bone_mass_percentage': bone_mass_percentage,
            'visceral_fat_level': round(visceral_lvl, 1) if visceral_lvl is not None else None,
            'muscle_to_fat_ratio': muscle_to_fat_ratio,
            'muscle_to_bone_ratio': muscle_to_bone_ratio,
            'relative_strength_per_lean_kg': relative_strength_per_lean_kg,
        },
        'status_cards': status_cards,
        'trends': trends,
        'series': series,
        'alerts': alerts,
    }

