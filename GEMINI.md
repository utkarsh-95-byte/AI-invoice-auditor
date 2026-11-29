# Local Docker Environment

- Host OS: Windows 11.
- Docker Engine is installed inside WSL 2 (Debian).
- Docker Desktop is not installed.
- Debian and Docker storage are located on D drive.
- WSL resource limits: 3 GB RAM, 4 logical processors, 2 GB swap.
- Project directory: `C:\Users\hp\Desktop\capstone-2-invoice_auditor-2-main`

When executing Docker commands from Windows PowerShell, always prefix them with `wsl -d Debian`.

Examples:

```powershell
wsl -d Debian docker images
wsl -d Debian docker ps -a
wsl -d Debian docker info
wsl -d Debian docker stats --no-stream
```

For project-specific Docker Compose commands, use:

```powershell
wsl -d Debian --cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main docker compose ps
```

Use the same pattern for building images, starting containers, checking logs, executing tests inside containers and debugging services.

If the Docker daemon is not running, execute:

```powershell
wsl -d Debian sudo service docker start
```

If sudo requires an interactive password, ask the user to start the service manually.

After implementing changes, verify them by building the affected services, inspecting container logs, checking health endpoints and running relevant tests.

Do not install Docker Desktop, remove persistent volumes, or unnecessarily rebuild unaffected services. Be mindful of the limited RAM available.
