#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rastreador automatico de conquistas e chefes de Elden Ring (Steam -> Discord)
Roda 100% na nuvem via GitHub Actions (zero dependencias externas).
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

ELDEN_RING_APP_ID = 1245620
STEAM_API = "https://api.steampowered.com"
BRT = timezone(timedelta(hours=-3))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PLAYERS_FILE = os.path.join(BASE_DIR, "players.json")
STATE_FILE = os.path.join(BASE_DIR, "state.json")

# Palavras-chave para identificar os chefes principais no painel resumido
# (funciona tanto em portugues quanto ingles, baseado no schema oficial da Steam)
KEY_BOSSES = [
    ("Margit", ["margit"]),
    ("Godrick", ["godrick"]),
    ("Rennala", ["rennala"]),
    ("Radahn", ["radahn"]),
    ("Morgott", ["morgott"]),
    ("Rykard", ["rykard"]),
    ("Gigante de Fogo", ["gigante de fogo", "fire giant"]),
    ("Maliketh", ["maliketh"]),
    ("Hoarah Loux", ["hoarah loux"]),
    ("Mohg", ["mohg", "senhor do sangue", "lord of blood"]),
    ("Malenia", ["malenia"]),
    ("Placidusax", ["placidusax"]),
]

ENDING_KEYWORDS = [
    ("Lorde de Elden", ["lorde de elden", "lorde pristino", "elden lord"]),
    ("Era das Estrelas", ["era das estrelas", "age of the stars"]),
    ("Chama Frenética", ["chama fren", "frenzied flame"]),
]


def http_json(url: str, method: str = "GET", payload=None, retries: int = 4):
    headers = {"User-Agent": "EldenRingDiscordTracker/1.0"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read()
                if not raw:
                    return None
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            if e.code == 429:
                try:
                    wait = float(json.loads(body).get("retry_after", 2))
                except Exception:
                    wait = 2.0
                time.sleep(wait + 0.5)
                continue
            if e.code >= 500 and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} em {method} {url.split('?')[0]}: {body[:300]}")
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"Erro de rede em {url.split('?')[0]}: {e}")
    return None


def resolve_steam_id(api_key: str, raw_value: str) -> str:
    val = raw_value.strip().rstrip("/")
    # Ja e um SteamID64
    if re.fullmatch(r"\d{17}", val):
        return val
    # URL /profiles/7656119...
    m = re.search(r"/profiles/(\d{17})", val)
    if m:
        return m.group(1)
    # URL /id/vanityname ou apenas vanityname
    m = re.search(r"/id/([^/?#]+)", val)
    vanity = m.group(1) if m else val
    url = (
        f"{STEAM_API}/ISteamUser/ResolveVanityURL/v1/"
        f"?key={urllib.parse.quote(api_key)}&vanityurl={urllib.parse.quote(vanity)}"
    )
    res = http_json(url) or {}
    resp = res.get("response", {})
    if resp.get("success") == 1 and resp.get("steamid"):
        return resp["steamid"]
    raise RuntimeError(f"Nao foi possivel resolver o perfil Steam: '{raw_value}'")


def get_game_schema(api_key: str) -> dict:
    url = (
        f"{STEAM_API}/ISteamUserStats/GetSchemaForGame/v2/"
        f"?key={urllib.parse.quote(api_key)}&appid={ELDEN_RING_APP_ID}&l=brazilian"
    )
    res = http_json(url) or {}
    achs = res.get("game", {}).get("availableGameStats", {}).get("achievements", [])
    schema = {}
    for a in achs:
        schema[a["name"]] = {
            "displayName": a.get("displayName") or a["name"],
            "description": a.get("description") or "",
            "icon": a.get("icon") or "",
        }
    return schema


def get_player_summary(api_key: str, steam_id: str) -> dict:
    url = (
        f"{STEAM_API}/ISteamUser/GetPlayerSummaries/v2/"
        f"?key={urllib.parse.quote(api_key)}&steamids={steam_id}"
    )
    res = http_json(url) or {}
    players = res.get("response", {}).get("players", [])
    return players[0] if players else {}


def get_playtime_hours(api_key: str, steam_id: str):
    url = (
        f"{STEAM_API}/IPlayerService/GetOwnedGames/v1/"
        f"?key={urllib.parse.quote(api_key)}&steamid={steam_id}"
        f"&appids_filter[0]={ELDEN_RING_APP_ID}&include_played_free_games=1"
    )
    try:
        res = http_json(url) or {}
        games = res.get("response", {}).get("games", [])
        for g in games:
            if g.get("appid") == ELDEN_RING_APP_ID:
                mins = g.get("playtime_forever", 0)
                return round(mins / 60.0, 1)
    except Exception:
        pass
    return None


def get_player_achievements(api_key: str, steam_id: str):
    url = (
        f"{STEAM_API}/ISteamUserStats/GetPlayerAchievements/v1/"
        f"?key={urllib.parse.quote(api_key)}&steamid={steam_id}"
        f"&appid={ELDEN_RING_APP_ID}&l=brazilian"
    )
    res = http_json(url) or {}
    ps = res.get("playerstats", {})
    if not ps.get("success"):
        return None
    unlocked = {}
    for a in ps.get("achievements", []):
        if a.get("achieved") == 1:
            unlocked[a["apiname"]] = int(a.get("unlocktime") or 0)
    return unlocked


def progress_bar(done: int, total: int, width: int = 12) -> str:
    if total <= 0:
        return "░" * width
    filled = round((done / total) * width)
    return "█" * filled + "░" * (width - filled)


def match_achievement_by_keywords(unlocked_names_lower: set, keywords: list) -> bool:
    for name in unlocked_names_lower:
        for kw in keywords:
            if kw in name:
                return True
    return False


def format_timestamp_brt(ts: int) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, tz=BRT).strftime("%d/%m %H:%M")


def send_webhook(webhook_url: str, payload: dict, message_id: str = None):
    base = webhook_url.split("?")[0].rstrip("/")
    if message_id:
        try:
            return http_json(f"{base}/messages/{message_id}", method="PATCH", payload=payload)
        except Exception as e:
            print(f"[aviso] Falha ao editar painel antigo ({e}); criando novo painel...")
    return http_json(f"{base}?wait=true", method="POST", payload=payload)


def load_json(path: str, default):
    if not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    api_key = os.environ.get("STEAM_API_KEY", "").strip()
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()

    if not api_key or not webhook_url:
        print("[ERRO] Defina as variaveis de ambiente STEAM_API_KEY e DISCORD_WEBHOOK_URL.")
        sys.exit(1)

    players_cfg = load_json(PLAYERS_FILE, [])
    if not players_cfg:
        print("[ERRO] Configure os jogadores em players.json.")
        sys.exit(1)

    state = load_json(STATE_FILE, {"initialized": False, "dashboard_message_id": None, "players": {}})
    schema = get_game_schema(api_key)
    total_achs = len(schema) or 42
    print(f"Schema carregado: {total_achs} conquistas oficiais de Elden Ring.")

    snapshots = []
    new_unlock_events = []
    state_changed = False

    for p in players_cfg:
        display_name = p.get("name", "").strip()
        steam_ref = p.get("steam", "").strip()
        if not steam_ref or "COLOQUE_AQUI" in steam_ref:
            print(f"[aviso] Ignorando jogador nao configurado: {display_name or steam_ref}")
            continue

        try:
            steam_id = resolve_steam_id(api_key, steam_ref)
        except Exception as e:
            print(f"[aviso] {e}")
            continue

        summary = get_player_summary(api_key, steam_id)
        if not display_name:
            display_name = summary.get("personaname") or steam_id
        avatar_url = summary.get("avatarfull") or ""

        hours = get_playtime_hours(api_key, steam_id)
        try:
            unlocked = get_player_achievements(api_key, steam_id)
        except Exception as e:
            print(f"[aviso] Nao foi possivel ler conquistas de {display_name}: {e}")
            unlocked = None

        if unlocked is None:
            snapshots.append(
                {
                    "name": display_name,
                    "steam_id": steam_id,
                    "private": True,
                    "hours": hours,
                    "count": 0,
                    "unlocked": {},
                }
            )
            continue

        prev_player = state["players"].get(steam_id, {})
        prev_unlocked = set(prev_player.get("unlocked", []))
        curr_unlocked = set(unlocked.keys())

        if state.get("initialized"):
            newly = sorted(curr_unlocked - prev_unlocked, key=lambda k: unlocked.get(k, 0))
            for api_name in newly:
                info = schema.get(api_name, {"displayName": api_name, "description": "", "icon": ""})
                new_unlock_events.append(
                    {
                        "player_name": display_name,
                        "avatar_url": avatar_url,
                        "hours": hours,
                        "count": len(curr_unlocked),
                        "total": total_achs,
                        "ach_name": info["displayName"],
                        "ach_desc": info["description"],
                        "ach_icon": info["icon"],
                        "unlock_time": unlocked.get(api_name, 0),
                    }
                )

        if sorted(curr_unlocked) != sorted(prev_unlocked) or prev_player.get("hours") != hours:
            state_changed = True

        state["players"][steam_id] = {
            "name": display_name,
            "hours": hours,
            "unlocked": sorted(curr_unlocked),
        }

        snapshots.append(
            {
                "name": display_name,
                "steam_id": steam_id,
                "private": False,
                "hours": hours,
                "count": len(curr_unlocked),
                "unlocked": unlocked,
            }
        )

    if not snapshots:
        print("[aviso] Nenhum jogador valido configurado em players.json ainda.")
        return

    # 1) Enviar notificacoes de novas conquistas/chefes desbloqueados
    for ev in new_unlock_events:
        lower_title = ev["ach_name"].lower()
        is_ending = any(
            kw in lower_title for _, kws in ENDING_KEYWORDS for kw in kws
        ) or lower_title == "elden ring"
        color = 0xF5D061 if is_ending else 0xD4AF37
        prefix = "👑" if is_ending else "⚔"
        hours_txt = f" • `{ev['hours']}h` jogadas" if ev["hours"] is not None else ""
        pct = round((ev["count"] / ev["total"]) * 100)

        embed = {
            "author": {
                "name": f"{ev['player_name']} avançou nas Terras Intermédias!",
                **({"icon_url": ev["avatar_url"]} if ev["avatar_url"] else {}),
            },
            "title": f"{prefix}  {ev['ach_name']}",
            "description": (
                f"*{ev['ach_desc']}*\n\n"
                f"**Progresso:** `{ev['count']}/{ev['total']}` ({pct}%){hours_txt}"
            ),
            "color": color,
            "footer": {
                "text": (
                    f"Conquistado em {format_timestamp_brt(ev['unlock_time'])} (BRT)"
                    if ev["unlock_time"]
                    else "Elden Ring  •  Steam"
                )
            },
        }
        if ev["ach_icon"]:
            embed["thumbnail"] = {"url": ev["ach_icon"]}

        send_webhook(
            webhook_url,
            {
                "username": "Arauto da Mesa-Redonda",
                "embeds": [embed],
            },
        )
        print(f"Notificado: {ev['player_name']} -> {ev['ach_name']}")
        time.sleep(0.6)

    # 2) Atualizar (ou criar) o Painel ao Vivo dos jogadores
    if state_changed or not state.get("dashboard_message_id"):
        snapshots.sort(key=lambda s: (s["count"], s["hours"] or 0), reverse=True)
        fields = []

        for idx, s in enumerate(snapshots):
            medal = ["🥇", "🥈", "🥉"][idx] if idx < 3 else "✧"
            if s["private"]:
                fields.append(
                    {
                        "name": f"{medal}  {s['name']}",
                        "value": "🔒 *Perfil ou 'Detalhes de jogos' da Steam está privado — deixe Público para rastrear.*",
                        "inline": False,
                    }
                )
                continue

            pct = round((s["count"] / total_achs) * 100)
            bar = progress_bar(s["count"], total_achs)
            hours_txt = f"  •  ⏱ `{s['hours']}h`" if s["hours"] is not None else ""

            unlocked_lower = {
                schema.get(api_name, {}).get("displayName", api_name).lower()
                for api_name in s["unlocked"]
            }

            boss_checks = []
            for label, kws in KEY_BOSSES:
                mark = "✅" if match_achievement_by_keywords(unlocked_lower, kws) else "⬜"
                boss_checks.append(f"{mark} {label}")

            endings_done = [
                label
                for label, kws in ENDING_KEYWORDS
                if match_achievement_by_keywords(unlocked_lower, kws)
            ]
            endings_line = (
                f"\n👑 **Finais:** {', '.join(endings_done)}" if endings_done else ""
            )

            # Ultima conquista desbloqueada
            last_line = ""
            if s["unlocked"]:
                last_api, last_ts = max(s["unlocked"].items(), key=lambda kv: kv[1])
                last_title = schema.get(last_api, {}).get("displayName", last_api)
                ts_txt = f" ({format_timestamp_brt(last_ts)})" if last_ts else ""
                last_line = f"\n🕯 **Última conquista:** {last_title}{ts_txt}"

            # Quebrar checklist em 2 linhas limpas (6 chefes por linha)
            line1 = " · ".join(boss_checks[:6])
            line2 = " · ".join(boss_checks[6:])

            fields.append(
                {
                    "name": f"{medal}  {s['name']}",
                    "value": (
                        f"`{bar}` **{s['count']}/{total_achs}** ({pct}%){hours_txt}\n"
                        f"{line1}\n{line2}"
                        f"{endings_line}{last_line}"
                    ),
                    "inline": False,
                }
            )

        now_brt = datetime.now(BRT).strftime("%d/%m/%Y às %H:%M")
        dashboard_embed = {
            "title": "✦  Crônicas da Mesa-Redonda — Progresso em Elden Ring  ✦",
            "description": (
                "Acompanhamento automático via **Steam** dos Maculados rumo ao Trono Prístino.\n"
                "Sempre que alguém derrotar um chefe ou liberar uma conquista, o Arauto anuncia aqui!"
            ),
            "color": 0xD4AF37,
            "fields": fields,
            "footer": {"text": f"Atualizado automaticamente em {now_brt} (BRT)"},
        }

        msg = send_webhook(
            webhook_url,
            {
                "username": "Arauto da Mesa-Redonda",
                "embeds": [dashboard_embed],
            },
            message_id=state.get("dashboard_message_id"),
        )
        if msg and msg.get("id"):
            state["dashboard_message_id"] = msg["id"]
            state_changed = True
            print(f"Painel ao vivo atualizado (Message ID: {msg['id']}).")

    if not state.get("initialized"):
        state["initialized"] = True
        state_changed = True

    if state_changed:
        save_json(STATE_FILE, state)
        print("state.json salvo com novidades.")
    else:
        print("Sem novidades desde a ultima verificacao.")


if __name__ == "__main__":
    main()
