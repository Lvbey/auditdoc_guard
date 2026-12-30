# AuditDoc Guard V1.0.0 Windows PowerShell 一键构建脚本
# 用法一：在资源管理器中右键本文件 -> "使用 PowerShell 运行"（结束后会停住等按键，不再闪退）
# 用法二：powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# 加 -NoPause 可在自动化/CI 中运行而不等待按键。
param([switch]$NoPause)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$logFile = Join-Path $PSScriptRoot "build_windows.log"
try { Start-Transcript -Path $logFile -Force | Out-Null } catch {}

# 让本进程中的 Python 输出统一用 UTF-8，避免中文报错乱码
$env:PYTHONUTF8 = "1"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

function Invoke-Step {
    param(
        [string]$Title,
        [scriptblock]$Action,
        [string]$FailHint
    )
    Write-Host ""
    Write-Host "=== $Title ===" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Action
    if ($LASTEXITCODE -ne 0) {
        throw "$FailHint（退出码：$LASTEXITCODE）"
    }
}

$exitCode = 0
try {
    # Windows PowerShell 5.1 会把外部程序写到 stderr 的普通提示（如 pip 的 WARNING）当作错误；
    # 若 ErrorActionPreference=Stop，脚本会在此处被莫名终止。因此这里由退出码来判断成败。
    $ErrorActionPreference = "Continue"

    Invoke-Step "[1/4] 安装运行与打包依赖" {
        python -m pip install -r requirements.txt pyinstaller pypdf
    } "依赖安装失败"

    Invoke-Step "[2/4] 运行全量单元测试门禁" {
        python -m unittest discover -s tests -v
    } "单元测试未通过，已终止打包"

    Invoke-Step "[3/4] 使用 PyInstaller 构建 Windows 独立程序" {
        # 用 python -m PyInstaller，避免用户级 Scripts 目录不在 PATH 时找不到 pyinstaller 命令
        python -m PyInstaller --clean --noconfirm packaging\auditdoc_guard.spec
    } "PyInstaller 构建失败"

    Write-Host ""
    Write-Host "=== [4/4] 尝试调用 Inno Setup 生成安装包 ===" -ForegroundColor Cyan
    $iscc = Get-Command iscc -ErrorAction SilentlyContinue
    if ($iscc) {
        $global:LASTEXITCODE = 0
        & $iscc.Source packaging\installer.iss
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup 打包失败（退出码：$LASTEXITCODE）" }
        Write-Host "构建完成！安装包位于 dist\installer\" -ForegroundColor Green
    } else {
        Write-Warning "未检测到 Inno Setup (iscc)，已完成绿色免安装目录构建：dist\AuditDocGuard\AuditDocGuard.exe"
    }
}
catch {
    $exitCode = 1
    Write-Host ""
    Write-Host "==========================================================" -ForegroundColor Red
    Write-Host "构建失败：$($_.Exception.Message)" -ForegroundColor Red
    if ($_.InvocationInfo -and $_.InvocationInfo.ScriptLineNumber) {
        Write-Host "出错位置：本脚本第 $($_.InvocationInfo.ScriptLineNumber) 行" -ForegroundColor Red
    }
    Write-Host "完整日志：$logFile" -ForegroundColor Yellow
    Write-Host "==========================================================" -ForegroundColor Red
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
    if (-not $NoPause -and $Host.Name -eq "ConsoleHost") {
        Write-Host ""
        Write-Host "构建结束（退出码：$exitCode）。按回车键关闭窗口..." -ForegroundColor Yellow
        try { Read-Host | Out-Null } catch {}
    }
}

exit $exitCode
