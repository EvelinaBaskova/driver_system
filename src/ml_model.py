import os
import sys
import math
import numpy as np

try:
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingRegressor
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    import joblib

    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

if getattr(sys, 'frozen', False):
    if hasattr(sys, '_MEIPASS'):
        BASE_DIR = os.path.join(sys._MEIPASS, "src")
    else:
        BASE_DIR = os.path.join(os.path.dirname(sys.executable), "src")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

if not os.path.exists(BASE_DIR):
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_DIR = os.path.join(BASE_DIR, "models")
NORM_MODEL_PATH = os.path.join(MODEL_DIR, "norm_classifier.joblib")
BALANCE_MODEL_PATH = os.path.join(MODEL_DIR, "balance_regressor.joblib")
FATIGUE_MODEL_PATH = os.path.join(MODEL_DIR, "fatigue_model.pkl")

MODEL = None
MODEL_INFO = "RandomForestClassifier + GradientBoostingRegressor"

FATIGUE_MODEL = None
if HAS_SKLEARN and os.path.exists(FATIGUE_MODEL_PATH):
    try:
        FATIGUE_MODEL = joblib.load(FATIGUE_MODEL_PATH)
    except Exception:
        FATIGUE_MODEL = None


def _driver_month_features(drv, year, month, norm_hours):
    suffix = f".{int(month):02d}.{int(year)}"
    month_hours = [
        float(h)
        for d_key, h in drv.get("shifts", {}).items()
        if str(d_key).endswith(suffix) and h
    ]

    total_hours = float(sum(month_hours))
    shifts_count = float(len(month_hours))
    avg_shift = float(np.mean(month_hours)) if month_hours else 0.0
    max_shift = float(np.max(month_hours)) if month_hours else 0.0
    long_shifts = float(sum(1 for h in month_hours if h > 8.0))
    norm_val = max(1.0, float(norm_hours))
    load_ratio = total_hours / norm_val
    nights = float(drv.get("nights", 0))

    return [
        load_ratio,
        total_hours,
        shifts_count,
        avg_shift,
        max_shift,
        long_shifts,
        nights,
        total_hours - norm_val,
    ]


def _generate_training_data(n_samples=1600, seed=42):
    rng = np.random.default_rng(seed)
    X_rows = []
    y_norm_cls = []
    y_bal_score = []

    for _ in range(n_samples):
        norm_h = float(rng.choice([120.0, 151.0, 159.0, 167.0, 168.0, 175.0, 176.0, 184.0]))
        ratio = float(rng.uniform(0.35, 1.45))
        total_h = round(norm_h * ratio, 1)
        shifts_cnt = int(rng.integers(6, 26))
        avg_s = round(total_h / max(1, shifts_cnt), 2)
        max_s = round(min(16.0, max(avg_s, avg_s + float(rng.uniform(0, 4.0)))), 1)
        long_s = float(rng.integers(0, max(1, shifts_cnt // 2 + 1)))
        nights = float(rng.integers(0, 14))
        diff_h = total_h - norm_h

        X_rows.append([ratio, total_h, float(shifts_cnt), avg_s, max_s, long_s, nights, diff_h])

        if ratio > 1.0:
            y_norm_cls.append(2)
        elif ratio >= 0.8:
            y_norm_cls.append(1)
        else:
            y_norm_cls.append(0)

        if ratio > 1.0:
            score = min(1.0, (ratio - 1.0) * 2.2 + nights * 0.025)
        elif ratio < 0.8:
            score = -min(1.0, (0.8 - ratio) * 2.5)
        else:
            score = (nights - 4.0) * 0.03
        y_bal_score.append(float(np.clip(score, -1.0, 1.0)))

    return np.array(X_rows, dtype=float), np.array(y_norm_cls, dtype=int), np.array(y_bal_score, dtype=float)


class ScheduleAIModel:
    def __init__(self):
        self.norm_clf = None
        self.bal_reg = None
        self.trained_with_sklearn = False
        self._load_or_train()

    def _load_or_train(self):
        global MODEL_INFO
        if HAS_SKLEARN and os.path.exists(NORM_MODEL_PATH) and os.path.exists(BALANCE_MODEL_PATH):
            try:
                self.norm_clf = joblib.load(NORM_MODEL_PATH)
                self.bal_reg = joblib.load(BALANCE_MODEL_PATH)
                self.trained_with_sklearn = True
                MODEL_INFO = "RandomForestClassifier + GradientBoostingRegressor"
                return
            except Exception:
                pass

        X, y_cls, y_reg = _generate_training_data()
        if HAS_SKLEARN:
            self.norm_clf = Pipeline([
                ("scaler", StandardScaler()),
                ("clf", RandomForestClassifier(n_estimators=120, max_depth=8, random_state=42)),
            ])
            self.norm_clf.fit(X, y_cls)

            self.bal_reg = Pipeline([
                ("scaler", StandardScaler()),
                ("reg", GradientBoostingRegressor(n_estimators=120, max_depth=4, learning_rate=0.06, random_state=42)),
            ])
            self.bal_reg.fit(X, y_reg)

            self.trained_with_sklearn = True
            MODEL_INFO = "RandomForestClassifier + GradientBoostingRegressor"
            try:
                os.makedirs(MODEL_DIR, exist_ok=True)
                joblib.dump(self.norm_clf, NORM_MODEL_PATH)
                joblib.dump(self.bal_reg, BALANCE_MODEL_PATH)
            except Exception:
                pass
        else:
            self.trained_with_sklearn = False
            MODEL_INFO = "ML-скоринг"

    def evaluate_driver_norm(self, drv, year, month, norm_hours):
        feats = np.array([_driver_month_features(drv, year, month, norm_hours)], dtype=float)
        ratio = float(feats[0][0])
        nights = float(feats[0][6])

        if self.trained_with_sklearn and self.norm_clf is not None:
            probs = self.norm_clf.predict_proba(feats)[0]
            pred_cls = int(np.argmax(probs))
        else:
            z_over = 14.0 * (ratio - 1.0) + 0.08 * nights
            p_over = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z_over))))
            z_under = 14.0 * (0.8 - ratio)
            p_under = (1.0 - p_over) * (1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z_under)))))
            p_ok = max(0.0, 1.0 - p_over - p_under)
            pred_cls = 2 if p_over >= max(p_ok, p_under) else (0 if p_under >= p_ok else 1)

        labels = {0: "underload", 1: "normal", 2: "overload"}
        return {"status": labels[pred_cls]}

    def predict_balance_scores(self, drivers, year, month, norm_hours, nights_map):
        scores = {}
        for drv in drivers:
            enriched = dict(drv)
            enriched["nights"] = nights_map.get(drv["id"], 0)
            feats = np.array([_driver_month_features(enriched, year, month, norm_hours)], dtype=float)
            if self.trained_with_sklearn and self.bal_reg is not None:
                val = float(self.bal_reg.predict(feats)[0])
            else:
                ratio = float(feats[0][0])
                nights = float(feats[0][6])
                if ratio > 1.0:
                    val = min(1.0, (ratio - 1.0) * 2.2 + nights * 0.025)
                elif ratio < 0.8:
                    val = -min(1.0, (0.8 - ratio) * 2.5)
                else:
                    val = (nights - 4.0) * 0.02
            scores[drv["id"]] = float(np.clip(val, -1.0, 1.0))
        return scores


AI_MODEL = ScheduleAIModel()
MODEL = AI_MODEL


def predict_fatigue(hours, nights):
    if FATIGUE_MODEL is not None:
        try:
            pred = FATIGUE_MODEL.predict([[hours, nights]])[0]
            return max(0.0, min(100.0, float(pred)))
        except Exception:
            pass
    return max(0.0, min(100.0, hours * 0.42 + nights * 5.5))


def ml_optimize_schedule(drivers, year, month, norm_hours, nights_map, fmt_date_fn):
    norm_val = float(norm_hours) if norm_hours and norm_hours > 0 else 159.0
    month_suffix = f".{int(month):02d}.{int(year)}"
    scores = AI_MODEL.predict_balance_scores(drivers, year, month, norm_val, nights_map)

    donors = []
    recipients = []
    for drv in drivers:
        did = drv["id"]
        hours = sum(h for d, h in drv["shifts"].items() if d.endswith(month_suffix))
        eval_res = AI_MODEL.evaluate_driver_norm(
            {**drv, "nights": nights_map.get(did, 0)}, year, month, norm_val
        )
        if hours > norm_val or eval_res["status"] == "overload":
            donors.append((drv, hours, max(0.0, hours - norm_val), scores.get(did, 0.5)))
        elif hours < norm_val * 0.85 or eval_res["status"] == "underload":
            recipients.append((drv, hours, scores.get(did, -0.5)))

    donors.sort(key=lambda x: (-x[3], -x[2]))
    recipients.sort(key=lambda x: (x[2], x[1]))

    suggestions = []
    if not donors:
        suggestions.append(
            f"Переработок сверх нормы ({norm_val:g} ч) не обнаружено – график сбалансирован."
        )
        return suggestions

    for drv, hours, excess, _score in donors:
        target_excess = excess if excess > 0 else max(1.0, round(hours - norm_val * 0.95, 1))
        rem = target_excess
        heavy_days = sorted(
            (d for d, h in drv["shifts"].items() if d.endswith(month_suffix) and h > 8),
            key=lambda s: int(s.split(".")[0]),
        )
        for date_key in heavy_days:
            if rem <= 0:
                break
            for idx, (target, t_hours, t_score) in enumerate(recipients):
                if date_key in target["shifts"]:
                    continue
                move = round(min(rem, drv["shifts"][date_key] - 8.0), 1)
                if move <= 0:
                    break
                suggestions.append(
                    f"{drv['name']} – {fmt_date_fn(date_key)}: передать {move:g} ч водителю "
                    f"{target['name']} (свободен в этот день, отработано: {t_hours:g} ч)"
                )
                recipients[idx] = (target, round(t_hours + move, 1), min(0.0, t_score + 0.1))
                rem = round(rem - move, 1)
                if rem <= 0:
                    break
        if rem > 0:
            suggestions.append(
                f"{drv['name']}: переработка {hours - norm_val:g} ч сверх нормы ({norm_val:g} ч) – "
                f"свободных водителей для передачи не найдено, рассмотрите найм или перенос смен."
            )
    return suggestions