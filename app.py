from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import os
import uuid
import jwt
import bcrypt
from datetime import datetime, timedelta
from functools import wraps
import logging
import threading
import json

from database import db
from detector import VideoDetector
from middleware import log_request, track_metrics, get_metrics

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__, 
            static_folder='frontend/build',
            static_url_path='')
CORS(app)

# Настройки
UPLOAD_FOLDER = 'uploads'
SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-change-this')
REFRESH_SECRET_KEY = os.getenv('REFRESH_SECRET_KEY', 'your-refresh-secret-key')
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['SECRET_KEY'] = SECRET_KEY

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Инициализация детектора
detector = VideoDetector()


def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        
        if not token:
            logger.warning(f"Missing token from {request.remote_addr}")
            return jsonify({'error': 'Токен отсутствует'}), 401
        
        if token.startswith('Bearer '):
            token = token[7:]
        
        try:
            data = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
            current_user = data['username']
            user_role = data.get('role', 'user')
        except jwt.ExpiredSignatureError:
            logger.warning(f"Expired token from {request.remote_addr}")
            return jsonify({'error': 'Токен истек'}), 401
        except jwt.InvalidTokenError:
            logger.warning(f"Invalid token from {request.remote_addr}")
            return jsonify({'error': 'Неверный токен'}), 401
        
        request.current_user = current_user
        request.user_role = user_role
        
        return f(*args, **kwargs)
    return decorated


def generate_access_token(username, role='user'):
    payload = {
        'username': username,
        'role': role,
        'exp': datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        'iat': datetime.utcnow(),
        'type': 'access'
    }
    return jwt.encode(payload, SECRET_KEY, algorithm='HS256')


def generate_refresh_token(username):
    payload = {
        'username': username,
        'exp': datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        'iat': datetime.utcnow(),
        'type': 'refresh'
    }
    return jwt.encode(payload, REFRESH_SECRET_KEY, algorithm='HS256')


# ========== АВТОРИЗАЦИЯ ==========

@app.route('/api/register', methods=['POST'])
@track_metrics
def register():
    data = request.json
    
    if not data:
        return jsonify({'error': 'Нет данных'}), 400
    
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Логин и пароль обязательны'}), 400
    
    if len(password) < 4:
        return jsonify({'error': 'Пароль должен быть не менее 4 символов'}), 400
    
    hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    
    try:
        with db.get_cursor(commit=True) as cur:
            cur.execute("""
                INSERT INTO users (username, password_hash)
                VALUES (%s, %s) RETURNING id
            """, (username, hashed.decode('utf-8')))
            user_id = cur.fetchone()['id']
            
            logger.info(f"New user registered: {username}")
            
            return jsonify({'success': True, 'message': 'Пользователь создан'}), 201
    except Exception as e:
        logger.error(f"Registration error: {e}")
        return jsonify({'error': 'Пользователь уже существует'}), 400


@app.route('/api/login', methods=['POST'])
@track_metrics
def login():
    data = request.json
    
    if not data:
        return jsonify({'error': 'Нет данных'}), 400
    
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Логин и пароль обязательны'}), 400
    
    try:
        with db.get_cursor() as cur:
            cur.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cur.fetchone()
            
            if not user:
                return jsonify({'error': 'Пользователь не найден'}), 401
            
            if bcrypt.checkpw(password.encode('utf-8'), user['password_hash'].encode('utf-8')):
                access_token = generate_access_token(username, user['role'])
                refresh_token = generate_refresh_token(username)
                
                logger.info(f"User logged in: {username}")
                
                return jsonify({
                    'success': True,
                    'access_token': access_token,
                    'refresh_token': refresh_token,
                    'username': username,
                    'role': user['role']
                })
            else:
                return jsonify({'error': 'Неверный пароль'}), 401
    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


@app.route('/api/verify', methods=['GET'])
@token_required
@track_metrics
def verify():
    return jsonify({
        'success': True,
        'username': request.current_user,
        'role': request.user_role
    })


@app.route('/api/refresh', methods=['POST'])
@track_metrics
def refresh():
    data = request.json
    refresh_token = data.get('refresh_token')
    
    if not refresh_token:
        return jsonify({'error': 'Отсутствует refresh токен'}), 400
    
    try:
        payload = jwt.decode(refresh_token, REFRESH_SECRET_KEY, algorithms=['HS256'])
        
        if payload.get('type') != 'refresh':
            return jsonify({'error': 'Неверный тип токена'}), 400
        
        username = payload['username']
        
        with db.get_cursor() as cur:
            cur.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cur.fetchone()
            
            if not user:
                return jsonify({'error': 'Пользователь не найден'}), 404
            
            new_access_token = generate_access_token(username, user['role'])
            
            logger.info(f"Token refreshed for: {username}")
            
            return jsonify({
                'success': True,
                'access_token': new_access_token
            })
    except jwt.ExpiredSignatureError:
        return jsonify({'error': 'Refresh токен истек'}), 401
    except jwt.InvalidTokenError:
        return jsonify({'error': 'Неверный refresh токен'}), 401


# ========== ВИДЕО ==========

@app.route('/api/videos', methods=['POST'])
@token_required
@track_metrics
def create_video():
    if 'video' not in request.files:
        return jsonify({'error': 'Файл не передан'}), 400
    
    file = request.files['video']
    
    if file.filename == '':
        return jsonify({'error': 'Файл не выбран'}), 400
    
    allowed_extensions = {'.mp4', '.avi', '.mov'}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed_extensions:
        return jsonify({'error': 'Недопустимый формат'}), 400
    
    video_id = str(uuid.uuid4())[:8]
    filename = f"{video_id}_{file.filename}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    
    try:
        file.save(filepath)
    except Exception as e:
        logger.error(f"Failed to save file: {e}")
        return jsonify({'error': f'Ошибка сохранения: {str(e)}'}), 500
    
    try:
        with db.get_cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (request.current_user,))
            user = cur.fetchone()
            user_id = user['id'] if user else None
        
        processed_filename, stats = detector.process(filepath, file.filename)
        
        with db.get_cursor(commit=True) as cur:
            cur.execute("""
                INSERT INTO videos (
                    id, filename, saved_name, status, user_id, 
                    vehicles_count, processing_time, max_vehicles_in_frame,
                    avg_density, congestion_percent, intensity_per_minute, fps,
                    class_distribution
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                video_id, file.filename, processed_filename, 'processed', user_id,
                stats['unique_vehicles'], stats['processing_time'], stats['max_vehicles_in_frame'],
                stats['avg_density'], stats['congestion_percent'], stats['intensity_per_minute'],
                stats['fps'], json.dumps(stats['class_distribution'])
            ))
        
        if os.path.exists(filepath):
            os.remove(filepath)
        
        logger.info(f"Video uploaded by {request.current_user}: {video_id}")
        
        return jsonify({'success': True, 'id': video_id}), 201
        
    except Exception as e:
        logger.error(f"Processing error: {e}")
        return jsonify({'error': f'Ошибка обработки: {str(e)}'}), 500


@app.route('/api/videos', methods=['GET'])
@token_required
@track_metrics
def get_all_videos():
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT v.id, v.filename, v.status, v.upload_date, v.vehicles_count,
                       v.processing_time, v.max_vehicles_in_frame,
                       v.avg_density, v.congestion_percent, v.intensity_per_minute,
                       u.username as user
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE u.username = %s
                ORDER BY v.upload_date DESC
            """, (request.current_user,))
            videos = cur.fetchall()
        
        # Конвертируем datetime в строку
        result = []
        for v in videos:
            v_dict = dict(v)
            if 'upload_date' in v_dict and v_dict['upload_date']:
                v_dict['upload_date'] = v_dict['upload_date'].isoformat()
            result.append(v_dict)
        
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error getting videos: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


@app.route('/api/videos/<video_id>', methods=['GET'])
@token_required
@track_metrics
def get_video(video_id):
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT v.*, u.username as user
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE v.id = %s AND u.username = %s
            """, (video_id, request.current_user))
            video = cur.fetchone()
        
        if not video:
            return jsonify({'error': 'Видео не найдено'}), 404
        
        video_dict = dict(video)
        if 'upload_date' in video_dict and video_dict['upload_date']:
            video_dict['upload_date'] = video_dict['upload_date'].isoformat()
        
        return jsonify(video_dict)
    except Exception as e:
        logger.error(f"Error getting video: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


@app.route('/api/videos/<video_id>/stats', methods=['GET'])
@token_required
@track_metrics
def get_video_stats(video_id):
    """Расширенная статистика по видео"""
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT v.*, u.username as user
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE v.id = %s AND u.username = %s
            """, (video_id, request.current_user))
            video = cur.fetchone()
        
        if not video:
            return jsonify({'error': 'Видео не найдено'}), 404
        
        class_distribution = video.get('class_distribution')
        if isinstance(class_distribution, str):
            class_distribution = json.loads(class_distribution)
        
        return jsonify({
            'id': video['id'],
            'filename': video['filename'],
            'upload_date': video['upload_date'].isoformat() if video.get('upload_date') else None,
            'vehicles': {
                'total_unique': video['vehicles_count'] or 0,
                'per_minute': video['intensity_per_minute'] or 0,
                'class_distribution': class_distribution or {}
            },
            'density': {
                'max_in_frame': video['max_vehicles_in_frame'] or 0,
                'average': video['avg_density'] or 0,
                'congestion_percent': video['congestion_percent'] or 0
            },
            'processing': {
                'time_seconds': video['processing_time'] or 0,
                'fps': video['fps'] or 0
            }
        })
    except Exception as e:
        logger.error(f"Error getting video stats: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


@app.route('/api/videos/<video_id>', methods=['DELETE'])
@token_required
@track_metrics
def delete_video(video_id):
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT v.saved_name, u.username
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE v.id = %s AND u.username = %s
            """, (video_id, request.current_user))
            video = cur.fetchone()
            
            if not video:
                return jsonify({'error': 'Видео не найдено'}), 404
            
            filepath = os.path.join(UPLOAD_FOLDER, video['saved_name'])
            if os.path.exists(filepath):
                os.remove(filepath)
            
            cur.execute("DELETE FROM videos WHERE id = %s", (video_id,))
            cur.connection.commit()
        
        logger.info(f"Video deleted: {video_id} by {request.current_user}")
        return jsonify({'success': True})
    except Exception as e:
        logger.error(f"Error deleting video: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


@app.route('/api/dashboard/stats', methods=['GET'])
@token_required
@track_metrics
def dashboard_stats():
    """Сводная статистика для дашборда"""
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT 
                    COUNT(*) as total_videos,
                    COALESCE(SUM(vehicles_count), 0) as total_vehicles,
                    COALESCE(AVG(vehicles_count), 0) as avg_vehicles,
                    COALESCE(SUM(processing_time), 0) as total_processing_time,
                    COALESCE(AVG(congestion_percent), 0) as avg_congestion
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE u.username = %s
            """, (request.current_user,))
            stats = cur.fetchone()
            
            cur.execute("""
                SELECT DATE(upload_date) as date, COUNT(*) as count
                FROM videos v
                JOIN users u ON v.user_id = u.id
                WHERE u.username = %s 
                AND upload_date > NOW() - INTERVAL '7 days'
                GROUP BY DATE(upload_date)
                ORDER BY date DESC
            """, (request.current_user,))
            weekly = cur.fetchall()
        
        return jsonify({
            'total_videos': stats['total_videos'] or 0,
            'total_vehicles_detected': stats['total_vehicles'] or 0,
            'avg_vehicles_per_video': round(stats['avg_vehicles'] or 0, 1),
            'total_processing_hours': round((stats['total_processing_time'] or 0) / 3600, 2),
            'avg_congestion_percent': round(stats['avg_congestion'] or 0, 1),
            'weekly_uploads': [{'date': str(row['date']), 'count': row['count']} for row in weekly]
        })
    except Exception as e:
        logger.error(f"Error getting dashboard stats: {e}")
        return jsonify({'error': 'Ошибка сервера'}), 500


# ========== МОНИТОРИНГ ==========

@app.route('/api/status', methods=['GET'])
def status():
    try:
        with db.get_cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM videos")
            videos_count = cur.fetchone()['count']
        
        return jsonify({
            'status': 'running',
            'message': 'Сервер работает',
            'videos_count': videos_count,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({
            'status': 'running',
            'message': 'Сервер работает (БД недоступна)',
            'videos_count': 0,
            'timestamp': datetime.now().isoformat()
        })


@app.route('/api/health', methods=['GET'])
def health():
    status = {
        'backend': 'healthy',
        'database': 'unknown',
        'model': 'unknown'
    }
    
    try:
        with db.get_cursor() as cur:
            cur.execute("SELECT 1")
        status['database'] = 'healthy'
    except Exception as e:
        status['database'] = f'unhealthy: {str(e)}'
    
    try:
        if detector.model is not None:
            status['model'] = 'healthy'
        else:
            status['model'] = 'unhealthy: model not loaded'
    except Exception as e:
        status['model'] = f'unhealthy: {str(e)}'
    
    all_healthy = all(v == 'healthy' for v in status.values())
    http_status = 200 if all_healthy else 503
    
    return jsonify({
        'status': 'healthy' if all_healthy else 'unhealthy',
        'timestamp': datetime.now().isoformat(),
        'components': status
    }), http_status


@app.route('/api/metrics', methods=['GET'])
@token_required
def get_metrics_endpoint():
    if request.user_role != 'admin':
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    try:
        with db.get_cursor() as cur:
            cur.execute("""
                SELECT AVG(response_time) as avg_response_time
                FROM request_logs
                WHERE timestamp > NOW() - INTERVAL '5 minutes'
            """)
            avg_response = cur.fetchone()['avg_response_time'] or 0
            
            cur.execute("""
                SELECT COUNT(*) as total_requests
                FROM request_logs
                WHERE timestamp > NOW() - INTERVAL '5 minutes'
            """)
            total_requests = cur.fetchone()['total_requests'] or 0
            
            cur.execute("""
                SELECT COUNT(*) as error_count
                FROM request_logs
                WHERE timestamp > NOW() - INTERVAL '5 minutes'
                AND status_code >= 400
            """)
            error_count = cur.fetchone()['error_count'] or 0
            
            cur.execute("""
                SELECT status, COUNT(*) as count
                FROM videos
                GROUP BY status
            """)
            video_stats = cur.fetchall()
            video_stats_dict = {row['status']: row['count'] for row in video_stats}
            
            cur.execute("SELECT COUNT(*) as total_users FROM users")
            total_users = cur.fetchone()['total_users'] or 0
        
        return jsonify({
            'avg_response_time_ms': round(avg_response, 2),
            'total_requests_5min': total_requests,
            'error_count_5min': error_count,
            'video_stats': video_stats_dict,
            'total_users': total_users,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Error getting metrics: {e}")
        return jsonify({'error': 'Ошибка получения метрик'}), 500


# ========== СТАТИКА ==========

@app.route('/uploads/<path:filename>')
def serve_video(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_react(path):
    build_dir = os.path.join(os.path.dirname(__file__), 'frontend', 'build')
    if path and os.path.exists(os.path.join(build_dir, path)):
        return send_from_directory(build_dir, path)
    return send_from_directory(build_dir, 'index.html')


if __name__ == '__main__':
    app.run(debug=True, port=5000, host='0.0.0.0')