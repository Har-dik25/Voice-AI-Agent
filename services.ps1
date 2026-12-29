# Manage the two local containers on Docker Desktop or the provisioned project Docker host.
param([ValidateSet("up","status","stop")][string]$Action="up")
$ErrorActionPreference = "Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Action -eq "up" -and !(Test-Path -LiteralPath ".env")) {
        Copy-Item -LiteralPath ".env.example" -Destination ".env"
    }

    if (Get-Command docker.exe -ErrorAction SilentlyContinue) {
        switch ($Action) {
            "up"     { docker.exe compose up -d --wait --wait-timeout 600 }
            "status" { docker.exe compose ps }
            "stop"   { docker.exe compose stop }
        }
        exit $LASTEXITCODE
    }

    $engine = Join-Path $PSScriptRoot ".runtime\engine"
    if (!(Test-Path -LiteralPath "$engine\host.py") -or !(Test-Path -LiteralPath "$engine\known_hosts")) {
        throw "Install Docker Engine with Compose or Docker Desktop and run docker compose up -d --wait."
    }
    $compose = Get-Content -LiteralPath "$PSScriptRoot\compose.yaml" -Raw
    Set-Location -LiteralPath $engine
    $connection = @("-i","vm_key","-p","55222","-o","BatchMode=yes","-o","ConnectTimeout=15",
                    "-o","ServerAliveInterval=30","-o","UserKnownHostsFile=known_hosts","-o","StrictHostKeyChecking=yes")
    $running = Get-NetTCPConnection -State Listen -LocalPort 55222 -ErrorAction SilentlyContinue
    if (!$running) {
        if ($Action -ne "up") { Write-Output "The local Docker VM is stopped."; exit 0 }
        $env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".cache\uv"
        $python = uv python find --system --no-project 3.12
        if ($LASTEXITCODE -ne 0) { throw "Python 3.12 is required to launch this computer's Docker VM." }
        $hostProcess = Start-Process -FilePath $python -ArgumentList "host.py stable" -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput "$engine\host.log" -RedirectStandardError "$engine\host-error.log"
        Write-Output "Starting the local Docker VM. First boot may take several minutes."
        $deadline = (Get-Date).AddMinutes(12)
        do {
            Start-Sleep -Seconds 5
            if ($hostProcess.HasExited -or (Get-Date) -gt $deadline) {
                throw "Docker VM startup failed. Check .runtime\engine\serial.log and host-error.log."
            }
            if (Select-String -Path serial.log -Quiet -Pattern "SETUP_STATUS=[1-9]" -ErrorAction SilentlyContinue) {
                throw "VM setup failed. Check .runtime\engine\serial.log for the failing service."
            }
        } until (Select-String -Path serial.log -Quiet -Pattern "SETUP_STATUS=0" -ErrorAction SilentlyContinue)
    }
    switch ($Action) {
        "up" {
            $compose | ssh.exe @connection root@127.0.0.1 'cd /var/lib/shramii && cat > compose.yaml && docker compose up -d --wait --wait-timeout 600 && docker compose ps'
        }
        "status" { ssh.exe @connection root@127.0.0.1 'cd /var/lib/shramii && docker compose ps' }
        "stop" {
            ssh.exe @connection root@127.0.0.1 'cd /var/lib/shramii && docker compose stop -t 90 && sync && poweroff'
            $deadline = (Get-Date).AddMinutes(3)
            while (Get-NetTCPConnection -State Listen -LocalPort 55222 -ErrorAction SilentlyContinue) {
                if ((Get-Date) -gt $deadline) { throw "The VM has not finished shutting down." }
                Start-Sleep -Seconds 3
            }
            exit 0
        }
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
