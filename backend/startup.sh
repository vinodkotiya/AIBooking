#!/bin/bash
# Azure App Service (Linux, Python) startup command.
# Set as the app's Startup Command: bash startup.sh
gunicorn -k uvicorn.workers.UvicornWorker -w "${WEB_CONCURRENCY:-1}" -b "0.0.0.0:${PORT:-8000}" --timeout 120 app.main:app
