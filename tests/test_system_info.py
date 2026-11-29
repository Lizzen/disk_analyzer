import time

import pytest

from core import system_info


@pytest.fixture
def windows_path(monkeypatch):
    """Prueba la lectura de PowerShell también al ejecutar los tests en Linux."""
    monkeypatch.setattr(system_info, "_IS_LINUX", False)


def _fake_ps(responses, calls=None):
    def run(script, timeout):
        if calls is not None:
            calls.append(script)
        for marker, value in responses.items():
            if marker in script:
                return value
        return None
    return run


def test_disk_health_uses_one_powershell_session(monkeypatch, windows_path):
    calls = []
    monkeypatch.setattr(system_info, "_run_ps", _fake_ps({
        "Get-PhysicalDisk": {
            # un solo disco: ConvertTo-Json devuelve un objeto, no una lista
            "physical": {"DeviceId": "0", "FriendlyName": "Micron", "HealthStatus": "Healthy",
                         "MediaType": "SSD", "BusType": "NVMe", "Size": 512},
            "disks": [{"Number": 0, "PartitionStyle": "GPT", "IsBoot": True}],
            "reliability": {"DeviceId": "0", "Temperature": 41, "PowerOnHours": 1200, "Wear": 0},
        },
    }, calls))
    disks = system_info.get_disk_health()["disks"]
    assert len(calls) == 1
    assert len(disks) == 1
    d = disks[0]
    assert (d["model"], d["health"], d["partition_style"], d["is_boot"]) == ("Micron", "Good", "GPT", True)
    assert d["temperature"] == 41 and d["power_on_hours"] == 1200
    assert d["wear_pct"] is None              # Wear=0 en SSD = dato no disponible


def test_disk_health_survives_powershell_failure(monkeypatch, windows_path):
    monkeypatch.setattr(system_info, "_run_ps", lambda script, timeout: None)
    assert system_info.get_disk_health() == {"disks": [], "ok": True}


def test_system_info_runs_queries_in_parallel_and_parses(monkeypatch, windows_path):
    def slow_ps(script, timeout):
        time.sleep(0.3)
        return _fake_ps({
            "Win32_Processor": {
                "cpu": {"Name": " AMD Ryzen 5 ", "NumberOfCores": 6, "NumberOfLogicalProcessors": 12},
                "ram": [{"Manufacturer": "X", "Capacity": 8, "Speed": 3200, "SMBIOSMemoryType": 26}],
                "sys": {"Manufacturer": "LENOVO", "Model": "82K2"},
                "bios": {"SMBIOSBIOSVersion": "1.0"},
                "os": {"Caption": "Windows 11", "BuildNumber": "26200", "BootUnix": int(time.time()) - 3600},
            },
            "Win32_VideoController": {"adapters": {"Name": "GTX 1650", "AdapterRAM": 4096}},
        })(script, timeout)

    monkeypatch.setattr(system_info, "_run_ps", slow_ps)
    monkeypatch.setattr(system_info, "_nvidia_temps", lambda: (time.sleep(0.3), [55.0])[1])
    monkeypatch.setattr(system_info, "_cpu_sample", lambda: (time.sleep(0.3), (10.0, [5.0, 15.0]))[1])

    t = time.perf_counter()
    info = system_info.get_system_info()
    assert time.perf_counter() - t < 0.8           # 4 tareas de 0,3 s a la vez, no 1,2 s
    assert info["cpu"]["name"] == "AMD Ryzen 5"
    assert info["cpu"]["load_pct"] == 10.0 and info["cpu"]["per_core_pct"] == [5.0, 15.0]
    assert info["ram"]["slots"][0]["type"] == "DDR4"
    assert info["gpus"][0]["name"] == "GTX 1650" and info["gpus"][0]["temperature"] == 55.0
    assert info["machine"]["model"] == "82K2"
    assert 3500 <= info["machine"]["uptime_sec"] <= 3700


def test_processes_fast_mode_skips_user_lookup():
    procs = system_info.get_processes(detailed=False)["processes"]
    assert procs and all(p["user"] == "" for p in procs)
    assert procs == sorted(procs, key=lambda p: p["mem"], reverse=True)


# ── controlador: precarga ──

pytest.importorskip("PySide6")


def test_controller_prefetch_does_not_duplicate_loads(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

    from desktop import system_controller

    QCoreApplication.instance() or QCoreApplication([])
    calls = {"info": 0, "disks": 0, "procs": 0}

    def slow(kind, value):
        def fn(*a, **k):
            calls[kind] += 1
            time.sleep(0.2)
            return value
        return fn

    monkeypatch.setattr(system_info, "get_system_info", slow("info", {"ok": True, "cpu": {"name": "x"}}))
    monkeypatch.setattr(system_info, "get_disk_health", slow("disks", {"disks": [{"model": "m"}]}))
    monkeypatch.setattr(system_info, "get_processes", slow("procs", {"processes": [{"pid": 1, "name": "a", "mem": 1}]}))

    ctl = system_controller.SystemController()
    ctl.prefetch()
    ctl.setActive(True)          # se abre la página mientras la precarga sigue en curso
    loop = QEventLoop()
    QTimer.singleShot(700, loop.quit)
    loop.exec()
    ctl.setActive(False)
    assert calls == {"info": 1, "disks": 1, "procs": 1}
    assert ctl.info["cpu"]["name"] == "x" and ctl.disks and ctl.processes

    ctl.setActive(True)          # segunda visita: solo se releen los procesos
    loop = QEventLoop()
    QTimer.singleShot(500, loop.quit)
    loop.exec()
    ctl.setActive(False)
    assert calls == {"info": 1, "disks": 1, "procs": 2}
    ctl.shutdown()
