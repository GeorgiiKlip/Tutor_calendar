$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::InputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$a = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]::Descendants
function Find-Controls($window, $pattern) {
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue($window)
    while ($queue.Count) {
        $node = $queue.Dequeue()
        foreach ($child in $node.FindAll([Windows.Automation.TreeScope]::Children, [Windows.Automation.Condition]::TrueCondition)) {
            if ($child.Current.ControlType -eq [Windows.Automation.ControlType]::Document) { continue }
            if ($child.Current.ClassName -match $pattern) { $child }
            else { $queue.Enqueue($child) }
        }
    }
}
function Get-Group($window) {
    foreach ($group in Find-Controls $window '^(Home)?SpaceView(Deprecated)?$') {
        if ($group.Current.Name -match '^Группа вкладок (.+) содержит (\d+) вклад\S* текущая$') {
            return @{name=$Matches[1]; count=[int]$Matches[2]}
        }
    }
}
function Get-Targets {
    $result = @{}
    foreach ($w in $a::RootElement.FindAll([Windows.Automation.TreeScope]::Children, [Windows.Automation.Condition]::TrueCondition)) {
        if ($w.Current.ClassName -ne 'Chrome_Yandex_WidgetWin_1') { continue }
        if ((Get-Process -Id $w.Current.ProcessId).Name -ne 'browser') { continue }
        $group = Get-Group $w
        if (!$group) { continue }
        $key = switch ($group.name.Trim()) {
            '2 window' { 'call' }
            'window 2' { 'call' }
            'работа' { 'board' }
            default { continue }
        }
        if (!$key) { continue }
        if ($result.ContainsKey($key)) { throw "Группа «$($group.name)» активна в нескольких окнах." }
        $result[$key] = $w
    }
    return $result
}
try {
    $request = [Console]::ReadLine() | ConvertFrom-Json
    $targets = Get-Targets
    $names = @{call='2 window'; board='Работа'}
    foreach ($key in 'call','board') {
        if ($request.$key -and !$targets[$key]) {
            throw "Откройте группу «$($names[$key])» в отдельном окне Яндекс Браузера и сделайте её активной."
        }
    }
    if ($request.check) {
        foreach ($key in $targets.Keys) {
            $w = $targets[$key]
            $group = Get-Group $w
            Write-Output "$key $($w.Current.NativeWindowHandle) $($group.name)"
        }
        exit 0
    }
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class TutorWindow {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool SetPhysicalCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern bool GetPhysicalCursorPos(out Point point);
    public struct Point {public int x,y;}
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags,int x,int y,int data,UIntPtr extra);
    public static void Click(int x,int y) {
        Point p;
        if(!GetPhysicalCursorPos(out p) || !SetPhysicalCursorPos(x,y)) return;
        mouse_event(6,0,0,0,UIntPtr.Zero);
        SetPhysicalCursorPos(p.x,p.y);
    }
}
"@
    foreach ($key in 'call','board') {
        $url = $request.$key
        if (!$url) { continue }
        $w = $targets[$key]
        $handle = [IntPtr]$w.Current.NativeWindowHandle
        if ([TutorWindow]::IsIconic($handle)) { [void][TutorWindow]::ShowWindow($handle, 9) }
        [void][TutorWindow]::SetForegroundWindow($handle)
        Start-Sleep -Milliseconds 100
        if ([TutorWindow]::GetForegroundWindow() -ne $handle) {
            $w.SetFocus()
            Start-Sleep -Milliseconds 200
        }
        $before = Get-Group $w
        if ([TutorWindow]::GetForegroundWindow() -ne $handle -or !$before -or
            ($before.name -ne $names[$key] -and !($key -eq 'call' -and $before.name -eq 'window 2'))) {
            throw "Не удалось активировать окно «$($names[$key])»."
        }
        $keys = New-Object -ComObject WScript.Shell
        for ($attempt=0; $attempt -lt 3; $attempt++) {
            if ([TutorWindow]::GetForegroundWindow() -ne $handle) { throw 'Окно потеряло фокус.' }
            if ($attempt -eq 0) {
                $field = Find-Controls $w '^SmartboxEditField$' | Select-Object -First 1
                $rect = $field.Current.BoundingRectangle
                if (!$field.Current.IsOffscreen -and $rect.Width -gt 50 -and [TutorWindow]::GetForegroundWindow() -eq $handle) {
                    [TutorWindow]::Click([int]($rect.X+$rect.Width/2),[int]($rect.Y+$rect.Height/2))
                }
            } else { $keys.SendKeys('^l') }
            Start-Sleep -Milliseconds 350
            $edit = $a::FocusedElement
            if ($edit.Current.ClassName -eq 'SmartboxEditField' -and $edit.Current.ProcessId -eq $w.Current.ProcessId) { break }
        }
        if ($attempt -eq 3 -or [TutorWindow]::GetForegroundWindow() -ne $handle) { throw "Не удалось выбрать адресную строку. $($edit.Current.ClassName)" }
        $value = $edit.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
        $value.SetValue($url)
        Start-Sleep -Milliseconds 120
        if (!$edit.Current.HasKeyboardFocus -or [TutorWindow]::GetForegroundWindow() -ne $handle -or
            $value.Current.Value -cne $url) { throw 'Не удалось подтвердить адрес в Яндекс Браузере.' }
        $keys.SendKeys('%{ENTER}')
        for ($i=0; $i -lt 8; $i++) {
            Start-Sleep -Milliseconds 150
            $after = Get-Group $w
            if ($after.name -eq $before.name -and $after.count -gt $before.count) { break }
        }
        if ($i -eq 8) { throw "Не удалось подтвердить новую вкладку в группе «$($before.name)»." }
    }
} catch {
    Write-Output $_.Exception.Message
    exit 1
}






