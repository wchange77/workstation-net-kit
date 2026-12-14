@echo off
setlocal
if not defined WNK_VC_TOOLS exit /b 2
if not defined WNK_SURFACE_SRC exit /b 2
if not defined WNK_SURFACE_OUT exit /b 2
call "%WNK_VC_TOOLS%" >nul
if errorlevel 1 exit /b 1
"%VCToolsInstallDir%bin\HostX64\x64\cl.exe" /nologo /TC /std:c11 /utf-8 /W4 /O2 /MT /LD "%WNK_SURFACE_SRC%" "/Fo%WNK_SURFACE_OUT%\WardSurface.obj" /link "/OUT:%WNK_SURFACE_OUT%\WardSurface.dll" "/IMPLIB:%WNK_SURFACE_OUT%\WardSurface.lib" /NOLOGO
exit /b %ERRORLEVEL%
