"""Shared paths and network settings for the Python tools.

Values come from config/radar.defaults.json, overridden by config/radar.json when the
setup script has written one. Nothing here touches the hardware.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_config():
    cfg = {}
    for name in ('radar.defaults.json', 'radar.json'):
        path = ROOT / 'config' / name
        if path.exists():
            cfg.update(json.loads(path.read_text(encoding='utf-8-sig')))
    return cfg


CFG = load_config()
PC_IP = CFG.get('PcIp', '192.168.33.30')
DCA_IP = CFG.get('DcaIp', '192.168.33.180')
INVOKE_STUDIO = ROOT / 'scripts' / 'Invoke-Studio.ps1'
LUA_DIR = ROOT / 'lua'
DATA_DIR = ROOT / 'data'
LOG_DIR = ROOT / 'logs'
CAPTURE_DIR = ROOT / 'captures'
for _d in (DATA_DIR, LOG_DIR, CAPTURE_DIR):
    _d.mkdir(exist_ok=True)
