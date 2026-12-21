@echo off
rem Starts mcp_launch.py on a Python that exists: the one the Triple MSI installed (TRIPLE_PYTHON),
rem else the Windows Python launcher. mcp_launch.py then finds the Python that has Triple.
if defined TRIPLE_PYTHON if exist "%TRIPLE_PYTHON%" (
  "%TRIPLE_PYTHON%" -I "%~dp0mcp_launch.py" %*
  exit /b
)
py -3 -I "%~dp0mcp_launch.py" %*
