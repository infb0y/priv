"""
Painel Gamer Pro — entry point.
Requires administrator privileges for power management and process control.
"""
import os
import sys
import ctypes


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _elevate():
    executable = sys.executable
    # When running via python.exe or py.exe, switch to pythonw.exe so the
    # elevated child process also has no console window.
    base = os.path.basename(executable).lower()
    if base in ("python.exe", "py.exe"):
        candidate = os.path.join(os.path.dirname(executable), "pythonw.exe")
        if not os.path.exists(candidate):
            import shutil
            found = shutil.which("pythonw.exe")
            if found:
                candidate = found
        if os.path.exists(candidate):
            executable = candidate
    args = " ".join(f'"{a}"' for a in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, args, None, 1)
    sys.exit(0)


def main():
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass

    if not _is_admin():
        _elevate()
        return

    import customtkinter as ctk
    from ui.app import GamingPanel
    from ui.login_screen import LoginScreen
    from license import client as lic

    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    # Check cache BEFORE creating the window so we know immediately whether
    # to show it or keep it hidden during the login screen.
    cached = lic.validate_cached()
    needs_login = not (cached and cached.valid)

    app = GamingPanel(start_hidden=needs_login)

    if not needs_login:
        app.set_client_info(cached.client_name, cached.activated_at or "", cached.expires_at or "")
        app.mainloop()
        return

    # First run or expired cache — keep window hidden until login succeeds.
    def on_success(client_name: str, activated_at: str, expires_at: str):
        app.set_client_info(client_name, activated_at, expires_at)
        app.deiconify()
        app.lift()
        app.focus_force()

    def on_fail():
        app.destroy()
        sys.exit(0)

    LoginScreen(app, on_success=on_success, on_fail=on_fail)
    app.mainloop()


if __name__ == "__main__":
    main()
