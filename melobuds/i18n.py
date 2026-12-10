"""Internationalization helpers (en, pt-BR) and XDG config persistence."""

from __future__ import annotations

import json
import os
from pathlib import Path

SUPPORTED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("en", "English"),
    ("pt-BR", "Português (Brasil)"),
)
VALID_LANGS = frozenset(code for code, _ in SUPPORTED_LANGUAGES)

DEFAULT_CONFIG_PATH = (
    Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    / "qcy-ctl"
    / "config.json"
)

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "connected": "Connected",
        "disconnected": "Disconnected",
        "battery_prefix": "Battery",
        "bud_left": "L",
        "bud_right": "R",
        "bud_case": "Case",
        "na": "n/a",
        "unknown": "Unknown",
        "anc": "ANC",
        "transparency": "Transparency",
        "transparency_short": "Trans",
        "off": "Off",
        "off_normal": "Off (Normal)",
        "normal": "Normal",
        "scene_submenu": "ANC Scene & Level",
        "scene_noisy": "Noisy",
        "scene_commuting": "Commuting",
        "scene_indoor": "Indoor",
        "scene_level_fmt": "{scene} · Level {level}",
        "transparency_level_fmt": "Transparency · Level {level}",
        "game_mode": "Game Mode",
        "on": "On",
        "off_state": "Off",
        "ble_connecting": "BLE: connecting...",
        "ble_sleeping": "BLE sleeping",
        "ble_asleep_hint": "BLE asleep — click Wake BLE or cycle case",
        "connecting_ble": "Connecting BLE...",
        "refresh_ble": "Refresh BLE",
        "reconnect_ble": "Reconnect BLE",
        "wake_ble": "Wake BLE (brief audio pause)",
        "language": "Language",
        "about": "About",
        "report_bug": "Report a Bug",
        "quit": "Quit",
    },
    "pt-BR": {
        "connected": "Conectado",
        "disconnected": "Desconectado",
        "battery_prefix": "Bateria",
        "bud_left": "E",
        "bud_right": "D",
        "bud_case": "Estojo",
        "na": "n/d",
        "unknown": "Desconhecido",
        "anc": "ANC",
        "transparency": "Transparência",
        "transparency_short": "Trans",
        "off": "Desligado",
        "off_normal": "Desligado (Normal)",
        "normal": "Normal",
        "scene_submenu": "Modo e Nível de ANC",
        "scene_noisy": "Ruidoso",
        "scene_commuting": "Trânsito",
        "scene_indoor": "Interno",
        "scene_level_fmt": "{scene} · Nível {level}",
        "transparency_level_fmt": "Transparência · Nível {level}",
        "game_mode": "Modo Jogo",
        "on": "Ativado",
        "off_state": "Desativado",
        "ble_connecting": "BLE: conectando...",
        "ble_sleeping": "BLE em espera",
        "ble_asleep_hint": "BLE em espera — clique em Acordar BLE ou use o estojo",
        "connecting_ble": "Conectando BLE...",
        "refresh_ble": "Atualizar BLE",
        "reconnect_ble": "Reconectar BLE",
        "wake_ble": "Acordar BLE (breve pausa no áudio)",
        "language": "Idioma",
        "about": "Sobre",
        "report_bug": "Reportar um Bug",
        "quit": "Sair",
    },
}

BLE_NOTES_PT_BR: dict[str, str] = {
    "BLE sleeping (wake via case/reconnect)": "BLE em espera (acorde pelo estojo/reconexão)",
    "BLE disconnected": "BLE desconectado",
    "BLE scan unavailable": "Busca BLE indisponível",
    "BLE device lost": "Dispositivo BLE perdido",
    "BLE connect timed out": "Tempo limite da conexão BLE esgotado",
    "Reconnecting audio to wake BLE...": "Reconectando áudio para acordar BLE...",
}


def normalize_language(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().split(".", 1)[0].replace("_", "-").lower()
    if cleaned == "pt" or cleaned.startswith("pt-br") or cleaned.startswith("pt-"):
        return "pt-BR"
    if cleaned == "en" or cleaned.startswith("en-"):
        return "en"
    return None


def detect_system_language() -> str:
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        norm = normalize_language(os.environ.get(var))
        if norm in VALID_LANGS:
            return norm
    return "en"


def load_language(config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            norm = normalize_language(raw.get("language") if isinstance(raw.get("language"), str) else None)
            if norm in VALID_LANGS:
                return norm
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return detect_system_language()


def save_language(lang: str, config_path: Path = DEFAULT_CONFIG_PATH) -> str:
    norm = normalize_language(lang)
    if norm not in VALID_LANGS:
        raise ValueError(f"Unsupported language: {lang!r}")
    data: dict = {}
    try:
        loaded = json.loads(config_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    data["language"] = norm
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = config_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, config_path)
    return norm


def tr(lang: str, key: str, **kwargs: object) -> str:
    table = STRINGS.get(lang, STRINGS["en"])
    text = table.get(key) or STRINGS["en"][key]
    return text.format(**kwargs) if kwargs else text


def translate_ble_note(lang: str, note: str) -> str:
    if lang == "pt-BR":
        return BLE_NOTES_PT_BR.get(note, note)
    return note
