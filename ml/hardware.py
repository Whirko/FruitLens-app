"""Portable, read-only hardware report for the demo or training machine."""
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def available_command(name, *args):
    if not shutil.which(name):
        return None
    try:
        p = subprocess.run([name, *args], capture_output=True, text=True, timeout=15, errors="replace")
        return (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)


def hardware_report():
    report = dict(os=platform.platform(), python=sys.version.split()[0],
                  cpu=platform.processor() or platform.machine(),
                  free_gib=round(shutil.disk_usage(Path.cwd()).free / (1024**3), 2))
    if sys.platform == "win32":
        report["video_driver"] = available_command("powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion | ConvertTo-Json")
    elif sys.platform.startswith("linux"):
        pci = available_command("lspci", "-k") or ""
        lines = pci.splitlines()
        report["video_driver"] = ["\n".join(lines[i:i+4]) for i, line in enumerate(lines) if
                                  any(x in line for x in ("VGA compatible", "3D controller", "Display controller"))]
        report["cpu"] = next((s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                              if s.startswith("model name")), report["cpu"])
    report["nvidia_smi"] = available_command("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader")
    try:
        import torch
        report.update(torch=torch.__version__, cuda=torch.version.cuda, hip=torch.version.hip,
                      torch_gpu_available=torch.cuda.is_available())
        report["accelerators"] = [dict(name=torch.cuda.get_device_name(i),
            vram_gib=round(torch.cuda.get_device_properties(i).total_memory/2**30, 2)) for i in range(torch.cuda.device_count())]
    except ImportError:
        report["torch"] = None
    return report
