"""Información del equipo: discos físicos, CPU/RAM/GPU y procesos (Windows).

Compartido por la API web (api.py) y la aplicación de escritorio (desktop/).
Todas las funciones son lentas (PowerShell/WMI): llamarlas fuera del hilo de UI.
"""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

# En Linux los mismos datos salen de core/linux/system_info.py (sin PowerShell)
_IS_LINUX = sys.platform.startswith("linux")

_NO_WINDOW = 0x08000000
# Salida en UTF-8 para que nombres con acentos lleguen bien a Python
_PS_PREFIX = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "


def _run_ps(script: str, timeout: float):
    """Ejecuta un script de PowerShell y devuelve su salida JSON (None si falla)."""
    try:
        r = subprocess.run(
            ["powershell", "-NonInteractive", "-NoProfile", "-Command", _PS_PREFIX + script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=_NO_WINDOW,
        )
        raw = r.stdout.strip()
        return json.loads(raw) if raw else None
    except Exception:
        return None


def _as_list(value) -> list:
    """ConvertTo-Json devuelve un objeto si hay un solo elemento y una lista si hay varios."""
    if value is None:
        return []
    if isinstance(value, dict):
        return [value]
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _first(value) -> dict:
    items = _as_list(value)
    return items[0] if items else {}


# Una sola sesión de PowerShell por grupo de consultas: arrancar PowerShell y
# cargar el módulo Storage es lo que más tarda, no las consultas en sí.
_DISKS_SCRIPT = (
    "$o = @{}; $pd = @(Get-PhysicalDisk); "
    "$o.physical = $pd | Select-Object DeviceId,FriendlyName,HealthStatus,"
    "OperationalStatus,Size,MediaType,BusType,SerialNumber,FirmwareVersion; "
    "$o.disks = Get-Disk | Select-Object Number,HealthStatus,OperationalStatus,"
    "PartitionStyle,IsBoot,IsSystem,LogicalSectorSize,PhysicalSectorSize; "
    # temperatura, horas, ciclos: requiere admin en muchos equipos
    "try { $o.reliability = $pd | Get-StorageReliabilityCounter -ErrorAction Stop | "
    "Select-Object DeviceId,Temperature,PowerOnHours,StartStopCycleCount,"
    "ReadErrorsTotal,WriteErrorsTotal,Wear } catch {}; "
    "$o | ConvertTo-Json -Compress -Depth 4"
)

_MACHINE_SCRIPT = (
    "$o = @{}; "
    "$o.cpu = Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,"
    "NumberOfLogicalProcessors,MaxClockSpeed,CurrentClockSpeed,LoadPercentage; "
    "$o.ram = Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer,"
    "Capacity,Speed,SMBIOSMemoryType; "
    "$o.sys = Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,"
    "TotalPhysicalMemory; "
    "$o.bios = Get-CimInstance Win32_BIOS | Select-Object SMBIOSBIOSVersion; "
    "$o.os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,"
    "BuildNumber,@{n='BootUnix';e={[int64](([DateTimeOffset]$_.LastBootUpTime).ToUnixTimeSeconds())}}; "
    "try { $o.temp = Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature "
    "-ErrorAction Stop | Select-Object CurrentTemperature } catch {}; "
    "$o | ConvertTo-Json -Compress -Depth 4"
)

# Aparte: Win32_VideoController puede tardar ~20 s en portátiles con dos GPU
_GPU_SCRIPT = (
    "$o = @{}; "
    "$o.adapters = Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,"
    "CurrentHorizontalResolution,CurrentVerticalResolution,DriverVersion; "
    "try { $o.engines = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
    "-ErrorAction Stop | Select-Object Name,UtilizationPercentage } catch {}; "
    "try { $o.memory = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory "
    "-ErrorAction Stop | Select-Object Name,DedicatedUsage,SharedUsage } catch {}; "
    "$o | ConvertTo-Json -Compress -Depth 4"
)


def _nvidia_temps() -> list:
    """Temperatura de cada GPU NVIDIA con nvidia-smi ([] si no hay)."""
    temps: list[float | None] = []
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=_NO_WINDOW,
        )
        if r.returncode == 0:
            for line in r.stdout.strip().splitlines():
                try:
                    temps.append(float(line.strip()))
                except ValueError:
                    temps.append(None)
    except Exception:
        pass
    return temps


def _cpu_sample() -> tuple:
    import psutil

    return psutil.cpu_percent(interval=0.5), psutil.cpu_percent(interval=0.3, percpu=True)


def system_drives() -> list[str]:
    """Letras de unidad presentes ("C:", "D:"...) usando la API de Windows."""
    drives = []
    if sys.platform == "win32":
        try:
            import ctypes
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                if bitmask & 1:
                    drives.append(f"{letter}:")
                bitmask >>= 1
        except Exception:
            drives = ["C:"]
    else:
        drives = ["/"]
    return drives


def get_disk_health() -> dict:
    """
    Información de discos físicos via Get-PhysicalDisk + Get-Disk + shutil.
    No requiere permisos de administrador. Funciona con NVMe, SATA y USB.
    Temperatura y datos SMART se intentan via StorageReliabilityCounter (requiere admin);
    si no están disponibles se devuelve null y el frontend lo indica claramente.
    """
    if _IS_LINUX:
        from core.linux.system_info import get_disk_health as linux_disks
        return linux_disks()
    import shutil

    data = _run_ps(_DISKS_SCRIPT, timeout=40) or {}
    raw1 = _as_list(data.get("physical"))
    gdisk_map = {str(d.get("Number", "")): d for d in _as_list(data.get("disks"))}
    rel_map = {str(d.get("DeviceId", "")): d for d in _as_list(data.get("reliability"))}

    # ── 4. Uso de disco (shutil) por letra de unidad ─────────────────────────
    drives = system_drives()
    usage_map: dict[str, dict] = {}
    for drv in drives:
        try:
            total, used, free = shutil.disk_usage(drv + "\\")
            usage_map[drv.upper()] = {"total": total, "used": used, "free": free,
                                      "pct": round(used / total * 100, 1) if total else 0}
        except Exception:
            pass

    # ── 5. Combinar todo ──────────────────────────────────────────────────────
    health_norm = {"Healthy": "Good", "Warning": "Caution", "Unhealthy": "Bad"}
    disks_out = []

    for disk in raw1:
        dev_id    = str(disk.get("DeviceId", ""))
        model     = disk.get("FriendlyName") or disk.get("Model") or f"Disco {dev_id}"
        serial    = disk.get("SerialNumber") or "—"
        firmware  = disk.get("FirmwareVersion") or "—"
        health_r  = disk.get("HealthStatus", "Unknown")
        health    = health_norm.get(health_r, health_r or "Unknown")
        op_status = disk.get("OperationalStatus", "Unknown")
        size_b    = int(disk.get("Size") or 0)
        media     = disk.get("MediaType", "Unspecified")
        bus       = disk.get("BusType", "Unknown")

        # Datos de Get-Disk complementarios
        gd = gdisk_map.get(dev_id, {})
        partition_style = gd.get("PartitionStyle", "—")
        is_boot         = bool(gd.get("IsBoot", False))
        sector_size     = gd.get("PhysicalSectorSize") or gd.get("LogicalSectorSize")

        # Datos de StorageReliabilityCounter (pueden ser None si no hay permisos)
        rc = rel_map.get(dev_id, {})
        temperature     = rc.get("Temperature")       # °C o None
        power_on_hours  = rc.get("PowerOnHours")      # horas o None
        start_stop      = rc.get("StartStopCycleCount")
        read_errors     = rc.get("ReadErrorsTotal")
        write_errors    = rc.get("WriteErrorsTotal")
        _wear_raw = rc.get("Wear")
        # Wear=0 en NVMe/SSD casi siempre significa "dato no disponible del fabricante",
        # no desgaste real. Solo mostrarlo si es > 0 o si es HDD (donde 0 sí puede ser válido).
        _is_ssd = (media or "").lower() not in ("hdd", "hard disk drive", "unspecified")
        wear_pct = None if (_wear_raw == 0 and _is_ssd) else _wear_raw

        # Uso de disco: tomar la primera unidad del sistema asociada
        disk_usage = None
        for drv_letter, usg in usage_map.items():
            # Aproximación: C: es la unidad de sistema → asignar al disco de boot
            if is_boot and drv_letter == "C:":
                disk_usage = usg
                break
        if disk_usage is None and usage_map:
            disk_usage = next(iter(usage_map.values()))

        disks_out.append({
            "device_id":      dev_id,
            "model":          model,
            "serial":         serial,
            "firmware":       firmware,
            "health":         health,
            "op_status":      op_status,
            "size_bytes":     size_b,
            "media_type":     media,
            "bus_type":       bus,
            "partition_style": partition_style,
            "is_boot":        is_boot,
            "sector_size":    sector_size,
            # Datos de fiabilidad (None si no hay permisos de admin)
            "temperature":        temperature,
            "power_on_hours":     power_on_hours,
            "start_stop_cycles":  start_stop,
            "read_errors":        read_errors,
            "write_errors":       write_errors,
            "wear_pct":           wear_pct,
            # Uso de espacio
            "disk_usage":     disk_usage,
        })

    return {"disks": disks_out, "ok": True}


# ── Información del sistema ────────────────────────────────────────────────────

def get_system_info() -> dict:
    """CPU, RAM, GPU y equipo. CPU load/freq via psutil; resto via WMI."""
    if _IS_LINUX:
        from core.linux.system_info import get_system_info as linux_info
        return linux_info()
    import psutil

    # Equipo, GPU, nvidia-smi y muestreo de CPU a la vez: el total es el del más lento
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_machine = ex.submit(_run_ps, _MACHINE_SCRIPT, 30)
        f_gpu = ex.submit(_run_ps, _GPU_SCRIPT, 45)
        f_nvidia = ex.submit(_nvidia_temps)
        f_cpu = ex.submit(_cpu_sample)
        machine = f_machine.result() or {}
        gpu = f_gpu.result() or {}
        gpu_temps = f_nvidia.result()
        cpu_load, cpu_per_core = f_cpu.result()

    # ── CPU ──────────────────────────────────────────────────────────────────
    cpu_wmi = _first(machine.get("cpu"))
    cpu_freq = psutil.cpu_freq()

    # Temperatura CPU via MSAcpi_ThermalZoneTemperature (requiere admin)
    cpu_temp = None
    temp_raw = _as_list(machine.get("temp"))
    if temp_raw:
        # valor en décimas de Kelvin → Celsius
        raw_val = temp_raw[0].get("CurrentTemperature")
        if raw_val:
            cpu_temp = round((raw_val / 10.0) - 273.15, 1)

    # ── RAM ──────────────────────────────────────────────────────────────────
    vm = psutil.virtual_memory()
    ram_slots = []
    for s in _as_list(machine.get("ram")):
        mtype = {26: "DDR4", 34: "DDR5", 24: "DDR3", 20: "DDR2"}.get(s.get("SMBIOSMemoryType", 0), "DDR")
        ram_slots.append({
            "manufacturer": s.get("Manufacturer", "—"),
            "capacity":     int(s.get("Capacity") or 0),
            "speed_mhz":    s.get("Speed"),
            "type":         mtype,
        })

    # ── GPU ──────────────────────────────────────────────────────────────────
    gpu_wmi_raw = _as_list(gpu.get("adapters"))

    # GPU utilización via PerfCounters (no requiere admin)
    gpu_util_raw = _as_list(gpu.get("engines"))
    # Sumar utilización 3D por LUID
    luid_3d: dict[str, int] = {}
    for e in (gpu_util_raw or []):
        name = e.get("Name", "")
        if "engtype_3D" in name:
            # extraer luid
            parts = name.split("_luid_")
            luid = parts[1].split("_phys_")[0] if len(parts) > 1 else "default"
            luid_3d[luid] = luid_3d.get(luid, 0) + int(e.get("UtilizationPercentage") or 0)

    # GPU memoria dedicada por LUID
    gpu_mem_raw = _as_list(gpu.get("memory"))
    luid_mem: dict[str, dict] = {}
    for m in (gpu_mem_raw or []):
        name = m.get("Name", "")
        parts = name.split("luid_")
        luid = parts[1].split("_phys_")[0] if len(parts) > 1 else "default"
        luid_mem[luid] = {
            "dedicated_used": int(m.get("DedicatedUsage") or 0),
            "shared_used":    int(m.get("SharedUsage") or 0),
        }

    gpus = []
    for idx, g in enumerate((gpu_wmi_raw or [])):
        name = (g.get("Name") or "GPU").strip()
        adapter_ram = int(g.get("AdapterRAM") or 0)
        # Buscar LUID con mayor uso dedicado (heurística para asociar GPU WMI↔PerfCounter)
        best_luid = max(luid_mem, key=lambda k: luid_mem[k]["dedicated_used"], default=None)
        util_3d   = luid_3d.get(best_luid, 0) if best_luid else 0
        mem_info  = luid_mem.get(best_luid, {}) if best_luid else {}
        gpu_temp = gpu_temps[idx] if idx < len(gpu_temps) else None
        gpus.append({
            "name":             name,
            "vram_bytes":       adapter_ram,
            "resolution":       f"{g.get('CurrentHorizontalResolution')}×{g.get('CurrentVerticalResolution')}"
                                if g.get("CurrentHorizontalResolution") else None,
            "driver":           g.get("DriverVersion"),
            "utilization_pct":  util_3d,
            "vram_used_bytes":  mem_info.get("dedicated_used"),
            "vram_shared_bytes":mem_info.get("shared_used"),
            "temperature":      gpu_temp,
        })

    # ── Equipo ────────────────────────────────────────────────────────────────
    sys_raw = _first(machine.get("sys"))
    bios_raw = _first(machine.get("bios"))
    os_raw = _first(machine.get("os"))

    # Tiempo encendido: PowerShell ya da el arranque en segundos Unix
    uptime_sec = None
    boot = os_raw.get("BootUnix")
    if isinstance(boot, (int, float)) and boot > 0:
        uptime_sec = int(time.time() - boot)

    return {
        "ok": True,
        "machine": {
            "manufacturer": sys_raw.get("Manufacturer", "—"),
            "model":        sys_raw.get("Model", "—"),
            "os":           os_raw.get("Caption", "—"),
            "os_version":   os_raw.get("Version"),
            "os_build":     os_raw.get("BuildNumber"),
            "bios_version": bios_raw.get("SMBIOSBIOSVersion"),
            "uptime_sec":   uptime_sec,
        },
        "cpu": {
            "name":         (cpu_wmi.get("Name") or "—").strip(),
            "cores":        cpu_wmi.get("NumberOfCores"),
            "threads":      cpu_wmi.get("NumberOfLogicalProcessors"),
            "max_mhz":      cpu_wmi.get("MaxClockSpeed"),
            "current_mhz":  round(cpu_freq.current) if cpu_freq else cpu_wmi.get("CurrentClockSpeed"),
            "load_pct":     cpu_load,
            "per_core_pct": cpu_per_core,
            "temperature":  cpu_temp,
        },
        "ram": {
            "total":      vm.total,
            "used":       vm.used,
            "available":  vm.available,
            "pct":        vm.percent,
            "slots":      ram_slots,
        },
        "gpus": gpus,
    }


def get_processes(detailed: bool = True) -> dict:
    """Lista de procesos con CPU%, RAM, PID. Usando psutil.

    detailed=False solo lee nombre, PID y memoria: averiguar el usuario de cada
    proceso es lo que más tarda.
    """
    import psutil
    attrs = ['pid', 'name', 'memory_info']
    if detailed:
        attrs += ['cpu_percent', 'status', 'username']
    procs = []
    for p in psutil.process_iter(attrs):
        try:
            info = p.info
            mem = info.get('memory_info')
            procs.append({
                "pid":    info['pid'],
                "name":   info['name'] or "—",
                "cpu":    round(info.get('cpu_percent') or 0, 1),
                "mem":    mem.rss if mem else 0,
                "status": info.get('status', ''),
                "user":   info.get('username', ''),
            })
        except Exception:
            pass
    procs.sort(key=lambda x: x['mem'], reverse=True)
    return {"ok": True, "processes": procs}
