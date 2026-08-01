import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
import logging

logger = logging.getLogger(__name__)


class Database:
    def __init__(self):
        self.host = os.getenv('DB_HOST', 'localhost')
        self.port = os.getenv('DB_PORT', '5432')
        self.database = os.getenv('DB_NAME', 'detection_db')
        self.user = os.getenv('DB_USER', 'postgres')
        self.password = os.getenv('DB_PASSWORD', 'postgres')
        
        self.conn = None
        self._init_db()
    
    def get_connection(self):
        return psycopg2.connect(
            host=self.host,
            port=self.port,
            database=self.database,
            user=self.user,
            password=self.password
        )
    
    @contextmanager
    def get_cursor(self, commit=False):
        conn = self.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cursor
            if commit:
                conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            cursor.close()
            conn.close()
    
    def _init_db(self):
        try:
            with self.get_cursor(commit=True) as cur:
                # Проверяем существование таблицы users
                cur.execute("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables 
                        WHERE table_name = 'users'
                    )
                """)
                users_exists = cur.fetchone()['exists']
                
                if not users_exists:
                    cur.execute("""
                        CREATE TABLE users (
                            id SERIAL PRIMARY KEY,
                            username VARCHAR(100) UNIQUE NOT NULL,
                            password_hash VARCHAR(255) NOT NULL,
                            role VARCHAR(50) DEFAULT 'user',
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    
                    cur.execute("""
                        CREATE TABLE videos (
                            id VARCHAR(20) PRIMARY KEY,
                            filename VARCHAR(255) NOT NULL,
                            saved_name VARCHAR(255) NOT NULL,
                            status VARCHAR(50) DEFAULT 'pending',
                            user_id INTEGER REFERENCES users(id),
                            vehicles_count INTEGER,
                            processing_time FLOAT,
                            max_vehicles_in_frame INTEGER,
                            upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            avg_density FLOAT DEFAULT 0,
                            congestion_percent FLOAT DEFAULT 0,
                            intensity_per_minute FLOAT DEFAULT 0,
                            fps FLOAT DEFAULT 0,
                            class_distribution JSONB DEFAULT '{}'
                        )
                    """)
                    
                    cur.execute("""
                        CREATE TABLE request_logs (
                            id SERIAL PRIMARY KEY,
                            endpoint VARCHAR(255),
                            method VARCHAR(10),
                            status_code INTEGER,
                            response_time FLOAT,
                            client_ip VARCHAR(45),
                            user_agent TEXT,
                            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    
                    cur.execute("""
                        CREATE TABLE metrics (
                            id SERIAL PRIMARY KEY,
                            metric_name VARCHAR(100),
                            metric_value FLOAT,
                            tags JSONB,
                            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    """)
                    
                    logger.info("Database tables created")
                else:
                    # Добавляем новые колонки, если их нет
                    cur.execute("""
                        DO $$
                        BEGIN
                            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                          WHERE table_name='videos' AND column_name='avg_density') THEN
                                ALTER TABLE videos ADD COLUMN avg_density FLOAT DEFAULT 0;
                            END IF;
                            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                          WHERE table_name='videos' AND column_name='congestion_percent') THEN
                                ALTER TABLE videos ADD COLUMN congestion_percent FLOAT DEFAULT 0;
                            END IF;
                            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                          WHERE table_name='videos' AND column_name='intensity_per_minute') THEN
                                ALTER TABLE videos ADD COLUMN intensity_per_minute FLOAT DEFAULT 0;
                            END IF;
                            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                          WHERE table_name='videos' AND column_name='fps') THEN
                                ALTER TABLE videos ADD COLUMN fps FLOAT DEFAULT 0;
                            END IF;
                            IF NOT EXISTS (SELECT 1 FROM information_schema.columns 
                                          WHERE table_name='videos' AND column_name='class_distribution') THEN
                                ALTER TABLE videos ADD COLUMN class_distribution JSONB DEFAULT '{}';
                            END IF;
                        END
                        $$;
                    """)
                    cur.connection.commit()
                    logger.info("Database tables already exist, columns added if missing")
        except Exception as e:
            logger.error(f"Database init error: {e}")
            raise


db = Database()