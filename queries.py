"""Shared read-only queries for the PEL database, dashboard and CLI."""
import argparse
import json
from pathlib import Path

from database import DEFAULT_DB, connect
from import_stats import normalized


def read_rows(sql, parameters=(), db_path=DEFAULT_DB):
    with connect(db_path, readonly=True) as connection:
        return [dict(row) for row in connection.execute(sql, parameters)]


def list_events(year=None, db_path=DEFAULT_DB):
    return read_rows('''SELECT event_id,name,year,season,starts_at,ends_at FROM events
                        WHERE is_target=1 AND (? IS NULL OR year=?) ORDER BY starts_at DESC,event_id DESC''',
                     (year, year), db_path)


def list_metrics(db_path=DEFAULT_DB):
    return read_rows('SELECT * FROM metrics ORDER BY dimension,category,metric_id', db_path=db_path)


def list_teams(event_id=None, db_path=DEFAULT_DB):
    return read_rows('''SELECT DISTINCT team_id,historical_team_name AS name FROM v_player_seasons
                        WHERE (? IS NULL OR event_id=?) ORDER BY name,team_id''', (event_id,event_id), db_path)


def list_players(search='', db_path=DEFAULT_DB):
    term = normalized(search)
    return read_rows('''SELECT DISTINCT p.player_id,p.display_name FROM players p
                        JOIN player_identifiers i USING(player_id)
                        WHERE EXISTS(SELECT 1 FROM rosters r WHERE r.player_id=p.player_id AND r.is_active=1)
                        AND (?='' OR instr(p.player_id,?)>0 OR EXISTS(
                            SELECT 1 FROM player_aliases a WHERE a.player_id=p.player_id AND instr(a.alias_normalized,?)>0))
                        ORDER BY p.display_name,p.player_id''', (term,term,term), db_path)


def get_leaderboard(event_id, metric='general_kill_num', team=None, limit=20,
                    ascending=False, min_appearances=None, db_path=DEFAULT_DB):
    if metric not in {row['metric_id'] for row in list_metrics(db_path)}:
        raise ValueError('Unknown metric')
    if not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError('limit must be between 1 and 1000')
    direction = 'ASC' if ascending else 'DESC'
    return read_rows(f'''WITH filtered AS (
        SELECT s.*,r.appearances FROM v_player_stats s JOIN rosters r
        ON r.event_id=s.event_id AND r.source_player_id=s.source_player_id AND r.team_id=s.team_id
        WHERE s.event_id=? AND s.metric_id=? AND (? IS NULL OR s.team_id=?)
        AND (? IS NULL OR r.appearances>=?)
    ) SELECT *,CASE WHEN value IS NOT NULL THEN RANK() OVER(ORDER BY value IS NULL,value {direction}) END AS filtered_rank
      FROM filtered ORDER BY value IS NULL,value {direction},player_id,team_id LIMIT ?''',
                     (event_id,metric,team,team,min_appearances,min_appearances,limit), db_path)


def get_player_history(player_id, metric='general_kill_num', db_path=DEFAULT_DB):
    return player_history(player_id,metric,db_path)


def player_roster_history(player_id, db_path=DEFAULT_DB):
    return read_rows('''SELECT * FROM v_player_seasons WHERE player_id=? ORDER BY starts_at,event_id''',
                     (player_id,), db_path)


def compare_players(player_ids, events, metrics, db_path=DEFAULT_DB):
    player_ids, events, metrics = list(dict.fromkeys(player_ids)),list(dict.fromkeys(events)),list(dict.fromkeys(metrics))
    if not 2 <= len(player_ids) <= 4:
        raise ValueError('Choose two to four players')
    if not events or not metrics:
        return []
    if len(events)>50 or len(metrics)>30 or not set(metrics) <= {m['metric_id'] for m in list_metrics(db_path)}:
        raise ValueError('Invalid comparison scope')
    slots = lambda values: ','.join('?' for _ in values)
    return read_rows(f'''SELECT * FROM v_player_stats WHERE player_id IN ({slots(player_ids)})
                         AND event_id IN ({slots(events)}) AND metric_id IN ({slots(metrics)})
                         ORDER BY starts_at,player_id,team_id,metric_id''', (*player_ids,*events,*metrics),db_path)


def metric_population(event_id, metric, db_path=DEFAULT_DB):
    return get_leaderboard(event_id,metric,limit=1000,db_path=db_path)


def quality_data(db_path=DEFAULT_DB):
    return {
        'coverage':read_rows('''SELECT t.*,e.name AS event_name,e.starts_at,m.name AS metric_name
                               FROM collection_tasks t JOIN events e USING(event_id) JOIN metrics m USING(metric_id)
                               ORDER BY e.starts_at,t.metric_id''',db_path=db_path),
        'findings':read_rows('SELECT * FROM quality_findings ORDER BY severity,kind,event_id',db_path=db_path),
        'sources':read_rows('SELECT source_id,title,url,collected_at,raw_path,content_sha256 FROM sources ORDER BY collected_at DESC',db_path=db_path),
        'populations':read_rows('''SELECT event_id,event_name,starts_at,count(DISTINCT player_id) AS player_count
                                 FROM v_player_seasons GROUP BY event_id ORDER BY starts_at''',db_path=db_path)
    }


def find_players(term, db_path=DEFAULT_DB):
    with connect(db_path, readonly=True) as connection:
        return [dict(row) for row in connection.execute('''
            SELECT DISTINCT p.player_id,p.display_name,p.identity_status
            FROM players p JOIN player_identifiers i USING(player_id)
            LEFT JOIN player_aliases a ON a.player_id=p.player_id
            WHERE i.source_player_id=? OR a.alias_normalized=?
            ORDER BY p.player_id
        ''', (term, normalized(term)))]


def player_history(player_id, metric='general_kill_num', db_path=DEFAULT_DB):
    with connect(db_path, readonly=True) as connection:
        return [dict(row) for row in connection.execute('''
            SELECT event_id,event_name,registered_name,nickname,historical_team_name,
                   metric_id,value,unit,official_rank,calculated_rank_desc,
                   quality_flags,source_url,raw_path
            FROM v_player_stats WHERE player_id=? AND metric_id=?
            ORDER BY starts_at,event_id,team_id
        ''', (player_id, metric))]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('player', help='Official ID, nickname or historical registered name')
    parser.add_argument('--metric', default='general_kill_num')
    parser.add_argument('--db', type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    players = find_players(args.player, args.db)
    if len(players) == 1:
        result = {'player': players[0], 'history': player_history(players[0]['player_id'], args.metric, args.db)}
    else:
        result = {'status': 'ambiguous' if players else 'not_found', 'candidates': players}
    print(json.dumps(result, ensure_ascii=False, indent=2))
