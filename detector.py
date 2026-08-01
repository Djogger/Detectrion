import cv2
import os
import time
import uuid
import subprocess
import numpy as np
from ultralytics import YOLO
from filterpy.kalman import KalmanFilter
import math
import json
from collections import defaultdict
from pathlib import Path

class VideoDetector:
    def __init__(self, model_path='models/yolo_best.pt'):
        print(f"Загрузка модели YOLO из {model_path}...")
        self.model = YOLO(model_path)
        # Создаём конфиг ByteTrack
        self._create_bytetrack_config()
        print("Модель загружена, ByteTrack готов")

    def _create_bytetrack_config(self):
        """Конфигурация ByteTrack"""
        bytetrack_config = """
            tracker_type: bytetrack
            track_high_thresh: 0.5
            track_low_thresh: 0.1
            new_track_thresh: 0.6
            track_buffer: 30
            match_thresh: 0.8
            fuse_score: True
        """
        config_path = Path("/tmp/bytetrack_config.yaml")
        config_path.write_text(bytetrack_config)
        self.bytetrack_config_path = str(config_path)
        print(f"Инициализирован конфигурационный файл ByteTrack: {self.bytetrack_config_path}")

    def create_kalman_filter(self, x_center, y_center):
        kf = KalmanFilter(dim_x=4, dim_z=2)
        kf.x = np.array([[x_center], [y_center], [0], [0]])
        kf.F = np.array([[1, 0, 1, 0],
                        [0, 1, 0, 1],
                        [0, 0, 1, 0],
                        [0, 0, 0, 1]])
        kf.H = np.array([[1, 0, 0, 0],
                        [0, 1, 0, 0]])
        kf.P *= np.eye(4) * 1000
        kf.R = np.array([[10, 0], [0, 10]])
        kf.Q *= np.eye(4) * 0.1
        return kf

    def predict_future_positions(self, kf, steps):
        future_positions = []
        state = kf.x.copy()
        for _ in range(steps):
            state = np.dot(kf.F, state)
            future_positions.append((int(state[0]), int(state[1])))
        return future_positions

    def process(self, video_path, original_filename):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        uploads_dir = os.path.join(script_dir, "uploads")
        os.makedirs(uploads_dir, exist_ok=True)
        
        video_id = str(uuid.uuid4())[:8]
        temp_filename = f"temp_{video_id}_{original_filename}"
        temp_path = os.path.join(uploads_dir, temp_filename)
        
        final_filename = f"processed_{video_id}_{original_filename}"
        final_path = os.path.join(uploads_dir, final_filename)
        
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise Exception(f"Не удалось открыть видео: {video_path}")
        
        fps = int(cap.get(cv2.CAP_PROP_FPS))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        
        print(f"Видео: {width}x{height}, FPS={fps}, кадров={total_frames}")
        
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(temp_path, fourcc, fps, (width, height))
        
        if not out.isOpened():
            cap.release()
            raise Exception("Не удалось создать видеописатель")
        
        print("Начинаем обработку кадров с ByteTrack...")
        
        # Хранилища для статистики и трекинга
        kalman_filters = {}
        track_history = defaultdict(list)  # для траекторий
        unique_vehicles = set()
        vehicles_per_frame = []
        class_counts = defaultdict(int)
        frames_with_vehicles = 0
        
        frame_number = 0
        max_vehicles_in_frame = 0
        start_time = time.time()
        
        # Карта соответствия ByteTrack ID -> Kalman ID
        kalman_id_map = {}
        
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_number += 1
            
            # ByteTrack трекинг
            results = self.model.track(
                frame, 
                tracker=self.bytetrack_config_path,
                conf=0.5,
                iou=0.5,
                persist=True,
                verbose=False
            )
            
            current_frame_vehicles = 0
            
            if results[0].boxes is not None and results[0].boxes.id is not None:
                boxes = results[0].boxes.xyxy.cpu().numpy()
                track_ids = results[0].boxes.id.cpu().numpy().astype(int)
                confs = results[0].boxes.conf.cpu().numpy()
                classes = results[0].boxes.cls.cpu().numpy().astype(int)
                
                for box, tid, conf, cls in zip(boxes, track_ids, confs, classes):
                    x1, y1, x2, y2 = map(int, box)
                    x_center = (x1 + x2) / 2
                    y_center = (y1 + y2) / 2
                    
                    class_name = self.model.names[int(cls)]
                    
                    # Уникальные ID
                    unique_vehicles.add(tid)
                    class_counts[class_name] += 1
                    current_frame_vehicles += 1
                    
                    # Фильтр Калмана для предсказания траектории
                    if tid not in kalman_id_map:
                        kalman_id_map[tid] = f"{class_name}_{tid}"
                    
                    kf_id = kalman_id_map[tid]
                    
                    if kf_id not in kalman_filters:
                        kalman_filters[kf_id] = self.create_kalman_filter(x_center, y_center)
                        kalman_filters[kf_id].predict()
                        kalman_filters[kf_id].update([x_center, y_center])
                        track_history[tid] = [(int(x_center), int(y_center))]
                    else:
                        kf = kalman_filters[kf_id]
                        kf.predict()
                        kf.update([x_center, y_center])
                        x_pred, y_pred = kf.x[:2]
                        track_history[tid].append((int(x_pred), int(y_pred)))
                        if len(track_history[tid]) > 25:
                            track_history[tid].pop(0)
                    
                    # Отрисовка
                    color = self._get_color(tid)
                    
                    # Bounding box
                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                    text = f"ID:{tid} {class_name}: {conf:.2f}"
                    cv2.putText(frame, text, (x1, y1 - 10), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
                    
                    # Пройденный путь (красная линия)
                    if tid in track_history and len(track_history[tid]) > 1:
                        for i in range(len(track_history[tid]) - 1):
                            cv2.line(frame, track_history[tid][i], track_history[tid][i + 1], (0, 0, 255), 2)
                    
                    # Предсказание будущей траектории (синяя линия, 22 кадра)
                    if kf_id in kalman_filters:
                        future = self.predict_future_positions(kalman_filters[kf_id], steps=22)
                        for i in range(len(future) - 1):
                            cv2.line(frame, future[i], future[i + 1], (255, 0, 0), 2)
            
            if current_frame_vehicles > 0:
                frames_with_vehicles += 1
            
            if current_frame_vehicles > max_vehicles_in_frame:
                max_vehicles_in_frame = current_frame_vehicles
            
            vehicles_per_frame.append(current_frame_vehicles)
            out.write(frame)
            
            if frame_number % 100 == 0:
                progress = (frame_number / total_frames) * 100
                print(f"Прогресс: {progress:.1f}% ({frame_number}/{total_frames})")
        
        cap.release()
        out.release()
        
        processing_time = time.time() - start_time
        
        # Конвертация в H.264
        print("Конвертация видео в H.264 для браузера...")
        cmd = [
            'ffmpeg', '-y',
            '-i', temp_path,
            '-c:v', 'libx264',
            '-profile:v', 'main',
            '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart',
            final_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"FFmpeg ошибка: {result.stderr}")
            os.rename(temp_path, final_path)
        else:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        
        if not os.path.exists(final_path) or os.path.getsize(final_path) == 0:
            raise Exception("Файл не создан или пустой")
        
        # Расчёт расширенной статистики
        avg_density = round(sum(vehicles_per_frame) / len(vehicles_per_frame), 2) if vehicles_per_frame else 0
        congestion_percent = round((frames_with_vehicles / frame_number) * 100, 2) if frame_number > 0 else 0
        intensity_per_minute = round(len(unique_vehicles) / (processing_time / 60), 2) if processing_time > 0 else 0
        actual_fps = round(frame_number / processing_time, 1) if processing_time > 0 else 0
        
        print(f"\n✅ Обработка завершена!")
        print(f"  Уникальных ТС: {len(unique_vehicles)}")
        print(f"  Максимум в кадре: {max_vehicles_in_frame}")
        print(f"  Средняя плотность: {avg_density} ТС/кадр")
        print(f"  Загруженность: {congestion_percent}%")
        print(f"  Интенсивность: {intensity_per_minute} ТС/мин")
        print(f"  FPS обработки: {actual_fps}")
        print(f"  Время: {processing_time:.2f} сек")
        
        stats = {
            'processed_name': final_filename,
            'unique_vehicles': len(unique_vehicles),
            'processing_time': round(processing_time, 2),
            'max_vehicles_in_frame': max_vehicles_in_frame,
            'total_frames': frame_number,
            'avg_density': avg_density,
            'congestion_percent': congestion_percent,
            'intensity_per_minute': intensity_per_minute,
            'fps': actual_fps,
            'class_distribution': dict(class_counts)
        }
        
        return final_filename, stats
    
    def _get_color(self, track_id):
        """Генерация уникального цвета для каждого ID"""
        np.random.seed(track_id * 31)
        return tuple(np.random.randint(100, 255, 3).tolist())