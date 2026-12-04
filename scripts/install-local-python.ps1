$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root '.runtime'
$python = Join-Path $runtime 'python.exe'
$marker = Join-Path $runtime 'install-complete.txt'
$archive = Join-Path $runtime 'python-embed.zip'
$bootstrap = Join-Path $runtime 'get-pip.py'
New-Item -ItemType Directory -Force -Path $runtime | Out-Null
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'A 64-bit Windows installation is required.' }
    if (Test-Path -LiteralPath $marker) { Remove-Item -LiteralPath $marker -Force }
    $venvPython = Join-Path $root '.venv\Scripts\python.exe'
    $selected = $null
    if (Test-Path -LiteralPath $venvPython) {
        & $venvPython -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 1)"
        if ($LASTEXITCODE -eq 0) { $selected = $venvPython }
    }
    if (-not $selected) {
        $candidates = @()
        $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($launcher) {
            try {
                $candidate = & $launcher.Source -3.12-64 -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $candidate) { $candidates += $candidate }
            } catch { }
        }
        $command = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($command -and $command.Source -notmatch 'WindowsApps') { $candidates += $command.Source }
        foreach ($candidate in $candidates) {
            & $candidate -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 1)"
            if ($LASTEXITCODE -eq 0) {
                Write-Host 'Using installed Python 3.12 to create a project virtual environment...'
                & $candidate -m venv (Join-Path $root '.venv')
                if ($LASTEXITCODE -ne 0) { throw 'Could not create the project virtual environment.' }
                $selected = $venvPython
                break
            }
        }
    }
    if ($selected) {
        Write-Host 'Installing application dependencies...'
        & $selected -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
        & $selected -m pip check
        if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed.' }
        Set-Content -LiteralPath $marker -Value '.venv\Scripts\pythonw.exe' -Encoding ASCII
        Write-Host 'Installation complete.'
        exit 0
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if (-not (Test-Path -LiteralPath $python)) {
        Write-Host 'Downloading Python 3.12.8 from python.org...'
        Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath $runtime -Force
    }
    $pth = Join-Path $runtime 'python312._pth'
    $content = Get-Content -LiteralPath $pth
    if ($content -notcontains 'import site') {
        $content = $content | ForEach-Object { if ($_.Trim() -eq '#import site') { 'import site' } else { $_ } }
        Set-Content -LiteralPath $pth -Value $content -Encoding ASCII
    }
    if (-not (Test-Path -LiteralPath (Join-Path $runtime 'Lib\site-packages\pip'))) {
        Write-Host 'Downloading pip bootstrap from bootstrap.pypa.io...'
        Invoke-WebRequest -UseBasicParsing -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile $bootstrap
        & $python $bootstrap --no-warn-script-location
        if ($LASTEXITCODE -ne 0) { throw 'pip installation failed.' }
    }
    Write-Host 'Installing application dependencies...'
    & $python -m pip install --disable-pip-version-check --no-warn-script-location -r (Join-Path $root 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed.' }
    Set-Content -LiteralPath $marker -Value '.runtime\pythonw.exe' -Encoding ASCII
    Write-Host 'Installation complete.'
} catch {
    Write-Host "Installation failed: $_" -ForegroundColor Red
    exit 1
}

