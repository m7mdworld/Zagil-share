@echo off
py -m pip install -r requirements.txt || exit /b 1
py -m unittest discover -s tests || exit /b 1
py -m PyInstaller --noconfirm --onedir --name FileTransfer --paths app --add-data "app/templates;templates" app/main.py
