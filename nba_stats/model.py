"""Modelos seleccionados en validación; prueba posterior sin reajuste."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from nba_stats.features import tables
from nba_stats.schema import STATS


class Rolling:
    def __init__(self, scope, target):
        self.scope, self.target = scope, target

    def fit(self, x, y, sample_weight=None):
        self.mean = float(np.average(y, weights=sample_weight))
        return self

    def predict(self, x):
        if self.scope == "players":
            col = "f_minutes" if self.target == "minutes" else "f_player_" + self.target
            return x[col].fillna(self.mean).to_numpy()
        own = x["f_own_" + self.target].fillna(self.mean)
        other = x["f_opp_against_" + self.target].fillna(self.mean)
        return ((own + other) / 2).to_numpy()


@dataclass
class CountModel:
    estimator: object
    columns: list
    name: str
    residuals: np.ndarray
    total_residuals: np.ndarray | None = None
    margin_residuals: np.ndarray | None = None

    def predict(self, frame):
        return np.maximum(0, self.estimator.predict(frame[self.columns]))

    def estimate(self, frame, line=None):
        p = float(self.predict(frame)[0])
        r = float(np.quantile(np.abs(self.residuals), 0.8, method="higher"))
        out = {"mean": p, "low": max(0, float(np.floor(p - r))), "high": float(np.ceil(p + r))}
        if line is not None:
            out["over"] = float(
                (np.sum(np.maximum(0, p + self.residuals) > line) + 1) / (len(self.residuals) + 2)
            )
        return out


@dataclass
class Bundle:
    models: dict
    report: dict
    winner: object
    winner_columns: list
    winner_name: str


def wide(rows, cols):
    f = rows.pivot(index="game_id", columns="side", values=cols).sort_index()
    f.columns = [a + "_" + b for a, b in f.columns]
    return f


def result_labels(rows):
    p = rows.pivot(index="game_id", columns="side", values="points").sort_index()
    return (p.home > p.away).astype(int).to_numpy()


def win_probability(bundle, rows):
    if bundle.winner_name == "elo":
        return elo_probability(rows)
    return bundle.winner.predict_proba(wide(rows, bundle.winner_columns))[:, 1]


def elo_probability(rows):
    home = rows.loc[rows.side.eq("home")].set_index("game_id").sort_index()
    return (1 / (1 + 10 ** (-(home.f_elo + 55) / 400))).to_numpy()


def count_metrics(truth, pred, residuals):
    r = float(np.quantile(np.abs(residuals), 0.8, method="higher"))
    low = np.maximum(0, np.floor(pred - r))
    high = np.ceil(pred + r)
    return dict(
        n=len(truth),
        mae=float(mean_absolute_error(truth, pred)),
        coverage80=float(((truth >= low) & (truth <= high)).mean()),
        interval_width=float((high - low).mean()),
    )


@threadpool_limits.wrap(limits=2)
def train(store):
    teams, players, _ = tables(store)
    if teams.empty:
        raise ValueError("Descarga resultados NBA antes de entrenar.")
    days = teams.date.dt.floor("D").sort_values().unique()
    if len(days) < 60 or teams.game_id.nunique() < 180:
        raise ValueError("Se requieren al menos 180 partidos terminados y 60 fechas diferentes.")
    validation, test = map(pd.Timestamp, [days[int(len(days) * 0.6)], days[int(len(days) * 0.8)]])
    report = {
        "validation_start": validation.isoformat(),
        "test_start": test.isoformat(),
        "last_result": teams.date.max().isoformat(),
        "data_source": store.state("data_source", "unlabeled"),
        "pipeline_version": 2,
        "targets": {},
        "policy": "60/20/20 por fechas UTC. Parámetros aprendidos antes de validación. Variables previas con resultados de días anteriores y disponibilidad anterior al corte; NBA.com usa disponibilidad conservadora para partidos que cruzan medianoche.",
        "player_scope": "Solo actuaciones con minutos positivos; estimaciones condicionadas a que el jugador participe. No se evalúan ausencias ni DNP.",
    }
    models = {}
    fingerprint = hashlib.sha256((teams.to_json() + players.to_json()).encode()).hexdigest()
    for scope, frame in [("teams", teams), ("players", players)]:
        if frame.empty:
            continue
        for target in [*STATS] + (["minutes"] if scope == "players" else []):
            key = scope + ":" + target
            valid = frame.loc[frame[target].notna()].copy()
            if scope == "players":
                valid = valid.loc[valid.f_player_games.ge(5)]
            else:
                complete = valid.groupby("game_id").size()
                valid = valid.loc[valid.game_id.isin(complete[complete.eq(2)].index)]
            tr = valid.loc[(valid.date < validation) & (valid.available_at < validation)]
            va = valid.loc[
                (valid.date >= validation) & (valid.date < test) & (valid.available_at < test)
            ]
            te = valid.loc[valid.date >= test]
            sizes = {
                "train_rows": len(tr),
                "validation_rows": len(va),
                "test_rows": len(te),
                "test_games": te.game_id.nunique(),
            }
            if len(tr) < 120 or min(len(va), len(te)) < 40 or tr.game_id.nunique() < 40:
                report["targets"][key] = {
                    "active": False,
                    "reason": "Historial completo insuficiente en alguno de los cortes temporales.",
                    **sizes,
                }
                continue
            cols = [c for c in tr if c.startswith("f_") and tr[c].notna().any()]
            weights = np.exp2(-(tr.date.max() - tr.date).dt.total_seconds() / 86400 / 730)
            candidates = {
                "rolling": Rolling(scope, target),
                "ridge": make_pipeline(
                    SimpleImputer(strategy="median", add_indicator=True),
                    StandardScaler(),
                    Ridge(alpha=20),
                ),
                "boosting": HistGradientBoostingRegressor(
                    max_iter=100,
                    max_leaf_nodes=15,
                    min_samples_leaf=40,
                    l2_regularization=10,
                    learning_rate=0.05,
                    early_stopping=False,
                    random_state=42,
                ),
            }
            losses = {}
            for name, model in candidates.items():
                kw = (
                    {"ridge__sample_weight": weights}
                    if name == "ridge"
                    else {"sample_weight": weights}
                )
                model.fit(tr[cols], tr[target], **kw)
                losses[name] = float(
                    mean_absolute_error(va[target], np.maximum(0, model.predict(va[cols])))
                )
            selected = min(losses, key=losses.get)
            estimator = candidates[selected]
            vp = np.maximum(0, estimator.predict(va[cols]))
            residuals = va[target].to_numpy() - vp
            model = CountModel(estimator, cols, selected, residuals)
            pred = model.predict(te)
            baseline = np.maximum(0, candidates["rolling"].predict(te[cols]))
            base_va = np.maximum(0, candidates["rolling"].predict(va[cols]))
            item = {
                "active": True,
                "selected": selected,
                "validation_mae": losses,
                **sizes,
                "test": count_metrics(te[target].to_numpy(), pred, residuals),
                "baseline": count_metrics(
                    te[target].to_numpy(), baseline, va[target].to_numpy() - base_va
                ),
            }
            records = te[
                [
                    c
                    for c in ["date", "game_id", "team_id", "player_id", "player_name", "side"]
                    if c in te
                ]
            ].copy()
            records["actual"] = te[target]
            records["predicted"] = pred
            records["model_id"] = fingerprint[:16]
            store.replace(
                "backtest:" + key, json.loads(records.to_json(orient="records", date_format="iso"))
            )
            if scope == "players":
                records["error"] = np.abs(records.actual - records.predicted)
                per = records.groupby("player_id").agg(n=("error", "size"), mae=("error", "mean"))
                item["by_player"] = json.loads(per.to_json(orient="index"))
            if scope == "teams":
                val = va[["game_id", "side", target]].copy()
                val["predicted"] = vp
                errors = val[target] - val.predicted
                model.total_residuals = errors.groupby(val.game_id).sum().to_numpy()
                if target == "points":
                    pivot = pd.DataFrame(
                        {"game_id": val.game_id, "side": val.side, "error": errors}
                    ).pivot(index="game_id", columns="side", values="error")
                    model.margin_residuals = (pivot.home - pivot.away).to_numpy()
                totals = te[["game_id", target]].copy()
                totals["predicted"] = pred
                totals = totals.groupby("game_id")[[target, "predicted"]].sum()
                item["test"]["mae_total"] = float(
                    mean_absolute_error(totals[target], totals.predicted)
                )
            report["targets"][key] = item
            models[key] = model
    # Modelo independiente de ganador: jamás usar variables del mismo partido.
    tr = teams.loc[(teams.date < validation) & (teams.available_at < validation)]
    cols = [c for c in teams if c.startswith("f_") and tr[c].notna().any()]
    va = teams.loc[(teams.date >= validation) & (teams.date < test) & (teams.available_at < test)]
    te = teams.loc[teams.date >= test]
    candidate = make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        LogisticRegression(C=0.1, max_iter=2000),
    )
    candidate.fit(wide(tr, cols), result_labels(tr))
    vp = candidate.predict_proba(wide(va, cols))[:, 1]
    choice = (
        "logistic"
        if log_loss(result_labels(va), vp, labels=[0, 1])
        < log_loss(result_labels(va), elo_probability(va), labels=[0, 1])
        else "elo"
    )
    p = (
        candidate.predict_proba(wide(te, cols))[:, 1]
        if choice == "logistic"
        else elo_probability(te)
    )
    y = result_labels(te)
    report["winner"] = {
        "selected": choice,
        "n": len(y),
        "correct": int(((p >= 0.5) == y).sum()),
        "accuracy": float(accuracy_score(y, p >= 0.5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "baseline_accuracy": float(accuracy_score(y, elo_probability(te) >= 0.5)),
    }
    report["model_id"] = fingerprint[:16]
    win_rows = (
        te.loc[te.side.eq("home"), ["game_id", "date"]]
        .set_index("game_id")
        .sort_index()
        .reset_index()
    )
    win_rows["actual_home_win"] = y
    win_rows["home_probability"] = p
    win_rows["correct"] = (p >= 0.5) == y
    win_rows["model_id"] = fingerprint[:16]
    store.replace(
        "backtest:winner", json.loads(win_rows.to_json(orient="records", date_format="iso"))
    )
    return Bundle(models, report, candidate, cols, choice)
