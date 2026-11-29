"""Información del equipo en Linux, con las mismas claves que la versión de
Windows (core/system_info.py) para que la sección Sistema sea idéntica.

Nada de esto necesita root:
    Equipo y BIOS      /sys/class/dmi/id, /etc/os-release, uname
    CPU                /proc/cpuinfo, psutil (frecuencia, temperatura)
    Módulos de RAM     udev (systemd 251+ publica los datos DMI de la memoria)
    GPU                /sys/class/drm, lspci, nvidia-smi
    Discos y salud     lsblk, UDisks2 (SMART de discos SATA y NVMe)
"""

from __future__ import annotations

import json
import os
import platform
import re
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

_DMI = "/sys/class/dmi/id"


def _run(cmd: list[str], timeout: float = 10) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _read_int(path: str) -> int | None:
    value = _read(path)
    try:
        return int(value)
    except ValueError:
        return None


# ── equipo ───────────────────────────────────────────────────────────────────

def _os_release() -> dict[str, str]:
    out = {}
    for line in _read("/etc/os-release").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip()] = value.strip().strip('"')
    return out


def _clean(value: str) -> str | None:
    """Los fabricantes rellenan los campos DMI vacíos con textos genéricos."""
    value = (value or "").strip()
    if not value or value.lower() in {"to be filled by o.e.m.", "default string", "system product name",
                                      "system manufacturer", "not applicable", "none", "0123456789"}:
        return None
    return value


def _machine() -> dict:
    import psutil

    osr = _os_release()
    boot = psutil.boot_time()
    return {
        "manufacturer": _clean(_read(f"{_DMI}/sys_vendor")) or "—",
        "model": _clean(_read(f"{_DMI}/product_name")) or _clean(_read(f"{_DMI}/board_name")) or "—",
        "os": osr.get("PRETTY_NAME") or "Linux",
        "os_version": f"kernel {platform.release()}",
        "os_build": None,
        "bios_version": _clean(_read(f"{_DMI}/bios_version")),
        "uptime_sec": int(time.time() - boot) if boot else None,
    }


# ── CPU ──────────────────────────────────────────────────────────────────────

_CPU_SENSORS = ("k10temp", "coretemp", "zenpower", "cpu_thermal", "cpu-thermal", "soc_thermal", "acpitz")


def _cpu_name() -> str:
    for line in _read("/proc/cpuinfo").splitlines():
        key, _, value = line.partition(":")
        if key.strip() in ("model name", "Model", "Hardware") and value.strip():
            return value.strip()
    return platform.processor() or "—"


def _cpu_temperature() -> float | None:
    import psutil

    try:
        sensors = psutil.sensors_temperatures()
    except Exception:  # noqa: BLE001
        return None
    for name in _CPU_SENSORS:
        entries = sensors.get(name) or []
        # k10temp: Tctl/Tdie; coretemp: "Package id 0"
        preferred = [e for e in entries if e.label in ("Tctl", "Tdie") or e.label.startswith("Package")]
        for e in preferred or entries:
            if e.current and e.current > 0:
                return round(e.current, 1)
    return None


def _cpu(load: float, per_core: list) -> dict:
    import psutil

    freq = psutil.cpu_freq()
    return {
        "name": _cpu_name(),
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(logical=True),
        "max_mhz": round(freq.max) if freq and freq.max else None,
        "current_mhz": round(freq.current) if freq else None,
        "load_pct": load,
        "per_core_pct": per_core,
        "temperature": _cpu_temperature(),
    }


# ── RAM ──────────────────────────────────────────────────────────────────────

def _ram_slots() -> list[dict]:
    props = {}
    for line in _run(["udevadm", "info", "--query=property", "--path=/sys/devices/virtual/dmi/id"]).splitlines():
        key, sep, value = line.partition("=")
        if sep:
            props[key] = value
    slots = []
    for i in range(64):
        prefix = f"MEMORY_DEVICE_{i}_"
        if not any(k.startswith(prefix) for k in props):
            if i > 8:
                break
            continue
        size = props.get(prefix + "SIZE", "")
        if not size.isdigit() or int(size) == 0:
            continue  # ranura vacía
        speed = props.get(prefix + "CONFIGURED_SPEED_MTS") or props.get(prefix + "SPEED_MTS")
        slots.append({
            "manufacturer": _clean(props.get(prefix + "MANUFACTURER", "")) or "—",
            "capacity": int(size),
            "speed_mhz": int(speed) if speed and speed.isdigit() else None,
            "type": props.get(prefix + "TYPE") or "DDR",
        })
    return slots


def _ram() -> dict:
    import psutil

    vm = psutil.virtual_memory()
    return {"total": vm.total, "used": vm.used, "available": vm.available, "pct": vm.percent,
            "slots": _ram_slots()}


# ── GPU ──────────────────────────────────────────────────────────────────────

def _lspci_name(slot: str) -> str | None:
    """'AMD Radeon R5/R6/R7 Graphics' a partir de `lspci -mm`."""
    out = _run(["lspci", "-mm", "-s", slot], timeout=5).strip()
    if not out:
        return None
    try:
        parts = shlex.split(out.splitlines()[0])
    except ValueError:
        return None
    if len(parts) < 4:
        return None
    vendor, device = parts[2], parts[3]
    m = re.search(r"\[([^\]]+)\]", vendor)
    short = (m.group(1) if m else vendor.split()[0]).split("/")[0]
    m = re.search(r"\[([^\]]+)\]", device)
    model = m.group(1) if m else device
    return model if model.lower().startswith(short.lower()) else f"{short} {model}"


def _nvidia() -> list[dict]:
    out = _run(["nvidia-smi", "--query-gpu=pci.bus_id,name,memory.total,memory.used,utilization.gpu,"
                "temperature.gpu,driver_version", "--format=csv,noheader,nounits"], timeout=8)
    gpus = []
    for line in out.splitlines():
        cols = [c.strip() for c in line.split(",")]
        if len(cols) < 7:
            continue

        def num(v):
            try:
                return float(v)
            except ValueError:
                return None

        gpus.append({"bus": cols[0].lower()[-12:], "name": cols[1], "vram": num(cols[2]),
                     "vram_used": num(cols[3]), "util": num(cols[4]), "temp": num(cols[5]),
                     "driver": cols[6]})
    return gpus


def _resolution(card: str) -> str | None:
    base = "/sys/class/drm"
    try:
        connectors = sorted(n for n in os.listdir(base) if n.startswith(card + "-"))
    except OSError:
        return None
    for conn in connectors:
        if _read(f"{base}/{conn}/status") == "connected":
            modes = _read(f"{base}/{conn}/modes").splitlines()
            if modes:
                return modes[0].replace("x", "×")
    return None


def _gpus() -> list[dict]:
    base = "/sys/class/drm"
    try:
        cards = sorted(n for n in os.listdir(base) if re.fullmatch(r"card\d+", n))
    except OSError:
        cards = []
    nvidia = _nvidia() if any(
        os.path.basename(os.path.realpath(f"{base}/{c}/device/driver")) == "nvidia" for c in cards) else []
    gpus = []
    for card in cards:
        dev = f"{base}/{card}/device"
        slot = os.path.basename(os.path.realpath(dev))
        driver = os.path.basename(os.path.realpath(f"{dev}/driver")) if os.path.exists(f"{dev}/driver") else ""
        name = _lspci_name(slot) or f"GPU {_read(f'{dev}/vendor')}:{_read(f'{dev}/device')}"
        temp = None
        for hw in sorted(os.listdir(f"{dev}/hwmon")) if os.path.isdir(f"{dev}/hwmon") else []:
            t = _read_int(f"{dev}/hwmon/{hw}/temp1_input")
            if t:
                temp = round(t / 1000, 1)
                break
        info = {
            "name": name,
            "vram_bytes": _read_int(f"{dev}/mem_info_vram_total") or 0,
            "resolution": _resolution(card),
            # La versión del kernel ya sale en «Equipo»: aquí solo el controlador
            "driver": " ".join(filter(None, (driver, _read(f"/sys/module/{driver}/version")))) or None,
            "utilization_pct": _read_int(f"{dev}/gpu_busy_percent") or 0,
            "vram_used_bytes": _read_int(f"{dev}/mem_info_vram_used"),
            "vram_shared_bytes": _read_int(f"{dev}/mem_info_gtt_used"),
            "temperature": temp,
        }
        match = next((g for g in nvidia if slot.lower().endswith(g["bus"][-7:])), None) if nvidia else None
        if match:
            mib = 1024 * 1024
            info.update({
                "name": match["name"] or name,
                "vram_bytes": int(match["vram"] * mib) if match["vram"] else 0,
                "vram_used_bytes": int(match["vram_used"] * mib) if match["vram_used"] is not None else None,
                "utilization_pct": int(match["util"] or 0),
                "temperature": match["temp"],
                "driver": f"nvidia {match['driver']}",
            })
        gpus.append(info)
    return gpus


def get_system_info() -> dict:
    import psutil

    def cpu_sample():
        return psutil.cpu_percent(interval=0.5), psutil.cpu_percent(interval=0.3, percpu=True)

    with ThreadPoolExecutor(max_workers=4) as ex:
        f_cpu = ex.submit(cpu_sample)
        f_gpu = ex.submit(_gpus)
        f_ram = ex.submit(_ram)
        f_machine = ex.submit(_machine)
        load, per_core = f_cpu.result()
        return {
            "ok": True,
            "machine": f_machine.result(),
            "cpu": _cpu(load, per_core),
            "ram": f_ram.result(),
            "gpus": f_gpu.result(),
        }


# ── discos ───────────────────────────────────────────────────────────────────

_BUS = {"sata": "SATA", "ata": "ATA", "nvme": "NVMe", "usb": "USB", "mmc": "SD/MMC",
        "sas": "SAS", "scsi": "SCSI", "virtio": "Virtual"}


def _udisks() -> dict[str, dict[str, dict[str, str]]]:
    """`udisksctl dump` -> {ruta_objeto: {interfaz: {propiedad: valor}}}."""
    objects: dict = {}
    obj = iface = None
    for line in _run(["udisksctl", "dump"], timeout=15).splitlines():
        if line.startswith("/org/freedesktop/UDisks2/"):
            obj = line.rstrip(":")
            objects[obj] = {}
        elif obj and line.startswith("  org.freedesktop.UDisks2.") and line.rstrip().endswith(":"):
            iface = line.strip()[len("org.freedesktop.UDisks2."):-1]
            objects[obj][iface] = {}
        elif obj and iface and line.startswith("    ") and ":" in line:
            key, _, value = line.strip().partition(":")
            objects[obj][iface][key.strip()] = value.strip().strip("'")
    return objects


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _smart(drive: dict) -> dict:
    """Salud, temperatura, horas y desgaste a partir de UDisks (ATA o NVMe)."""
    ata, nvme = drive.get("Drive.Ata", {}), drive.get("NVMe.Controller", {})
    out = {"health": "Unknown", "temperature": None, "power_on_hours": None, "wear_pct": None}
    if ata.get("SmartSupported") == "true" and ata.get("SmartEnabled") == "true":
        failing = ata.get("SmartFailing") == "true"
        warn = (_num(ata.get("SmartNumAttributesFailing")) or 0) > 0 or (_num(ata.get("SmartNumBadSectors")) or 0) > 0
        out["health"] = "Bad" if failing else "Caution" if warn else "Good"
        kelvin = _num(ata.get("SmartTemperature"))
        out["temperature"] = round(kelvin - 273.15) if kelvin and kelvin > 0 else None
        seconds = _num(ata.get("SmartPowerOnSeconds"))
        out["power_on_hours"] = int(seconds // 3600) if seconds else None
    elif nvme.get("SmartUpdated") and nvme.get("SmartUpdated") != "0":
        warning = nvme.get("SmartCriticalWarning", "").strip("[]")
        out["health"] = "Caution" if warning else "Good"
        kelvin = _num(nvme.get("SmartTemperature"))
        out["temperature"] = round(kelvin - 273.15) if kelvin and kelvin > 0 else None
        hours = _num(nvme.get("SmartPowerOnHours"))
        out["power_on_hours"] = int(hours) if hours else None
    return out


def _nvme_hwmon_temp(name: str) -> float | None:
    folder = f"/sys/block/{name}/device"
    for sub in ("hwmon", "device/hwmon"):
        path = os.path.join(folder, sub)
        if os.path.isdir(path):
            for hw in sorted(os.listdir(path)):
                t = _read_int(os.path.join(path, hw, "temp1_input"))
                if t:
                    return round(t / 1000)
    return None


def _root_disk() -> str | None:
    """Disco físico que contiene "/" (atraviesa LVM y LUKS)."""
    import psutil

    dev = next((p.device for p in psutil.disk_partitions(all=False) if p.mountpoint == "/"), "")
    if not dev.startswith("/dev/"):
        return None
    name = os.path.basename(os.path.realpath(dev))
    for _ in range(8):
        if os.path.isdir(f"/sys/block/{name}") and not name.startswith("dm-"):
            return name
        parent = os.path.realpath(f"/sys/class/block/{name}/..")
        if os.path.basename(parent) != "block" and os.path.isdir(f"/sys/block/{os.path.basename(parent)}"):
            name = os.path.basename(parent)          # partición -> disco
            continue
        slaves = f"/sys/class/block/{name}/slaves"
        if os.path.isdir(slaves) and os.listdir(slaves):
            name = sorted(os.listdir(slaves))[0]      # dm -> dispositivo de debajo
            continue
        return name
    return name


def _disk_usage_for(disk: dict) -> dict | None:
    """Espacio ocupado sumando las particiones montadas del disco."""
    from core.linux.drives import DISK_FSTYPES, disk_usage

    total = used = 0.0
    seen = set()

    def walk(node):
        nonlocal total, used
        if node.get("fstype") in DISK_FSTYPES:
            for mp in node.get("mountpoints") or []:
                if mp and mp not in seen:
                    seen.add(mp)
                    usage = disk_usage(mp)
                    if usage:
                        total += usage["total"]
                        used += usage["used"]
                    break
        for child in node.get("children") or []:
            walk(child)

    walk(disk)
    if not total:
        return None
    free = total - used
    return {"total": total, "used": used, "free": free, "pct": round(used / total * 100, 1)}


def get_disk_health() -> dict:
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_lsblk = ex.submit(_run, ["lsblk", "-J", "-b", "-o",
                                   "NAME,TYPE,MODEL,SERIAL,SIZE,ROTA,TRAN,REV,PTTYPE,PHY-SEC,FSTYPE,MOUNTPOINTS"])
        f_udisks = ex.submit(_udisks)
        try:
            tree = json.loads(f_lsblk.result() or "{}").get("blockdevices", [])
        except ValueError:
            tree = []
        objects = f_udisks.result()

    root = _root_disk()
    disks_out = []
    for disk in tree:
        name = disk.get("name") or ""
        if disk.get("type") != "disk" or name.startswith(("zram", "loop", "ram")):
            continue
        block = objects.get(f"/org/freedesktop/UDisks2/block_devices/{name}", {}).get("Block", {})
        drive = objects.get(block.get("Drive", ""), {})
        smart = _smart(drive)
        if smart["temperature"] is None and name.startswith("nvme"):
            smart["temperature"] = _nvme_hwmon_temp(name)
        tran = (disk.get("tran") or "").lower()
        ssd = tran == "nvme" or disk.get("rota") in (False, "0", 0)
        disks_out.append({
            "device_id": name,
            "model": (disk.get("model") or drive.get("Drive", {}).get("Model") or f"Disco {name}").strip(),
            "serial": (disk.get("serial") or "—").strip(),
            "firmware": (disk.get("rev") or "—").strip(),
            "health": smart["health"],
            "op_status": "OK",
            "size_bytes": int(disk.get("size") or 0),
            "media_type": "SSD" if ssd else "HDD",
            "bus_type": _BUS.get(tran, tran.upper() or "Unknown"),
            "partition_style": (disk.get("pttype") or "—").upper(),
            "is_boot": name == root,
            "sector_size": disk.get("phy-sec"),
            "temperature": smart["temperature"],
            "power_on_hours": smart["power_on_hours"],
            "start_stop_cycles": None,
            "read_errors": None,
            "write_errors": None,
            "wear_pct": smart["wear_pct"],
            "disk_usage": _disk_usage_for(disk),
        })
    # El disco del sistema primero, como en Windows
    disks_out.sort(key=lambda d: (not d["is_boot"], d["device_id"]))
    return {"disks": disks_out, "ok": True}
