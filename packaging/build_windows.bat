@echo off
REM chcp 65001 >nul
setlocal enabledelayedexpansion

echo ============================================================
echo   审计文档卫士 (AuditDoc Guard) V1.0.0 Windows 一键构建脚本
echo ============================================================

cd /d "%~dp0\.."

echo [1/4] 检查 Python 环境与依赖...
python --version || (echo 错误：未检测到 Python 3，请先安装 Python 3.10+ x64。 & exit /b 1)
pip install -r requirements.txt pyinstaller pypdf || (echo 错误：依赖安装失败。 & exit /b 1)

echo [2/4] 运行全量单元测试门禁...
python -m unittest discover -s tests -v || (echo 错误：单元测试未通过，已终止打包！ & exit /b 1)

echo [3/4] 使用 PyInstaller 构建独立桌面程序 (dist\AuditDocGuard)...
pyinstaller --clean --noconfirm packaging\auditdoc_guard.spec || (echo 错误：PyInstaller 构建失败。 & exit /b 1)

echo [4/4] 检查 Inno Setup 编译器 (ISCC.exe)...
where iscc >nul 2>nul
if %errorlevel%==0 (
    iscc packaging\installer.iss || (echo 错误：Inno Setup 打包失败。 & exit /b 1)
    echo 构建完成！安装包已生成于 dist\installer\ 目录。
) else (
    echo 提示：未在 PATH 中检测到 ISCC.exe，已跳过安装包编译。
    echo 可直接运行 dist\AuditDocGuard\AuditDocGuard.exe，或手动用 Inno Setup 打开 packaging\installer.iss 编译安装包。
)

endlocal
