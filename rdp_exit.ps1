# Выход из удалённого рабочего стола с возвратом сеанса на монитор компьютера.
# Если просто закрыть окно RDP, сеанс остаётся отключённым, и BlueStacks не запускается
# (graphics init failed: err 1004). tscon возвращает сеанс на консоль, и бот продолжает работать.
# ВНИМАНИЕ: после этого компьютер остаётся разблокированным.

Add-Type -AssemblyName System.Windows.Forms

function Show-Note($text) {
    [System.Windows.Forms.MessageBox]::Show($text, 'Выход из удалённого стола') | Out-Null
}

if (-not [System.Windows.Forms.SystemInformation]::TerminalServerSession) {
    Show-Note 'Это не удалённый сеанс: ничего делать не нужно.'
    exit 0
}

# tscon требует прав администратора: перезапускаем себя с запросом UAC
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    try {
        Start-Process powershell.exe -Verb RunAs -ErrorAction Stop -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`""
    } catch {
        Show-Note 'Нужны права администратора. Сеанс не переключён.'
    }
    exit
}

$sessionId = (Get-Process -Id $PID).SessionId
& "$env:SystemRoot\System32\tscon.exe" $sessionId /dest:console
if ($LASTEXITCODE -ne 0) {
    Show-Note "Не получилось переключить сеанс (tscon, код $LASTEXITCODE). Не отключайтесь: бот не сможет запускать эмулятор."
}
