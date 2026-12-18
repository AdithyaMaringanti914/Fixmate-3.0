<#
.SYNOPSIS
    Build the FIXMATE clean-room native C++ WFP DLL (native_wfp/fixmate_wfp.dll).
    Automatically detects Visual Studio 2022 MSVC x64 or MinGW-w64 x64.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$srcDir = Join-Path $root 'native_wfp'
$buildDir = Join-Path $srcDir 'build'
New-Item -ItemType Directory -Force -Path $buildDir | Out-Null

$vcvars = 'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
$mingw64 = 'C:\msys64\mingw64\bin\g++.exe'
$ucrt64 = 'C:\msys64\ucrt64\bin\g++.exe'

if (Test-Path $vcvars) {
    Write-Host "[BUILD] Using Visual Studio 2022 MSVC x64..."
    cmake -S $srcDir -B $buildDir -G "Visual Studio 17 2022" -A x64
    cmake --build $buildDir --config Release
    Copy-Item -Force (Join-Path $buildDir 'Release\fixmate_wfp.dll') (Join-Path $buildDir 'fixmate_wfp.dll')
    Write-Host "[OK] Built $(Join-Path $buildDir 'fixmate_wfp.dll')"
    exit 0
}

$gpp = $null
if (Test-Path $ucrt64) { $gpp = $ucrt64 }
elseif (Test-Path $mingw64) { $gpp = $mingw64 }

if ($gpp) {
    Write-Host "[BUILD] Using MinGW-w64 x64 ($gpp)..."
    $outDll = Join-Path $buildDir 'fixmate_wfp.dll'
    & $gpp -shared -O2 -std=c++17 -DFIXMATE_WFP_EXPORTS -DUNICODE -D_UNICODE `
        (Join-Path $srcDir 'fixmate_wfp.cpp') -o $outDll -lfwpuclnt -lrpcrt4 -lws2_32 -ladvapi32
    Write-Host "[OK] Built $outDll"
    exit 0
}

Write-Warning "No 64-bit C++ compiler (MSVC x64 workload or MinGW-w64 x64) found on this machine."
Write-Warning "Install Visual Studio 'Desktop development with C++' or MSYS2 ucrt64/mingw64 g++ and re-run scripts\build_native_wfp.ps1."
Write-Warning "FIXMATE will automatically fall back to its direct Windows fwpuclnt.dll ctypes bridge for WFP operations."
exit 2
