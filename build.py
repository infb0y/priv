"""
Build script — Gera o executável protegido do Painel Gamer Pro.

Proteções aplicadas:
  1. PyArmor 8   — ofusca bytecode Python (impossível ler o source)
  2. PyInstaller — empacota tudo em um .exe único e autoextraível
  3. UPX          — compressão adicional do .exe (opcional)

Uso:
    pip install pyarmor pyinstaller
    python build.py

Saída:
    dist/PainelGamerPro.exe   ← distribua este arquivo ao cliente
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT    = Path(__file__).parent
DIST    = ROOT / "dist"
BUILD   = ROOT / "build"
OBFUSC  = ROOT / "_obfuscated"   # pasta temporária do PyArmor

APP_NAME    = "KeefPerfect"
ENTRY_POINT = "main.py"

# Ícone (opcional — coloque um .ico aqui)
ICON_PATH = ROOT / "assets" / "icon.ico"

# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def run(cmd: list[str], **kwargs):
    print(f"\n>>> {' '.join(cmd)}")
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        print(f"[ERRO] Comando falhou com código {result.returncode}")
        sys.exit(result.returncode)


def clean():
    """Remove artefatos de builds anteriores."""
    for d in (DIST, BUILD, OBFUSC):
        if d.exists():
            shutil.rmtree(d)
            print(f"Removido: {d}")


# ------------------------------------------------------------------
# Passo 1 — PyArmor: ofuscar todo o código-fonte
# ------------------------------------------------------------------

def obfuscate():
    print("\n" + "="*60)
    print(" PASSO 1: Ofuscando com PyArmor")
    print("="*60)

    # Arquivos e pastas a ofuscar (excluir server/ — não vai no cliente)
    sources = [
        str(ROOT / ENTRY_POINT),
        str(ROOT / "ui"),
        str(ROOT / "modules"),
        str(ROOT / "license"),
    ]

    cmd = [
        "pyarmor", "gen",
        "--output", str(OBFUSC),
        "--recursive",
        *sources,
    ]
    run(cmd)
    print(f"Código ofuscado em: {OBFUSC}")


# ------------------------------------------------------------------
# Passo 2 — PyInstaller: empacotar em .exe
# ------------------------------------------------------------------

def package():
    print("\n" + "="*60)
    print(" PASSO 2: Empacotando com PyInstaller")
    print("="*60)

    entry = OBFUSC / ENTRY_POINT

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",            # tudo em um único .exe
        "--windowed",           # sem janela de console
        "--name", APP_NAME,
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        # Dados necessários em runtime (PyArmor runtime)
        "--add-data", f"{OBFUSC / 'pyarmor_runtime_000000'}:pyarmor_runtime_000000",
    ]

    # Ícone personalizado
    if ICON_PATH.exists():
        cmd += ["--icon", str(ICON_PATH)]

    # PyArmor ofusca os imports — PyInstaller não consegue rastreá-los
    # automaticamente. Declarar todos os pacotes locais explicitamente.
    cmd += [
        "--paths", str(OBFUSC),
        "--hidden-import", "ui",
        "--hidden-import", "ui.app",
        "--hidden-import", "ui.booster",
        "--hidden-import", "ui.dashboard",
        "--hidden-import", "ui.drivers",
        "--hidden-import", "ui.login_screen",
        "--hidden-import", "ui.power",
        "--hidden-import", "ui.widgets",
        "--hidden-import", "modules",
        "--hidden-import", "modules.hardware",
        "--hidden-import", "modules.system_control",
        "--hidden-import", "modules.settings",
        "--hidden-import", "license",
        "--hidden-import", "license.client",
        "--hidden-import", "license.config",
        "--hidden-import", "license.fingerprint",
        "--hidden-import", "ui.fps",
    ]

    # Dependências externas
    cmd += [
        "--hidden-import", "customtkinter",
        "--hidden-import", "psutil",
        "--hidden-import", "wmi",
        "--hidden-import", "pynvml",
        "--hidden-import", "requests",
        "--hidden-import", "winreg",
        "--hidden-import", "pystray",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "uuid",
        "--hidden-import", "hashlib",
        "--hidden-import", "hmac",
        "--hidden-import", "platform",
        "--hidden-import", "subprocess",
        "--hidden-import", "threading",
        "--hidden-import", "datetime",
        "--hidden-import", "json",
        "--hidden-import", "os",
        "--hidden-import", "sys",
    ]


    cmd.append(str(entry))
    run(cmd)

    exe = DIST / f"{APP_NAME}.exe"
    if exe.exists():
        size_mb = exe.stat().st_size / (1024 * 1024)
        print(f"\n✓  Executável gerado: {exe}  ({size_mb:.1f} MB)")
    else:
        print("[AVISO] Executável não encontrado após build.")


# ------------------------------------------------------------------
# Passo 3 — Anti-debug: adicionar manifesto de admin + verificações
# ------------------------------------------------------------------

def patch_manifest():
    """Embed a UAC requireAdministrator manifest so Windows prompts for elevation."""
    manifest = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="requireAdministrator" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
</assembly>"""
    manifest_file = BUILD / f"{APP_NAME}.exe.manifest"
    manifest_file.parent.mkdir(parents=True, exist_ok=True)
    manifest_file.write_text(manifest, encoding="utf-8")
    print(f"Manifesto gerado: {manifest_file}")


# ------------------------------------------------------------------
# Alternativa sem PyArmor (PyInstaller direto)
# ------------------------------------------------------------------

def package_simple():
    """Build sem PyArmor — bootloader customizado + noupx reduzem falsos positivos."""
    print("\n" + "="*60)
    print(" BUILD (sem PyArmor, bootloader customizado)")
    print("="*60)

    _HIDDEN = [
        "ui", "ui.app", "ui.booster", "ui.dashboard", "ui.drivers",
        "ui.login_screen", "ui.power", "ui.widgets", "ui.fps",
        "modules", "modules.hardware", "modules.system_control", "modules.settings",
        "license", "license.client", "license.config", "license.fingerprint",
        "customtkinter", "psutil", "wmi", "pynvml", "requests", "winreg",
        "pystray", "pystray._win32",
        "win32pdh", "win32api", "win32con",
        "uuid", "hashlib", "hmac", "platform", "subprocess",
        "threading", "datetime", "json", "os", "sys",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--noupx",
        "--name", APP_NAME,
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        "--collect-all", "customtkinter",
        "--exclude-module", "flask",
        "--exclude-module", "sqlite3",
        # Bundla a pasta assets dentro do exe
        "--add-data", f"{ROOT / 'assets'}:assets",
    ]

    for h in _HIDDEN:
        cmd += ["--hidden-import", h]

    if ICON_PATH.exists():
        cmd += ["--icon", str(ICON_PATH)]

    cmd.append(str(ROOT / ENTRY_POINT))
    run(cmd)

    exe = DIST / f"{APP_NAME}.exe"
    if exe.exists():
        size_mb = exe.stat().st_size / (1024 * 1024)
        print(f"\n✓  Executável gerado: {exe}  ({size_mb:.1f} MB)")


# ------------------------------------------------------------------
# Verificação de instalação
# ------------------------------------------------------------------

def check_tools() -> dict[str, bool]:
    tools = {}
    # PyArmor 9.x é chamado via comando direto, não como módulo Python
    checks = {
        "pyarmor":     ["pyarmor", "--version"],
        "PyInstaller": [sys.executable, "-m", "PyInstaller", "--version"],
    }
    for name, cmd in checks.items():
        result = subprocess.run(cmd, capture_output=True)
        tools[name] = result.returncode == 0
        status = "✓" if tools[name] else "✗ (não instalado)"
        print(f"  {name}: {status}")
    return tools


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("╔══════════════════════════════════════╗")
    print("║   PAINEL GAMER PRO — Build Script    ║")
    print("╚══════════════════════════════════════╝\n")

    print("Verificando ferramentas:")
    tools = check_tools()

    clean()

    if tools.get("PyInstaller"):
        # PyArmor removido intencionalmente — causa falsos positivos em antivírus.
        # Bootloader compilado do zero para hash único.
        print("\nModo: PyInstaller com bootloader customizado (sem PyArmor)")
        package_simple()
    else:
        print("\nInstale o PyInstaller:")
        print("  pip install pyinstaller")
        sys.exit(1)

    print("\n" + "="*60)
    print(" BUILD CONCLUÍDO")
    print(f" Arquivo: {DIST / (APP_NAME + '.exe')}")
    print("="*60)
    print("\nIMPORTANTE antes de distribuir:")
    print("  1. Suba o server/server.py em um VPS")
    print("  2. Defina ADMIN_KEY no servidor")
    print("  3. Atualize license/config.py com a URL do servidor")
    print("  4. Rode este build.py novamente para gerar o .exe final")
