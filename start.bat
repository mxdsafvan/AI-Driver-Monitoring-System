@echo off
echo Starting SafeDrive AI System...

echo Launching Django Web Server...
start "SafeDrive Django Server" cmd /k "cd backend && call ..\myenv\Scripts\activate && python manage.py runserver"

echo Launching AI Detection Module...
start "SafeDrive AI Detection" cmd /k "cd backend\AI detections && call ..\..\myenv\Scripts\activate && python rating.py"

echo Successfully started both processes in separate windows!
echo You can close this window now.
