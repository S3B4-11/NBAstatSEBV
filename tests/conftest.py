import numpy as np
import pandas as pd
import pytest

from nba_stats.model import train
from nba_stats.store import Store


def synthetic_data(store, days=210):
    rng = np.random.default_rng(42)
    games, players, boxes = [], [], []
    for i in range(days):
        for slot in range(2):
            h = (i + slot * 2) % 6
            a = (h + 1 + (i // 6) % 4) % 6
            mid = f"g{i:04d}{slot}"
            date = (
                pd.Timestamp.now(tz="UTC").floor("D")
                - pd.Timedelta(days=days)
                + pd.Timedelta(days=i, hours=slot * 2 + 18)
            ).isoformat()
            pts = {}
            by_team = {}
            for tid in [h, a]:
                sums = {
                    t: 0
                    for t in [
                        "points",
                        "rebounds",
                        "assists",
                        "threes",
                        "steals",
                        "blocks",
                        "turnovers",
                        "fouls",
                    ]
                }
                for j in range(6):
                    pid = f"p{tid}_{j}"
                    values = dict(
                        points=int(rng.poisson(15 + tid)),
                        rebounds=int(rng.poisson(5)),
                        assists=int(rng.poisson(4)),
                        threes=int(rng.poisson(2)),
                        steals=int(rng.poisson(1)),
                        blocks=int(rng.poisson(0.7)),
                        turnovers=int(rng.poisson(2)),
                        fouls=int(rng.poisson(2)),
                    )
                    for t, v in values.items():
                        sums[t] += v
                    players.append(
                        dict(
                            id=f"{mid}:{pid}",
                            game_id=mid,
                            player_id=pid,
                            player_name=f"Jugador de prueba {pid}",
                            team_id=str(tid),
                            date=date,
                            season=2023,
                            minutes=float(32 + rng.integers(-3, 4)),
                            played=True,
                            **values,
                        )
                    )
                pts[tid] = sums["points"]
                by_team[tid] = sums
                boxes.append(dict(id=f"{mid}:{tid}", game_id=mid, team_id=str(tid), **sums))
            if pts[h] == pts[a]:
                pts[h] += 1
            games.append(
                dict(
                    id=mid,
                    date=date,
                    season=2023,
                    stage=2,
                    status="FINISHED",
                    home=str(h),
                    away=str(a),
                    home_name=f"Equipo prueba {h}",
                    away_name=f"Equipo prueba {a}",
                    home_points=pts[h],
                    away_points=pts[a],
                    periods=4,
                )
            )
    store.upsert("games", games)
    store.upsert("players", players)
    store.upsert("boxes", boxes)
    return games, players, boxes


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    store = Store(tmp_path_factory.mktemp("training") / "nba.sqlite")
    synthetic_data(store)
    return store, train(store)
