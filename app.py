from flask import Flask, request, jsonify
from flask_bcrypt import Bcrypt
from flask_mysqldb import MySQL
from flask_jwt_extended import JWTManager,jwt_required, get_jwt_identity,create_access_token
import MySQLdb.cursors
from flask_cors import CORS
from datetime import datetime, timedelta
import requests
import os
from openai import OpenAI
import base64
import json
from urllib.parse import unquote, urlparse
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

app = Flask(__name__)
CORS(app)
bcrypt = Bcrypt(app)
database_url = os.environ.get('DATABASE_URL')
if database_url:
    parsed_database_url = urlparse(database_url)
    if parsed_database_url.scheme not in ('mysql', 'mysql+mysqldb'):
        raise ValueError('DATABASE_URL must use the mysql:// scheme')
    app.config['MYSQL_HOST'] = parsed_database_url.hostname
    app.config['MYSQL_PORT'] = parsed_database_url.port or 3306
    app.config['MYSQL_USER'] = unquote(parsed_database_url.username or '')
    app.config['MYSQL_PASSWORD'] = unquote(parsed_database_url.password or '')
    app.config['MYSQL_DB'] = unquote(parsed_database_url.path.lstrip('/'))
else:
    app.config['MYSQL_HOST'] = os.environ.get('MYSQL_HOST', '127.0.0.1')
    app.config['MYSQL_PORT'] = int(os.environ.get('MYSQL_PORT', '3306'))
    app.config['MYSQL_USER'] = os.environ.get('MYSQL_USER', '')
    app.config['MYSQL_PASSWORD'] = os.environ.get('MYSQL_PASSWORD', '')
    app.config['MYSQL_DB'] = os.environ.get('MYSQL_DB', '')
app.config['MYSQL_CONNECT_TIMEOUT'] = int(os.environ.get('MYSQL_CONNECT_TIMEOUT', '10'))
app.config["JWT_SECRET_KEY"] = os.environ.get('JWT_SECRET_KEY', 'change-me-in-production')
jwt = JWTManager(app)
mysql = MySQL(app)


openai_api_key = os.environ.get('OPENAI_API_KEY')
client = OpenAI(api_key=openai_api_key) if openai_api_key else None
CROP_DATA = {
    'wheat': {'season': 'Winter', 'duration': '120-150 days', 'soil': 'Loamy', 'water': 'Moderate'},
    'rice': {'season': 'Summer', 'duration': '90-150 days', 'soil': 'Clay', 'water': 'High'},
    'corn': {'season': 'Spring', 'duration': '90-120 days', 'soil': 'Loamy', 'water': 'Moderate'},
    'cotton': {'season': 'Spring', 'duration': '150-180 days', 'soil': 'Black', 'water': 'Moderate'},
    'soybeans': {'season': 'Spring', 'duration': '90-120 days', 'soil': 'Loamy', 'water': 'Moderate'},
    'tomatoes': {'season': 'Spring', 'duration': '60-90 days', 'soil': 'Sandy Loam', 'water': 'High'}
}


@app.route('/')
def home():
    return "✅ AgroSense Backend is Running! Visit /api endpoints."
    
@app.route('/api/health')
def health():
    """Deployment health check that verifies the configured database."""
    try:
        cursor = mysql.connection.cursor()
        cursor.execute('SELECT 1')
        cursor.fetchone()
        cursor.close()
        return jsonify({'status': 'ok', 'database': 'connected'})
    except Exception:
        app.logger.exception('Database health check failed')
        return jsonify({'status': 'error', 'database': 'unavailable'}), 503


# auth api here 
@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json() or {}
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')

    if not username or not email or not password:
        return jsonify({'error': 'All fields are required'}), 400

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute('SELECT * FROM users WHERE email = %s', (email,))
    user = cursor.fetchone()

    if user:
        return jsonify({'error': 'Email already registered'}), 400

    hashed_pw = bcrypt.generate_password_hash(password).decode('utf-8')
    cursor.execute('INSERT INTO users (username, email, password, createdAt) VALUES (%s, %s, %s, NOW())',
                   (username, email, hashed_pw))
    mysql.connection.commit()
    cursor.close()

    return jsonify({'message': 'User registered successfully'})



# login api 
@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    email = data.get('email')
    password = data.get('password')

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute('SELECT * FROM users WHERE email = %s', (email,))
    user = cursor.fetchone()

    if not user or not bcrypt.check_password_hash(user['password'], password):
        return jsonify({'error': 'Invalid email or password'}), 401

    token = create_access_token(identity=user['id'])
    return jsonify({
        'message': 'Login successful',
        'token': token,
        'user': {
            'username': user['username'],
            'email': user['email']
        }
    })

# profile api 

@app.route('/api/profile', methods=['GET'])
@jwt_required()
def profile():
    id = get_jwt_identity()

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, username, email FROM users WHERE id = %s", (id,))
    user = cursor.fetchone()
    cursor.close()

    if not user:
        return jsonify({"error": "User not found"}), 404

    return jsonify({
        "id": user[0],
        "name": user[1],
        "email": user[2]
    })

# auth end here 

@app.route('/api/crops', methods=['GET'])
def get_crops():
    crops_list = []
    for name, details in CROP_DATA.items():
        crops_list.append({
            'id': name,
            'name': name.capitalize(),
            'season': details['season'],
            'duration': details['duration'],
            'soilType': details['soil'],
            'waterRequirement': details['water']
        })
    return jsonify(crops_list)

@app.route('/api/crop-plans', methods=['GET'])
def get_crop_plans():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM crop_plans ORDER BY created_at DESC")
    rows = cur.fetchall()
    cur.close()

    plans = []
    for row in rows:
        plans.append({
            'id': row[0],
            'crop': row[1],
            'area': row[2],
            'plantingDate': row[3],
            'expectedHarvestDate': row[4],
            'soilType': row[5],
            'waterRequirement': row[6],
            'season': row[7],
        })

    return jsonify(plans)


@app.route('/api/crop-plan', methods=['POST'])
def create_crop_plan():
    data = request.get_json() or {}
    crop_name = data.get('crop', '').lower()
    area = data.get('area', 0)
    planting_date = data.get('plantingDate', '')

    if crop_name not in CROP_DATA:
        return jsonify({'error': 'Crop not found'}), 404

    crop_info = CROP_DATA[crop_name]
    duration_days = int(crop_info['duration'].split('-')[0])

    planting = datetime.strptime(planting_date, '%Y-%m-%d')
    harvest = planting + timedelta(days=duration_days)

    # Save plan in MySQL
    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO crop_plans (crop, area, planting_date, expected_harvest_date, soil_type, water_requirement, season)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (
        crop_name.capitalize(),
        area,
        planting_date,
        harvest.strftime('%Y-%m-%d'),
        crop_info['soil'],
        crop_info['water'],
        crop_info['season']
    ))
    mysql.connection.commit()
    cur.close()

    plan = {
        'crop': crop_name.capitalize(),
        'area': area,
        'plantingDate': planting_date,
        'expectedHarvestDate': harvest.strftime('%Y-%m-%d'),
        'soilType': crop_info['soil'],
        'waterRequirement': crop_info['water'],
        'season': crop_info['season'],
        'tasks': [
            {'week': 1, 'task': 'Land preparation and soil testing'},
            {'week': 2, 'task': 'Sowing/Planting'},
            {'week': 4, 'task': 'First fertilizer application'},
            {'week': 6, 'task': 'Irrigation management check'},
            {'week': 8, 'task': 'Pest monitoring and control'},
            {'week': 10, 'task': 'Second fertilizer application'},
            {'week': 12, 'task': 'Pre-harvest preparations'}
        ]
    }

    return jsonify(plan)

@app.route('/api/crop-plan/<int:plan_id>', methods=['DELETE'])
def delete_crop_plan(plan_id):
    try:
        cur = mysql.connection.cursor()

        # Check if plan exists
        cur.execute("SELECT * FROM crop_plans WHERE id = %s", (plan_id,))
        plan = cur.fetchone()

        if not plan:
            cur.close()
            return jsonify({'error': 'Plan not found'}), 404

        # Delete the plan
        cur.execute("DELETE FROM crop_plans WHERE id = %s", (plan_id,))
        mysql.connection.commit()
        cur.close()

        return jsonify({'message': f'Crop plan with ID {plan_id} deleted successfully'})
    
    except Exception as e:
        print("Error deleting plan:", e)
        return jsonify({'error': 'Failed to delete plan'}), 500

@app.route('/api/weather', methods=['GET'])
def get_weather():
    location = request.args.get('location', 'Hyderabad,Sindh,PK')
    try:
        api_key = os.environ.get('WEATHER_API_KEY', '4a68d89c0c6cfe5a974ee1c724e171c9')
        if not api_key:
            return jsonify({
                'location': location,
                'current': {
                    'temperature': 25,
                    'condition': 'Partly Cloudy',
                    'humidity': 65,
                    'windSpeed': 12,
                    'rainfall': 0
                },
                'forecast': [
                    {'day': 'Mon', 'temp': 26, 'condition': 'Sunny'},
                    {'day': 'Tue', 'temp': 24, 'condition': 'Cloudy'},
                    {'day': 'Wed', 'temp': 23, 'condition': 'Rainy'},
                    {'day': 'Thu', 'temp': 25, 'condition': 'Sunny'},
                    {'day': 'Fri', 'temp': 27, 'condition': 'Sunny'},
                    {'day': 'Sat', 'temp': 28, 'condition': 'Partly Cloudy'},
                    {'day': 'Sun', 'temp': 26, 'condition': 'Sunny'}
                ],
                'alert': 'Using sample data. Add WEATHER_API_KEY for live data.'
            })

        url = f'https://api.openweathermap.org/data/2.5/weather?q={location}&appid={api_key}&units=metric'
        response = requests.get(url)
        data = response.json()

        if data.get('cod') != 200:
            return jsonify({
                'error': data.get('message', 'Unable to fetch weather data'),
                'location': location
            }), 404

        return jsonify({
            'location': f"{data['name']}, {data['sys']['country']}",
            'current': {
                'temperature': data['main']['temp'],
                'condition': data['weather'][0]['main'],
                'humidity': data['main']['humidity'],
                'windSpeed': data['wind']['speed'],
                'rainfall': data.get('rain', {}).get('1h', 0)
            }
        })

    except Exception as e:
        print("Weather API Error:", e)
        return jsonify({'error': str(e)}), 500

@app.route('/api/soil-moisture', methods=['GET'])
def get_soil_moisture():
    field = request.args.get('field', 'Field 1')
    moisture_data = {
        'field': field,
        'currentMoisture': 45,
        'optimalRange': {'min': 40, 'max': 60},
        'status': 'Good',
        'lastUpdated': datetime.now().isoformat(),
        'history': [
            {'time': '00:00', 'moisture': 42},
            {'time': '04:00', 'moisture': 44},
            {'time': '08:00', 'moisture': 46},
            {'time': '12:00', 'moisture': 45},
            {'time': '16:00', 'moisture': 43},
            {'time': '20:00', 'moisture': 45}
        ],
        'recommendation': 'Soil moisture is at optimal level. Continue regular irrigation schedule.'
    }
    
    return jsonify(moisture_data)

@app.route('/api/pest-detection', methods=['POST'])
def detect_pest():
    if 'image' not in request.files:
        return jsonify({'error': 'No image provided'}), 400

    image_file = request.files['image']

    try:
        print("Reading image for pest detection...")
        image_bytes = image_file.read()
        base64_image = base64.b64encode(image_bytes).decode('utf-8')

        api_key = os.environ.get('OPENAI_API_KEY', '')
        if not api_key:
            return jsonify({
                'detected': True,
                'pest': 'Sample Pest Detection',
                'confidence': 85,
                'severity': 'Moderate',
                'treatment': 'Sample data - Add OPENAI_API_KEY to enable real pest detection.',
                'preventiveMeasures': [
                    'Regular field monitoring',
                    'Crop rotation practices',
                    'Use of resistant varieties'
                ]
            })

        print("Sending image to OpenAI...")
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": """Analyze this image for plant pests or diseases. 
Return ONLY valid JSON like:
{
  "detected": true/false,
  "pest": "name of pest or disease",
  "confidence": 0-100,
  "severity": "Low/Moderate/High",
  "treatment": "recommended treatment",
  "preventiveMeasures": ["measure1", "measure2", "measure3"]
}
If none detected, set detected=false and add an "analysis" note with health advice.
Do NOT include explanations or markdown outside JSON."""
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=500
        )

        result_text = response.choices[0].message.content.strip()
        print("AI response received:", result_text)

        try:
            result = json.loads(result_text)
        except Exception as e:
            print("JSON parsing error:", e)
            result = {
                "detected": True,
                "pest": "Unstructured response",
                "confidence": 70,
                "severity": "Moderate",
                "analysis": result_text[:800],
                "treatment": "Please review the above AI analysis for details.",
                "preventiveMeasures": [
                    "Monitor pest activity closely",
                    "Maintain soil health and hygiene",
                    "Consult local expert for verification"
                ]
            }

        return jsonify(result)

    except Exception as e:
        print("Error in pest detection:", e)
        return jsonify({'error': str(e)}), 500

@app.route('/api/activities', methods=['GET'])
def get_activities():
    cur = mysql.connection.cursor()
    cur.execute("SELECT id, date, activity, field_name, type FROM activities ORDER BY id DESC")
    rows = cur.fetchall()
    cur.close()

    activities = []
    for row in rows:
        activities.append({
            'id': row[0],
            'date': str(row[1]),
            'activity': row[2],
            'field': row[3],
            'type': row[4]
        })
    return jsonify(activities)


# POST: Add a new activity
@app.route('/api/activities', methods=['POST'])
def add_activity():
    data = request.get_json()
    date = data.get('date')
    activity = data.get('activity')
    field = data.get('field')
    type_ = data.get('type')

    cur = mysql.connection.cursor()
    cur.execute(
        "INSERT INTO activities (date, activity, field_name, type) VALUES (%s, %s, %s, %s)",
        (date, activity, field, type_)
    )
    mysql.connection.commit()
    new_id = cur.lastrowid
    cur.close()

    new_activity = {
        'id': new_id,
        'date': date,
        'activity': activity,
        'field': field,
        'type': type_
    }

    return jsonify(new_activity), 201
 

@app.route('/api/dashboard', methods=['GET'])
def get_dashboard():
    cur = mysql.connection.cursor()

    # ---- Total Area (from crop_planning table) ----
    cur.execute("SELECT SUM(area) FROM crop_plans")
    total_area = cur.fetchone()[0] or 0

    # ---- Active Crops ----
    cur.execute("SELECT COUNT(*) FROM crop_plans")
    active_crops = cur.fetchone()[0]

    # ---- Pending Tasks ----
    cur.execute("SELECT COUNT(*) FROM activities")
    tasks = cur.fetchone()[0]

    # ---- Alerts (you can later make this from moisture or events table) ----
    alerts = 2

    # ---- Recent Alerts (Static for now, could be from alert_logs) ----
    recent_alerts = [
        {'id': 1, 'message': 'Low soil moisture in Field 2', 'severity': 'warning'},
        {'id': 2, 'message': 'Heavy rain expected tomorrow', 'severity': 'info'}
    ]

    # ---- Upcoming Tasks (from activities table) ----
    cur.execute("""
        SELECT id, activity, date 
        FROM activities 
        WHERE date >= CURDATE() 
        ORDER BY date ASC 
        LIMIT 3
    """)
    rows = cur.fetchall()
    upcoming_tasks = [
        {
            'id': r[0],
            'task': r[1],
            'dueDate': r[2].strftime('%Y-%m-%d') if r[2] else None
        } for r in rows
    ]

    dashboard_data = {
        'totalArea': total_area,
        'activeCrops': active_crops,
        'alerts': alerts,
        'tasks': tasks,
        'recentAlerts': recent_alerts,
        'upcomingTasks': upcoming_tasks
    }

    cur.close()
    return jsonify(dashboard_data)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)
