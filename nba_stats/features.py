"""Variables previas; nunca incorporar resultados de otros partidos del mismo día UTC."""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd

from nba_stats.schema import STATS


def avg(history, key, window=10, default=np.nan):
    values = [r[key] for r in list(history)[-window:] if pd.notna(r.get(key))]
    return float(np.mean(values)) if values else default


class History:
    def __init__(self):
        self.teams = defaultdict(lambda: deque(maxlen=30))
        self.players = defaultdict(lambda: deque(maxlen=30))
        self.elo = defaultdict(lambda: 1500.0)

    def team(self, own, other, date, home):
        a, b = self.teams[own], self.teams[other]
        out = {
            "f_home": float(home),
            "f_elo": self.elo[own] - self.elo[other],
            "f_games": len(a),
            "f_opp_games": len(b),
            "f_rest": min((date - a[-1]["date"]).days, 10) if a else 5,
            "f_opp_rest": min((date - b[-1]["date"]).days, 10) if b else 5,
        }
        for t in STATS:
            for name, h, key in [
                ("own", a, t),
                ("against", a, "against_" + t),
                ("opp", b, t),
                ("opp_against", b, "against_" + t),
            ]:
                out[f"f_{name}_{t}"] = avg(h, key)
        return out

    def player(self, pid, own, other, date, home):
        records = self.players[pid]
        out = self.team(own, other, date, home)
        out["f_player_games"] = len(records)
        out["f_player_rest"] = min((date - records[-1]["date"]).days, 60) if records else 10
        out["f_minutes"] = avg(records, "minutes")
        for t in STATS:
            out["f_player_" + t] = avg(records, t)
            out["f_player5_" + t] = avg(records, t, 5)
            rates = [
                r[t] / r["minutes"]
                for r in records
                if pd.notna(r.get(t)) and r.get("minutes", 0) > 3
            ]
            out["f_rate_" + t] = float(np.mean(rates[-10:])) if rates else np.nan
        return out

    def update(self, games, player_rows, boxes):
        for g in games:
            h, a = g["home"], g["away"]
            expected = 1 / (1 + 10 ** ((self.elo[a] - self.elo[h] - 55) / 400))
            delta = 20 * ((g["home_points"] > g["away_points"]) - expected)
            self.elo[h] += delta
            self.elo[a] -= delta
            for side, other in [("home", "away"), ("away", "home")]:
                item = {"date": g["date"], "points": g[side + "_points"]}
                box = boxes.get((g["id"], g[side]), {})
                opp = boxes.get((g["id"], g[other]), {})
                for t in STATS:
                    if t != "points":
                        item[t] = box.get(t, np.nan)
                    item["against_" + t] = (
                        g[other + "_points"] if t == "points" else opp.get(t, np.nan)
                    )
                self.teams[g[side]].append(item)
        for p in player_rows:
            if p.get("played") and pd.notna(p.get("minutes")) and p["minutes"] > 0:
                self.players[p["player_id"]].append(p)


def tables(store, cutoff=None, collect=True):
    games = store.frame("games")
    if games.empty:
        return pd.DataFrame(), pd.DataFrame(), History()
    games["date"] = pd.to_datetime(games.date, utc=True)
    games = games.loc[games.status.eq("FINISHED")]
    # NBA.com puede tener partidos que terminan después de medianoche UTC.
    # No dar por conocido el resultado solo porque el inicio fue ayer.
    legacy_available = games.date.dt.floor("D") + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    available = pd.to_datetime(games.get("outcome_available_at", legacy_available), utc=True)
    games["available_at"] = available.fillna(legacy_available)
    if cutoff is not None:
        boundary = pd.Timestamp(cutoff).floor("D")
        games = games.loc[(games.date < boundary) & (games.available_at < boundary)]
    players = store.frame("players")
    if not players.empty:
        players["date"] = pd.to_datetime(players.date, utc=True)
        players = players.loc[players.game_id.isin(games.id)]
    by_game = (
        {k: v.to_dict("records") for k, v in players.groupby("game_id")}
        if not players.empty
        else {}
    )
    box = store.frame("boxes")
    boxes = (
        {(r["game_id"], r["team_id"]): r for r in box.to_dict("records")} if not box.empty else {}
    )
    history = History()
    team_out, player_out = [], []
    if not collect:
        for _, day in games.sort_values(["date", "id"]).groupby(
            games.date.dt.floor("D"), sort=True
        ):
            records = day.to_dict("records")
            history.update(records, [p for g in records for p in by_game.get(g["id"], [])], boxes)
        return pd.DataFrame(), pd.DataFrame(), history
    pending = games.sort_values(["available_at", "date", "id"]).to_dict("records")
    cursor = 0
    for _, day in games.sort_values(["date", "id"]).groupby(games.date.dt.floor("D"), sort=True):
        # groupby on the sorted frame must use aligned indices (pandas aligns the day series).
        records = day.to_dict("records")
        released = []
        boundary = day.date.min().floor("D")
        while cursor < len(pending) and pending[cursor]["available_at"] < boundary:
            released.append(pending[cursor])
            cursor += 1
        history.update(released, [p for g in released for p in by_game.get(g["id"], [])], boxes)
        for g in records:
            for side, other in [("home", "away"), ("away", "home")]:
                row = dict(
                    game_id=g["id"],
                    date=g["date"],
                    available_at=g["available_at"],
                    team_id=g[side],
                    side=side,
                )
                row.update(history.team(g[side], g[other], g["date"], side == "home"))
                for t in STATS:
                    row[t] = (
                        g[side + "_points"]
                        if t == "points"
                        else boxes.get((g["id"], g[side]), {}).get(t, np.nan)
                    )
                team_out.append(row)
            for p in by_game.get(g["id"], []):
                if not p.get("played") or not pd.notna(p.get("minutes")) or p["minutes"] <= 0:
                    continue
                own = p["team_id"]
                other = g["away"] if own == g["home"] else g["home"]
                row = {
                    k: p.get(k)
                    for k in [
                        "game_id",
                        "date",
                        "player_id",
                        "player_name",
                        "team_id",
                        "minutes",
                        *STATS,
                    ]
                }
                row["available_at"] = g["available_at"]
                row.update(history.player(p["player_id"], own, other, g["date"], own == g["home"]))
                player_out.append(row)
    # Devolver también el historial completo para inspección/inferencia sin corte.
    released = pending[cursor:]
    history.update(released, [p for g in released for p in by_game.get(g["id"], [])], boxes)
    return pd.DataFrame(team_out), pd.DataFrame(player_out), history
