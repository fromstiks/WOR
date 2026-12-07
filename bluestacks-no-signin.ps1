# BlueStacks 5: отключить приглашения войти (Google Play Games / now.gg)
# и запуск Play Store при старте -> сразу домашний экран.
# Запускать, когда BlueStacks ЗАКРЫТ (иначе он перезапишет конфиг при выходе).

$conf = "D:\Soft\BS\BlueStacks_nxt\bluestacks.conf"

if (Get-Process -Name "HD-Player" -ErrorAction SilentlyContinue) {
    Write-Host "Сначала закройте BlueStacks (HD-Player запущен)." -ForegroundColor Yellow
    exit 1
}
if (-not (Test-Path $conf)) { Write-Host "Не найден $conf"; exit 1 }

$backup = "$conf.bak_" + (Get-Date -Format "yyyyMMdd_HHmmss")
Copy-Item $conf $backup
Write-Host "Бэкап: $backup"

$changes = [ordered]@{
    'bst.launch_store_on_boot'                  = '0'  # не открывать Play Store при запуске
    'bst.enable_sigin_gamelaunch'               = '0'  # не просить вход при запуске игр
    'bst.feature.nowgg_login_popup'             = '0'  # окно входа now.gg
    'bst.feature.show_guest_signin'             = '0'  # гостевой вход
    'bst.instance.Pie64.google_login_popup_shown' = '1'  # попап входа в Google считать показанным
}

$text = [IO.File]::ReadAllText($conf)
foreach ($k in $changes.Keys) {
    $pattern = '(?m)^' + [regex]::Escape($k) + '=".*"$'
    $line = "$k=`"$($changes[$k])`""
    if ($text -match $pattern) { $text = [regex]::Replace($text, $pattern, $line) }
    else { $text = $text.TrimEnd("`r","`n") + "`r`n" + $line + "`r`n" }
    Write-Host "  $line"
}
[IO.File]::WriteAllText($conf, $text, (New-Object Text.UTF8Encoding $false))
Write-Host "Готово. Запустите BlueStacks." -ForegroundColor Green
