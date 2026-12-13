#!/usr/bin/env python3
"""Build the daily NBA prop-streak snapshot from BALLDONTLIE GOAT data.

This script intentionally keeps the API key server-side (GitHub Actions secret).
It publishes only current, upcoming PTS/REB/AST markets that meet the configured
30-day / 8-game / 1.20-decimal-odds screening rules.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

API_BASE = "https://api.balldontlie.io"
TZ_NAME = "Asia/Manila"
TZ = ZoneInfo(TZ_NAME)
LOOKBACK_DAYS = 30
MIN_STREAK = 8
MIN_ODDS = 1.20
MARKET_FIELDS = {
    "points": ("pts", "PTS"),
    "rebounds": ("reb", "REB"),
    "assists": ("ast", "AST"),
}
OUT_STATUSES = {"out", "inactive", "suspended"}
OUT_FILE = Path(__file__).resolve().parents[1] / "data" / "latest.json"


def now_local() -> datetime:
    return datetime.now(TZ)


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(TZ)
    except (TypeError, ValueError):
        return None


def request_json(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    api_key = os.environ.get("BDL_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing BDL_API_KEY. Add it as a repository secret before running the refresh workflow.")

    query = urlencode(params or {}, doseq=True)
    url = f"{API_BASE}{path}" + (f"?{query}" if query else "")
    request = Request(url, headers={"Authorization": api_key, "Accept": "application/json"})
    for attempt in range(5):
        try:
            with urlopen(request, timeout=35) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code == 429 or 500 <= exc.code < 600:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    wait_seconds = float(retry_after) if retry_after else min(15 * (attempt + 1), 60)
                except ValueError:
                    wait_seconds = min(15 * (attempt + 1), 60)
                if attempt < 4:
                    print(f"Provider rate/server limit on {path}; retrying in {wait_seconds:g}s.", file=sys.stderr)
                    time.sleep(wait_seconds)
                    continue
            raise RuntimeError(f"BALLDONTLIE returned HTTP {exc.code} for {path}: {details}") from exc
        except URLError as exc:
            if attempt < 4:
                time.sleep(min(5 * (attempt + 1), 20))
                continue
            raise RuntimeError(f"Could not reach BALLDONTLIE for {path}: {exc.reason}") from exc
    raise RuntimeError(f"Could not complete request to BALLDONTLIE for {path} after retries")


def fetch_all(path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    current = dict(params)
    while True:
        payload = request_json(path, current)
        rows.extend(payload.get("data") or [])
        next_cursor = (payload.get("meta") or {}).get("next_cursor")
        if next_cursor in (None, ""):
            break
        current["cursor"] = next_cursor
    return rows


def american_to_decimal(value: Any) -> float | None:
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return None
    if odds == 0:
        return None
    if odds > 0:
        decimal = 1 + odds / 100
    else:
        decimal = 1 + 100 / abs(odds)
    return round(decimal, 4)


def game_local_date(game: dict[str, Any]) -> date | None:
    parsed = parse_datetime(game.get("datetime"))
    if parsed:
        return parsed.date()
    raw_date = game.get("date")
    try:
        return date.fromisoformat(str(raw_date)[:10]) if raw_date else None
    except ValueError:
        return None


def is_final(game: dict[str, Any]) -> bool:
    state = str(game.get("status_state") or "").lower()
    status = str(game.get("status") or "").strip().lower()
    return state == "final" or status == "final" or status.endswith(" final")


def played_minutes(value: Any) -> float:
    if value is None:
        return 0.0
    text = str(value).strip()
    if not text:
        return 0.0
    if ":" in text:
        try:
            mins, secs = text.split(":", 1)
            return float(mins) + float(secs) / 60
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def team_abbr(team: dict[str, Any] | None) -> str:
    return str((team or {}).get("abbreviation") or "UNK")


def team_full_name(team: dict[str, Any] | None) -> str:
    return str((team or {}).get("full_name") or (team or {}).get("name") or "Unknown team")


def write_snapshot(snapshot: dict[str, Any]) -> None:
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = OUT_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(OUT_FILE)


def make_error_snapshot(message: str, today: date) -> dict[str, Any]:
    return {
        "status": "error",
        "generated_at": now_local().isoformat(),
        "slate_date": today.isoformat(),
        "window_start": (today - timedelta(days=LOOKBACK_DAYS - 1)).isoformat(),
        "window_end": today.isoformat(),
        "timezone": TZ_NAME,
        "filters": {"markets": list(MARKET_FIELDS), "min_streak": MIN_STREAK, "lookback_days": LOOKBACK_DAYS, "min_decimal_odds": MIN_ODDS},
        "games": [],
        "props": [],
        "message": message,
    }


def main() -> int:
    today = now_local().date()
    window_start = today - timedelta(days=LOOKBACK_DAYS - 1)
    # Provider game dates are often U.S.-based; one extra date is fetched to
    # correctly map games whose tipoff falls on the Manila calendar date.
    fetch_start = window_start - timedelta(days=1)
    fetch_end = today + timedelta(days=1)
    now = now_local()

    try:
        all_games = fetch_all("/v1/games", {
            "start_date": fetch_start.isoformat(),
            "end_date": fetch_end.isoformat(),
            "per_page": 100,
        })
        games_by_id = {int(g["id"]): g for g in all_games if g.get("id") is not None}

        # Build the recent game-log window. Resolve every box-score row to a
        # full game so the 30-day limit is measured in Asia/Manila, not by an
        # approximate U.S. calendar date.
        stat_rows = fetch_all("/v1/stats", {
            "start_date": fetch_start.isoformat(),
            "end_date": today.isoformat(),
            "per_page": 100,
        })
        logs: dict[int, list[dict[str, Any]]] = {}
        for row in stat_rows:
            player = row.get("player") or {}
            game_stub = row.get("game") or {}
            player_id = player.get("id")
            game_id = game_stub.get("id")
            if player_id is None or game_id is None:
                continue
            game = games_by_id.get(int(game_id), game_stub)
            local_day = game_local_date(game)
            if not local_day or not (window_start <= local_day <= today):
                continue
            if not is_final(game) or played_minutes(row.get("min")) <= 0:
                continue
            entry = {
                "game_id": int(game_id),
                "date": local_day.isoformat(),
                "pts": float(row.get("pts") or 0),
                "reb": float(row.get("reb") or 0),
                "ast": float(row.get("ast") or 0),
                "team": row.get("team") or {},
            }
            logs.setdefault(int(player_id), []).append(entry)

        for player_id in logs:
            # One stats row per player/game; sort newest appearance first.
            unique = {entry["game_id"]: entry for entry in logs[player_id]}
            logs[player_id] = sorted(unique.values(), key=lambda x: (x["date"], x["game_id"]), reverse=True)

        # Only upcoming games whose tipoff falls on today's Manila date are scanned.
        slate_games: list[dict[str, Any]] = []
        for game in all_games:
            local_dt = parse_datetime(game.get("datetime"))
            if not local_dt or local_dt.date() != today or local_dt <= now:
                continue
            state = str(game.get("status_state") or "").lower()
            status = str(game.get("status") or "").lower()
            if state and state != "scheduled":
                continue
            if not state and ("final" in status or "qtr" in status or "progress" in status):
                continue
            if game.get("postponed") or game.get("canceled"):
                continue
            slate_games.append(game)
        slate_games.sort(key=lambda g: parse_datetime(g.get("datetime")) or now)

        all_prop_offers: list[dict[str, Any]] = []
        api_errors: list[str] = []
        for game in slate_games:
            try:
                payload = request_json("/v2/odds/player_props", {"game_id": game["id"]})
                for offer in payload.get("data") or []:
                    offer["_game"] = game
                    all_prop_offers.append(offer)
            except Exception as exc:  # keep other matchups if one event fails
                api_errors.append(f"{game.get('home_team', {}).get('abbreviation', '?')} game props: {exc}")
            time.sleep(0.15)

        player_ids = sorted({int(o["player_id"]) for o in all_prop_offers if o.get("player_id") is not None})
        profiles: dict[int, dict[str, Any]] = {}
        injuries: dict[int, dict[str, Any]] = {}
        # Chunk player filters conservatively to keep query strings manageable.
        for offset in range(0, len(player_ids), 75):
            chunk = player_ids[offset:offset + 75]
            params = {"player_ids[]": chunk, "per_page": 100}
            for profile in fetch_all("/v1/players/active", params):
                if profile.get("id") is not None:
                    profiles[int(profile["id"])] = profile
            try:
                for injury in fetch_all("/v1/player_injuries", params):
                    player = injury.get("player") or {}
                    if player.get("id") is not None:
                        injuries[int(player["id"])] = injury
            except Exception as exc:
                api_errors.append(f"Injury status lookup: {exc}")

        # Normalize offers and keep the best currently offered over price per
        # player / market / line. A milestone is displayed as X+; over_under
        # is displayed as Over X.5 and must clear the line strictly.
        best_offers: dict[tuple[Any, ...], dict[str, Any]] = {}
        for offer in all_prop_offers:
            player_id = offer.get("player_id")
            prop_type = str(offer.get("prop_type") or "").lower()
            if player_id is None or prop_type not in MARKET_FIELDS:
                continue
            player_id = int(player_id)
            if player_id not in logs:
                continue
            profile = profiles.get(player_id, {})
            player_name = " ".join(x for x in [profile.get("first_name"), profile.get("last_name")] if x) or "Unknown player"
            if player_name == "Unknown player":
                continue
            injury = injuries.get(player_id) or {}
            injury_status = str(injury.get("status") or "")
            if injury_status.strip().lower() in OUT_STATUSES:
                continue

            market = offer.get("market") or {}
            market_type = str(market.get("type") or "").lower()
            try:
                line = float(offer.get("line_value"))
            except (TypeError, ValueError):
                continue
            if market_type == "over_under":
                price = american_to_decimal(market.get("over_odds"))
                threshold = line
                line_label = f"Over {line:g} {MARKET_FIELDS[prop_type][1]}"
                hit = lambda value, threshold=threshold: value > threshold
                line_kind = "over_under"
            elif market_type == "milestone":
                price = american_to_decimal(market.get("odds"))
                threshold = line
                line_label = f"{line:g}+ {MARKET_FIELDS[prop_type][1]}"
                hit = lambda value, threshold=threshold: value >= threshold
                line_kind = "milestone"
            else:
                continue
            if price is None or price < MIN_ODDS:
                continue

            game = offer.get("_game") or {}
            current_team = profile.get("team") or {}
            if not current_team:
                current_team = next((entry.get("team") for entry in logs[player_id] if entry.get("team")), {})
            abbreviation = team_abbr(current_team)
            team_name = team_full_name(current_team)
            home = game.get("home_team") or {}
            away = game.get("visitor_team") or {}
            home_abbr = team_abbr(home)
            away_abbr = team_abbr(away)
            if abbreviation == home_abbr:
                opponent = away_abbr
                matchup = f"vs {opponent}"
            elif abbreviation == away_abbr:
                opponent = home_abbr
                matchup = f"@ {opponent}"
            else:
                opponent = away_abbr or home_abbr
                matchup = f"vs {opponent}" if opponent else "Today"

            recent_logs = logs[player_id]
            streak = 0
            streak_dates: list[str] = []
            for entry in recent_logs:
                value = entry[MARKET_FIELDS[prop_type][0]]
                if hit(value):
                    streak += 1
                    streak_dates.append(entry["date"])
                else:
                    break
            if streak < MIN_STREAK:
                continue

            values = [entry[MARKET_FIELDS[prop_type][0]] for entry in recent_logs]
            avg = sum(values) / len(values) if values else 0
            hit_count = sum(1 for value in values if hit(value))
            vendor = str(offer.get("vendor") or "Unknown book")
            key = (player_id, prop_type, market_type, line)
            candidate = {
                "player_id": player_id,
                "player_name": player_name,
                "team_id": current_team.get("id"),
                "team_abbreviation": abbreviation,
                "team_name": team_name,
                "opponent_abbreviation": opponent,
                "matchup": matchup,
                "game_id": game.get("id"),
                "prop_type": prop_type,
                "line_kind": line_kind,
                "target_line": line,
                "line_label": line_label,
                "streak": streak,
                "streak_game_dates": streak_dates,
                "streak_start_date": streak_dates[-1] if streak_dates else None,
                "last_30_average": round(avg, 2),
                "games_in_window": len(recent_logs),
                "hits_in_window": hit_count,
                "hit_rate_30d": round(hit_count / len(recent_logs), 4) if recent_logs else 0,
                "odds_decimal": price,
                "vendor": vendor,
                "injury_status": injury_status,
                "odds_updated_at": offer.get("updated_at"),
            }
            existing = best_offers.get(key)
            if existing is None or candidate["odds_decimal"] > existing["odds_decimal"]:
                best_offers[key] = candidate

        props = list(best_offers.values())
        props.sort(key=lambda p: (-p["streak"], -p["odds_decimal"], p["team_abbreviation"], p["player_name"]))

        game_output = []
        for game in slate_games:
            home = game.get("home_team") or {}
            away = game.get("visitor_team") or {}
            local_dt = parse_datetime(game.get("datetime"))
            game_output.append({
                "game_id": game.get("id"),
                "home_team": team_abbr(home),
                "visitor_team": team_abbr(away),
                "home_team_name": team_full_name(home),
                "visitor_team_name": team_full_name(away),
                "tipoff_local": local_dt.isoformat() if local_dt else None,
            })

        snapshot = {
            "status": "ok" if not api_errors else "partial",
            "generated_at": now_local().isoformat(),
            "slate_date": today.isoformat(),
            "window_start": window_start.isoformat(),
            "window_end": today.isoformat(),
            "timezone": TZ_NAME,
            "filters": {"markets": list(MARKET_FIELDS), "min_streak": MIN_STREAK, "lookback_days": LOOKBACK_DAYS, "min_decimal_odds": MIN_ODDS},
            "games": game_output,
            "props": props,
            "message": ("Some event or injury lookups failed; results may be incomplete. " + " | ".join(api_errors)) if api_errors else ("No props currently meet every filter." if not props else "Only props meeting all screening rules are shown."),
        }
        write_snapshot(snapshot)
        print(f"Wrote {len(props)} qualifying props for {len(game_output)} games on {today.isoformat()} (PHT).")
        if api_errors:
            print("Warnings: " + " | ".join(api_errors), file=sys.stderr)
        return 0

    except Exception as exc:
        message = str(exc)
        print(message, file=sys.stderr)
        # Do not overwrite a previous successful snapshot with an empty error
        # file. GitHub Actions will fail, leaving the last published snapshot.
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
