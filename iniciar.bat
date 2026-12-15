@echo off
rem Arranca Flask en local en http://127.0.0.1:8765 (Apache/XAMPP puede exponerlo en el puerto 8766)
cd /d "%~dp0"
if "%SECRET_KEY%"=="" (
  for /f %%i in ('.venv\Scripts\python -c "import secrets;print(secrets.token_hex(32))"') do set SECRET_KEY=%%i
)
call .venv\Scripts\activate.bat
flask --app app run --host 127.0.0.1 --port 8765
