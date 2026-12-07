# Установка (один раз) задачи планировщика "WoR RDP to console": кнопка в Telegram запускает её,
# и она возвращает сеанс Windows на монитор компьютера (отключает RDP).
# Задача выполняется с правами администратора, без расписания, только по запросу.
# Команда задачи записана в ней самой (не в файле), чтобы её нельзя было подменить без прав администратора.
# Удаление:  Unregister-ScheduledTask -TaskName 'WoR RDP to console'   (в PowerShell от администратора)
param([string]$User = "$env:USERDOMAIN\$env:USERNAME")

Add-Type -AssemblyName System.Windows.Forms
$title = 'Задача отключения RDP'

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try {
        Start-Process powershell.exe -Verb RunAs -ErrorAction Stop -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -User `"$User`""
    } catch {
        [System.Windows.Forms.MessageBox]::Show('Нужны права администратора. Задача не установлена.', $title) | Out-Null
    }
    exit
}

try {
    $command = '& ($env:SystemRoot + ''\System32\tscon.exe'') ([Diagnostics.Process]::GetCurrentProcess().SessionId) /dest:console'
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand $encoded"
    $principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName 'WoR RDP to console' -Action $action -Principal $principal -Settings $settings `
        -Description 'Вернуть сеанс на монитор компьютера (отключить RDP). Запускается из WoR Bot.' -Force -ErrorAction Stop | Out-Null
    [System.Windows.Forms.MessageBox]::Show("Задача установлена для пользователя $User.", $title) | Out-Null
} catch {
    [System.Windows.Forms.MessageBox]::Show("Не получилось установить задачу: $($_.Exception.Message)", $title) | Out-Null
    exit 1
}
