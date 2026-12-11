"""Machines that run the models. The archive usually lives on a NAS that never runs a model itself; what matters is
the GPU memory and RAM of the computers that pull from it. Each machine decides the "fits" marks shown for it.

Machines are added by hand on the Machines page, or report themselves with a one-line script (report.sh /
report.ps1) that reads nvidia-smi or the system RAM and POSTs it to /api/machines/report. The first start creates
one from the MODELLOCKER_RUNNER_* settings.

A machine's name is also an alias profile: `best-coding@laptop` is the pick for the machine called laptop, and the
profile `default` means the default machine.
"""
from __future__ import annotations

import re

from . import db
from . import fit as fitmod

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
COOKIE = "ml_machine"


def clean_name(raw: str) -> str:
    """Hostnames and labels become lowercase names usable in URLs and alias profiles (DESKTOP_AB12 -> desktop-ab12)."""
    name = re.sub(r"[^a-z0-9-]+", "-", (raw or "").strip().lower()).strip("-")[:32].strip("-")
    if not NAME.fullmatch(name or "") or name == "default":
        raise ValueError("use a short name: letters, digits and dashes (not 'default')")
    return name


def _gb(value, what: str, top: float) -> float:
    try:
        v = round(float(value), 1)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number of GB") from None
    if not 0 <= v <= top:
        raise ValueError(f"{what} must be between 0 and {top:g} GB")
    return v


def ensure(conn, settings) -> None:
    """The first start makes one machine from the MODELLOCKER_RUNNER_* settings, as the default."""
    if conn.execute("SELECT 1 FROM machines").fetchone():
        return
    try:
        name = clean_name(settings.runner_name)
    except ValueError:
        name = "my-pc"
    conn.execute("INSERT OR IGNORE INTO machines(name, vram_gb, ram_gb, is_default, source, updated_at) "
                 "VALUES (?,?,?,1,'settings',?)", (name, settings.runner_vram_gb, settings.runner_ram_gb, db.now()))


def all_machines(conn) -> list:
    return conn.execute("SELECT * FROM machines ORDER BY is_default DESC, name").fetchall()


def default(conn):
    return conn.execute("SELECT * FROM machines ORDER BY is_default DESC, id LIMIT 1").fetchone()


def by_name(conn, name: str):
    return conn.execute("SELECT * FROM machines WHERE name=?", ((name or "").strip().lower(),)).fetchone()


def runner(row) -> fitmod.Runner:
    if row is None:
        return fitmod.DEFAULT
    return fitmod.Runner(row["name"], float(row["vram_gb"] or 0), float(row["ram_gb"] or 0))


def for_profile(conn, profile: str):
    """The machine an alias profile stands for: a machine of that name, else the default one."""
    p = (profile or "default").strip().lower()
    return (by_name(conn, p) if p != "default" else None) or default(conn)


def current(conn, request) -> dict:
    """The machine this browser looks at (chosen in the sidebar), else the default."""
    raw = request.cookies.get(COOKIE, "") if request is not None else ""
    row = by_name(conn, raw) if raw else None
    return row or default(conn)


def save(conn, name: str, vram_gb, ram_gb, gpu: str = "", source: str = "manual", unified: bool = False,
         rename_from: str = "") -> str:
    """Add or update a machine. Returns its name."""
    name = clean_name(name)
    vram, ram = _gb(vram_gb, "GPU memory", 4096), _gb(ram_gb, "RAM", 65536)
    gpu = (gpu or "").strip()[:80]
    old = by_name(conn, rename_from) if rename_from else None
    if old is not None and old["name"] != name:
        if by_name(conn, name):
            raise ValueError(f"there is already a machine called {name}")
        conn.execute("UPDATE machines SET name=? WHERE id=?", (name, old["id"]))
        conn.execute("UPDATE aliases SET profile=? WHERE profile=?", (name, old["name"]))
        conn.execute("UPDATE alias_policies SET profile=? WHERE profile=?", (name, old["name"]))
    first = conn.execute("SELECT 1 FROM machines").fetchone() is None
    conn.execute("INSERT INTO machines(name, vram_gb, ram_gb, gpu, unified, is_default, source, updated_at) "
                 "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET vram_gb=excluded.vram_gb, "
                 "ram_gb=excluded.ram_gb, gpu=excluded.gpu, unified=excluded.unified, source=excluded.source, "
                 "updated_at=excluded.updated_at",
                 (name, vram, ram, gpu, 1 if unified else 0, 1 if first else 0, source, db.now()))
    return name


def set_default(conn, name: str) -> None:
    row = by_name(conn, name)
    if row is None:
        raise ValueError("no such machine")
    conn.execute("UPDATE machines SET is_default = (id = ?)", (row["id"],))


def delete(conn, name: str) -> None:
    row = by_name(conn, name)
    if row is None:
        return
    if conn.execute("SELECT COUNT(*) FROM machines").fetchone()[0] <= 1:
        raise ValueError("keep at least one machine: fit marks need one")
    used = conn.execute("SELECT COUNT(*) FROM aliases WHERE profile=?", (row["name"],)).fetchone()[0]
    if used:
        raise ValueError(f"{used} alias(es) are set for {row['name']}; remove them first")
    conn.execute("DELETE FROM alias_policies WHERE profile=?", (row["name"],))
    conn.execute("DELETE FROM machines WHERE id=?", (row["id"],))
    if row["is_default"]:
        conn.execute("UPDATE machines SET is_default=1 WHERE id=(SELECT MIN(id) FROM machines)")


def report(conn, data: dict) -> dict:
    """A machine reporting itself (from report.sh / report.ps1)."""
    if not isinstance(data, dict):
        raise ValueError("send a JSON object")
    name = save(conn, str(data.get("name") or ""), data.get("vram_gb", 0), data.get("ram_gb", 0),
                str(data.get("gpu") or ""), source="reported", unified=bool(data.get("unified")))
    row = by_name(conn, name)
    db.event(conn, "machine", f"{name} reported {row['vram_gb']:g} GB GPU memory, {row['ram_gb']:g} GB RAM"
             + (f" ({row['gpu']})" if row["gpu"] else ""))
    return {"name": name, "vram_gb": row["vram_gb"], "ram_gb": row["ram_gb"], "gpu": row["gpu"],
            "default": bool(row["is_default"])}


def spec(row) -> str:
    if row is None:
        return ""
    gpu = f"{row['vram_gb']:g} GB {'unified' if row['unified'] else 'VRAM'}" if row["vram_gb"] else "no GPU"
    return f"{gpu} · {row['ram_gb']:g} GB RAM"


REPORT_SH = r"""#!/bin/sh
# Tells ModelLocker how much GPU memory and RAM this computer has, so it can show which models fit.
# Run it on the computer that runs the models:  curl -fsSL __BASE__/machines/report.sh | sh
# Optional: MODELLOCKER_MACHINE=name (default: the hostname), MODELLOCKER_KEY=ak_... (when sign-in is on).
set -eu
NAME="${MODELLOCKER_MACHINE:-$(hostname 2>/dev/null | cut -d. -f1)}"
gpu=""; vram=0; ram=0; unified=false
if command -v nvidia-smi >/dev/null 2>&1; then
  vram=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | awk '{s += $1} END {printf "%.1f", s * 0.001048576}')
  gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -n 1)
fi
if [ -r /proc/meminfo ]; then
  ram=$(awk '/^MemTotal:/ {printf "%.1f", $2 * 1024 / 1e9}' /proc/meminfo)
elif command -v sysctl >/dev/null 2>&1; then
  ram=$(sysctl -n hw.memsize | awk '{printf "%.1f", $1 / 1e9}')
  if [ "$(uname -m)" = "arm64" ] && [ "$(uname -s)" = "Darwin" ]; then
    # Apple silicon: the GPU shares system memory; macOS lets it use about three quarters by default.
    unified=true; gpu="Apple silicon"; vram=$(awk -v r="$ram" 'BEGIN {printf "%.1f", r * 0.75}')
  fi
fi
body=$(printf '{"name": "%s", "vram_gb": %s, "ram_gb": %s, "gpu": "%s", "unified": %s}' "$NAME" "$vram" "$ram" "$gpu" "$unified")
echo "Reporting $NAME: ${vram} GB GPU memory, ${ram} GB RAM ${gpu:+($gpu)}"
if [ -n "${MODELLOCKER_KEY:-}" ]; then
  curl -fsS -X POST -H "Content-Type: application/json" -H "Authorization: Bearer $MODELLOCKER_KEY" -d "$body" "__BASE__/api/machines/report"
else
  curl -fsS -X POST -H "Content-Type: application/json" -d "$body" "__BASE__/api/machines/report"
fi
echo
"""

REPORT_PS1 = r"""# Tells ModelLocker how much GPU memory and RAM this computer has, so it can show which models fit.
# Run it in PowerShell on the computer that runs the models:  irm __BASE__/machines/report.ps1 | iex
# Optional: $env:MODELLOCKER_MACHINE = 'name' (default: the computer name), $env:MODELLOCKER_KEY = 'ak_...'.
$name = if ($env:MODELLOCKER_MACHINE) { $env:MODELLOCKER_MACHINE } else { $env:COMPUTERNAME }
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1e9, 1)
$vram = 0; $gpu = ''
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  $mib = (& nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | Measure-Object -Sum).Sum
  $vram = [math]::Round($mib * 0.001048576, 1)
  $gpu = (& nvidia-smi --query-gpu=name --format=csv,noheader | Select-Object -First 1)
} else {
  # AMD and Intel cards: the driver records the real memory size in the registry (WMI caps it at 4 GB).
  $key = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*'
  $card = Get-ItemProperty $key -ErrorAction SilentlyContinue | Where-Object { $_.'HardwareInformation.qwMemorySize' } |
    Sort-Object { $_.'HardwareInformation.qwMemorySize' } -Descending | Select-Object -First 1
  if ($card) { $vram = [math]::Round($card.'HardwareInformation.qwMemorySize' / 1e9, 1); $gpu = $card.DriverDesc }
}
Write-Host "Reporting ${name}: $vram GB GPU memory, $ram GB RAM $gpu"
$body = @{ name = $name; vram_gb = $vram; ram_gb = $ram; gpu = "$gpu" } | ConvertTo-Json
$headers = @{}
if ($env:MODELLOCKER_KEY) { $headers['Authorization'] = "Bearer $($env:MODELLOCKER_KEY)" }
Invoke-RestMethod -Method Post -Uri '__BASE__/api/machines/report' -ContentType 'application/json' -Body $body -Headers $headers
"""


def script(kind: str, base: str) -> str:
    return (REPORT_SH if kind == "sh" else REPORT_PS1).replace("__BASE__", base.rstrip("/"))
