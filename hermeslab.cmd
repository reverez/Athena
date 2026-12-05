@echo off
rem Hermes-Lab entry point for cmd.exe: hermeslab status | start | ask | chat | agent | task ... | stop
pushd "%~dp0"
"%~dp0runtimes\strata-0.2.24\control\python\python.exe" -B -m hermeslab %*
set code=%ERRORLEVEL%
popd
exit /b %code%
