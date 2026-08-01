import time
import logging
from flask import request, g
from functools import wraps
from database import db

logger = logging.getLogger(__name__)


def log_request():
    """Логирование каждого запроса в БД"""
    start_time = time.time()
    
    def after_request(response):
        duration = (time.time() - start_time) * 1000  # в миллисекундах
        
        # Сохраняем в БД
        try:
            with db.get_cursor(commit=True) as cur:
                cur.execute("""
                    INSERT INTO request_logs (endpoint, method, status_code, response_time, client_ip, user_agent)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    request.path,
                    request.method,
                    response.status_code,
                    duration,
                    request.remote_addr,
                    request.headers.get('User-Agent', '')
                ))
        except Exception as e:
            logger.error(f"Failed to log request: {e}")
        
        logger.info(f"{request.method} {request.path} -> {response.status_code} ({duration:.2f}ms)")
        
        return response
    
    return after_request


def track_metrics(f):
    """Декоратор для сбора метрик эндпоинтов"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        start_time = time.time()
        try:
            result = f(*args, **kwargs)
            
            # Проверяем, что вернула функция
            if isinstance(result, tuple):
                response = result[0]
                status = result[1] if len(result) > 1 else 200
            else:
                response = result
                status = response.status_code if hasattr(response, 'status_code') else 200
            
            duration = (time.time() - start_time) * 1000
            
            # Сохраняем метрику
            try:
                with db.get_cursor(commit=True) as cur:
                    cur.execute("""
                        INSERT INTO metrics (metric_name, metric_value, tags)
                        VALUES (%s, %s, %s)
                    """, (
                        'request_duration_ms',
                        duration,
                        f'{{"endpoint": "{request.path}", "method": "{request.method}", "status": {status}}}'
                    ))
            except Exception as e:
                logger.error(f"Failed to save metric: {e}")
            
            return result
        except Exception as e:
            status = 500
            duration = (time.time() - start_time) * 1000
            logger.error(f"Error in {request.path}: {e}")
            raise
    
    return decorated_function


def get_metrics():
    """Получение метрик для мониторинга"""
    with db.get_cursor() as cur:
        # Среднее время ответа за последние 5 минут
        cur.execute("""
            SELECT 
                AVG(response_time) as avg_response_time,
                COUNT(*) as total_requests,
                COUNT(CASE WHEN status_code >= 500 THEN 1 END) as error_count
            FROM request_logs
            WHERE timestamp > NOW() - INTERVAL '5 minutes'
        """)
        recent = cur.fetchone()
        
        # Количество видео по статусам
        cur.execute("""
            SELECT status, COUNT(*) as count
            FROM videos
            GROUP BY status
        """)
        video_stats = cur.fetchall()
        
        # Количество пользователей
        cur.execute("SELECT COUNT(*) as total FROM users")
        user_count = cur.fetchone()
        
        return {
            'avg_response_time_ms': round(recent['avg_response_time'], 2) if recent['avg_response_time'] else 0,
            'requests_5min': recent['total_requests'] or 0,
            'error_5min': recent['error_count'] or 0,
            'videos': {row['status']: row['count'] for row in video_stats},
            'total_users': user_count['total']
        }