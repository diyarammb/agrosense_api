# Farm Management App - Backend

Flask backend API for the Farm Management System.

## Prerequisites

- Python 3.11+

## Installation

```bash
cd backend
pip install flask flask-cors openai requests pillow
```

Or if using the replit environment, dependencies are already installed.

## Running the Application

```bash
python run.py
```

The backend API will be available at http://localhost:8000

## API Endpoints

### Dashboard
- `GET /api/dashboard` - Get dashboard overview data

### Crop Planning
- `GET /api/crops` - Get list of available crops
- `POST /api/crop-plan` - Create a crop plan

### Weather
- `GET /api/weather?location={location}` - Get weather data for location

### Soil Monitoring
- `GET /api/soil-moisture?field={field}` - Get soil moisture data for field

### Pest Detection
- `POST /api/pest-detection` - Upload image for AI pest detection (multipart/form-data)

### Activities
- `GET /api/activities` - Get farm activities
- `POST /api/activities` - Add new activity

## Environment Variables

Copy `.env.example` to `.env` and set the five `MYSQL_*` values. On Hostinger,
use `127.0.0.1` as the database host when the app and database share the same
hosting account. Do not use the phpMyAdmin web address as the MySQL host.

Check `GET /api/health` after deployment. It returns HTTP 200 only when the
backend can connect to MySQL.

### Optional:
- `OPENAI_API_KEY` - For AI-powered pest detection (uses sample data if not provided)
- `WEATHER_API_KEY` - For live weather data from OpenWeatherMap (uses sample data if not provided)

The app works with sample data if API keys are not provided, making it easy to test locally.
