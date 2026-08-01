import React, { useState, useEffect, createContext, useContext } from 'react';
import { BrowserRouter, Routes, Route, Link, NavLink, Navigate, useNavigate } from 'react-router-dom';
import './App.css';

// Контекст для авторизации
const AuthContext = createContext(null);

// Хук для доступа к авторизации
const useAuth = () => useContext(AuthContext);

// Компонент для защиты маршрутов
const ProtectedRoute = ({ children }) => {
  const { isAuthenticated, loading } = useAuth();
  
  if (loading) return <div className="loading">Загрузка...</div>;
  
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  
  return children;
};

// Компонент навигации
function Header() {
  const { isAuthenticated, username, role, logout } = useAuth();
  const navigate = useNavigate();
  
  const handleLogout = () => {
    logout();
    navigate('/');
  };
  
  return (
    <header>
      <div className="container">
        <h1 className="logo">Детекция ТС</h1>
        <nav>
          <ul>
            <li><NavLink to="/" className={({ isActive }) => isActive ? 'active' : ''}>Главная</NavLink></li>
            {isAuthenticated && (
              <>
                <li><NavLink to="/dashboard" className={({ isActive }) => isActive ? 'active' : ''}>Дашборд</NavLink></li>
                <li><NavLink to="/history" className={({ isActive }) => isActive ? 'active' : ''}>История</NavLink></li>
              </>
            )}
          </ul>
        </nav>
        <div className="auth-info">
          {isAuthenticated ? (
            <>
              <span className="username">👤 {username} {role === 'admin' && '(админ)'}</span>
              <button onClick={handleLogout} className="btn-logout">Выйти</button>
            </>
          ) : (
            <Link to="/login" className="btn-login">Войти</Link>
          )}
        </div>
      </div>
    </header>
  );
}

// Страница логина
function LoginPage() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [isRegister, setIsRegister] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    
    const endpoint = isRegister ? '/api/register' : '/api/login';
    
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password })
      });
      
      const data = await response.json();
      
      if (response.ok) {
        if (isRegister) {
          setIsRegister(false);
          setError('Регистрация успешна! Теперь войдите.');
        } else {
          login(data.access_token, data.refresh_token, data.username, data.role);
          navigate('/dashboard');
        }
      } else {
        setError(data.error || 'Ошибка');
      }
    } catch (err) {
      setError('Ошибка соединения с сервером');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-container">
      <div className="login-card">
        <h2>{isRegister ? 'Регистрация' : 'Вход в систему'}</h2>
        
        {error && <div className="error-message">{error}</div>}
        
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Логин</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              placeholder="Введите логин"
            />
          </div>
          
          <div className="form-group">
            <label>Пароль</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              placeholder="Введите пароль"
            />
          </div>
          
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Загрузка...' : (isRegister ? 'Зарегистрироваться' : 'Войти')}
          </button>
        </form>
        
        <p className="toggle-form">
          {isRegister ? 'Уже есть аккаунт?' : 'Нет аккаунта?'}
          <button onClick={() => setIsRegister(!isRegister)} className="btn-link">
            {isRegister ? 'Войти' : 'Зарегистрироваться'}
          </button>
        </p>
      </div>
    </div>
  );
}

// Главная страница
function HomePage() {
  const { isAuthenticated } = useAuth();
  
  return (
    <>
      <section className="hero">
        <h2>Автоматический анализ видео с камер ГИБДД</h2>
        <p>Сервис для детектирования и трекинга транспортных средств с использованием нейросетей</p>
        {isAuthenticated ? (
          <Link to="/dashboard" className="btn btn-primary">Начать анализ</Link>
        ) : (
          <Link to="/login" className="btn btn-primary">Войти для начала работы</Link>
        )}
      </section>

      <section className="features">
        <div className="feature-card">
          <h3>Детекция</h3>
          <p>Обнаружение автомобилей на видео с высокой точностью</p>
        </div>
        <div className="feature-card">
          <h3>Трекинг</h3>
          <p>Отслеживание перемещения каждой машины с уникальным ID</p>
        </div>
        <div className="feature-card">
          <h3>Статистика</h3>
          <p>Подсчет трафика и построение траекторий движения</p>
        </div>
      </section>
    </>
  );
}

// Страница дашборда (требует авторизацию)
function DashboardPage() {
  const { token, username, role } = useAuth();
  const [status, setStatus] = useState('Загрузка...');
  const [time, setTime] = useState('--:--:--');
  const [videos, setVideos] = useState([]);
  const [selectedFile, setSelectedFile] = useState(null);
  const [isUploading, setIsUploading] = useState(false);

  const fetchWithAuth = (url, options = {}) => {
    return fetch(url, {
      ...options,
      headers: {
        ...options.headers,
        'Authorization': `Bearer ${token}`
      }
    });
  };

  const loadServerStatus = () => {
    fetch('/api/status')
      .then(res => res.json())
      .then(data => {
        setStatus(data.status);
        setTime(new Date().toLocaleTimeString());
      })
      .catch(() => setStatus('Ошибка соединения'));
  };

  const loadVideos = () => {
    fetchWithAuth('/api/videos')
      .then(res => res.json())
      .then(data => setVideos(data))
      .catch(() => setVideos([]));
  };

  useEffect(() => {
    loadServerStatus();
    loadVideos();
    const interval = setInterval(loadServerStatus, 30000);
    return () => clearInterval(interval);
  }, []);

  const handleFileSelect = (e) => {
    const file = e.target.files[0];
    if (file) setSelectedFile(file);
  };

  const handleAnalyze = async () => {
    if (!selectedFile) {
      alert('Сначала выберите файл');
      return;
    }

    const formData = new FormData();
    formData.append('video', selectedFile);
    setIsUploading(true);

    try {
      const response = await fetchWithAuth('/api/videos', {
        method: 'POST',
        body: formData
      });

      const result = await response.json();

      if (response.ok) {
        alert(`Видео успешно загружено!`);
        loadVideos();
        loadServerStatus();
        setSelectedFile(null);
        document.getElementById('videoInput').value = '';
      } else {
        alert(`Ошибка: ${result.error || 'Неизвестная ошибка'}`);
      }
    } catch (error) {
      alert('Ошибка соединения с сервером');
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <>
      <h2>Панель анализа видео</h2>
      <p>Пользователь: {username} {role === 'admin' && '(администратор)'}</p>
      
      <div className="upload-section">
        <h3>Загрузить видео</h3>
        <div className="upload-area">
          <input 
            type="file" 
            id="videoInput" 
            accept=".mp4,.avi,.mov" 
            onChange={handleFileSelect}
            style={{ marginBottom: '1rem' }}
          />
          {selectedFile && <p>Выбран файл: {selectedFile.name}</p>}
        </div>
        <button 
          className="btn btn-primary" 
          disabled={!selectedFile || isUploading}
          onClick={handleAnalyze}
        >
          {isUploading ? 'Загрузка...' : 'Анализировать'}
        </button>
      </div>

      <div className="stats-preview">
        <h3>Статистика сервера</h3>
        <div className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Статус сервера</span>
            <span className="stat-value">{status}</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Время сервера</span>
            <span className="stat-value">{time}</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Видео обработано</span>
            <span className="stat-value">{videos.length}</span>
          </div>
        </div>
      </div>

      <div className="recent-videos">
        <h3>Недавние видео</h3>
        <div className="video-list">
          {videos.length === 0 ? (
            <p>Нет доступных видео</p>
          ) : (
            videos.map(video => (
              <div key={video.id} className="video-item">
                <div className="video-item-info">
                  <h4>{video.filename}</h4>
                  <p>
                    <strong>ТС:</strong> {video.vehicles_count || 0} | 
                    <strong>Плотность:</strong> {video.avg_density || 0} ТС/кадр | 
                    <strong>Загруж.:</strong> {video.congestion_percent || 0}% | 
                    <strong>Интенсив.:</strong> {video.intensity_per_minute || 0} ТС/мин
                  </p>
                </div>
                <span className={`video-status ${video.status === 'processed' ? 'status-processed' : 'status-pending'}`}>
                  {video.status === 'processed' ? 'Готово' : 'В обработке'}
                </span>
                <Link to={`/video/${video.id}`} className="btn btn-secondary" style={{ marginLeft: '1rem' }}>Детали</Link>
              </div>
            ))
          )}
        </div>
      </div>
    </>
  );
}

// Страница истории
function HistoryPage() {
  const { token } = useAuth();
  const [videos, setVideos] = useState([]);

  const fetchWithAuth = (url, options = {}) => {
    return fetch(url, {
      ...options,
      headers: {
        ...options.headers,
        'Authorization': `Bearer ${token}`
      }
    });
  };

  useEffect(() => {
    fetchWithAuth('/api/videos')
      .then(res => res.json())
      .then(setVideos)
      .catch(() => setVideos([]));
  }, []);

  return (
    <>
      <h2>История загрузок</h2>
      
      <table className="history-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Название</th>
            <th>Статус</th>
            <th>ТС</th>
            <th>Плотность (ТС/кадр)</th>
            <th>Загруженность</th>
            <th>Интенсивность (ТС/мин)</th>
            <th>Действия</th>
          </tr>
        </thead>
        <tbody>
          {videos.length === 0 ? (
            <tr>
              <td colSpan="8" style={{ textAlign: 'center' }}>Нет записей</td>
            </tr>
          ) : (
            videos.map(video => (
              <tr key={video.id}>
                <td>{video.id}</td>
                <td>{video.filename}</td>
                <td>
                  <span className={`video-status ${video.status === 'processed' ? 'status-processed' : 'status-pending'}`}>
                    {video.status === 'processed' ? 'Готово' : 'В обработке'}
                  </span>
                </td>
                <td>{video.vehicles_count || 0}</td>
                <td>{video.avg_density || 0}</td>
                <td>{video.congestion_percent || 0}%</td>
                <td>{video.intensity_per_minute || 0}</td>
                <td><Link to={`/video/${video.id}`}>Просмотр</Link></td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </>
  );
}

// Детальная страница видео
function VideoDetailPage() {
  const { token } = useAuth();
  const [video, setVideo] = useState(null);
  const [videoStats, setVideoStats] = useState(null);
  const videoId = window.location.pathname.split('/').pop();

  const fetchWithAuth = (url, options = {}) => {
    return fetch(url, {
      ...options,
      headers: {
        ...options.headers,
        'Authorization': `Bearer ${token}`
      }
    });
  };

  useEffect(() => {
    fetchWithAuth(`/api/videos/${videoId}`)
      .then(res => res.json())
      .then(setVideo)
      .catch(() => setVideo(null));
    
    fetchWithAuth(`/api/videos/${videoId}/stats`)
      .then(res => res.json())
      .then(setVideoStats)
      .catch(() => setVideoStats(null));
  }, [videoId]);

  if (!video) return <div className="loading">Загрузка...</div>;
  if (video.error) return <div className="error">Видео не найдено</div>;

  const stats = videoStats || video;

  return (
    <>
      <h2>Детали видео</h2>
      
      <div className="video-container">
        <div className="video-player">
          {video.saved_name ? (
            <video width="100%" controls>
              <source src={`/uploads/${video.saved_name}`} type="video/mp4" />
              Ваш браузер не поддерживает видео
            </video>
          ) : (
            <p>Видеофайл не найден</p>
          )}
        </div>
        
        <div className="video-info">
          <h3>Информация</h3>
          <p><strong>Название:</strong> {video.filename}</p>
          <p><strong>Статус:</strong> {video.status === 'processed' ? 'Готово' : 'В обработке'}</p>
          <p><strong>Дата загрузки:</strong> {video.upload_date ? new Date(video.upload_date).toLocaleString() : '—'}</p>
          
          <hr />
          <h3>Результаты анализа</h3>
          <p><strong>Уникальных ТС:</strong> {video.vehicles_count || 0}</p>
          <p><strong>Максимум в кадре:</strong> {video.max_vehicles_in_frame || 0}</p>
          <p><strong>Время обработки:</strong> {video.processing_time || 0} сек</p>
          <p><strong>FPS обработки:</strong> {video.fps || stats?.processing?.fps || 0}</p>
          
          <hr />
          <h3>Параметры транспортного потока</h3>
          <p><strong>Средняя плотность:</strong> {video.avg_density || stats?.density?.average || 0} ТС/кадр</p>
          <p><strong>Загруженность дороги:</strong> {video.congestion_percent || stats?.density?.congestion_percent || 0}%</p>
          <p><strong>Интенсивность потока:</strong> {video.intensity_per_minute || stats?.vehicles?.per_minute || 0} ТС/мин</p>
          
          <Link to="/history" className="btn btn-secondary" style={{ width: '100%', marginTop: '2rem', textAlign: 'center', display: 'block' }}>
            ← Назад к истории
          </Link>
        </div>
      </div>
    </>
  );
}

// Основной компонент приложения
function App() {
  const [token, setToken] = useState(localStorage.getItem('token'));
  const [refreshToken, setRefreshToken] = useState(localStorage.getItem('refresh_token'));
  const [username, setUsername] = useState(localStorage.getItem('username'));
  const [role, setRole] = useState(localStorage.getItem('role') || 'user');
  const [loading, setLoading] = useState(true);

  const refreshAccessToken = async () => {
    const storedRefreshToken = localStorage.getItem('refresh_token');
    if (!storedRefreshToken) return false;
    
    try {
      const response = await fetch('/api/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: storedRefreshToken })
      });
      
      if (response.ok) {
        const data = await response.json();
        localStorage.setItem('token', data.access_token);
        setToken(data.access_token);
        return true;
      }
    } catch (err) {
      console.error('Ошибка обновления токена:', err);
    }
    return false;
  };

  const verifyToken = async () => {
    if (!token) {
      setLoading(false);
      return;
    }
    
    try {
      const response = await fetch('/api/verify', {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      
      if (!response.ok) {
        const refreshed = await refreshAccessToken();
        if (!refreshed) {
          logout();
        }
      }
    } catch (err) {
      logout();
    } finally {
      setLoading(false);
    }
  };

  const login = (newToken, newRefreshToken, newUsername, newRole) => {
    localStorage.setItem('token', newToken);
    localStorage.setItem('refresh_token', newRefreshToken);
    localStorage.setItem('username', newUsername);
    localStorage.setItem('role', newRole);
    setToken(newToken);
    setRefreshToken(newRefreshToken);
    setUsername(newUsername);
    setRole(newRole);
  };

  const logout = () => {
    localStorage.removeItem('token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('username');
    localStorage.removeItem('role');
    setToken(null);
    setRefreshToken(null);
    setUsername(null);
    setRole(null);
  };

  useEffect(() => {
    verifyToken();
  }, []);

  const isAuthenticated = !!token && !!username;

  return (
    <AuthContext.Provider value={{ 
      isAuthenticated, 
      username, 
      role, 
      token, 
      login, 
      logout, 
      loading 
    }}>
      <BrowserRouter>
        <div className="App">
          <Header />
          <main className="container">
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/dashboard" element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              } />
              <Route path="/history" element={
                <ProtectedRoute>
                  <HistoryPage />
                </ProtectedRoute>
              } />
              <Route path="/video/:id" element={
                <ProtectedRoute>
                  <VideoDetailPage />
                </ProtectedRoute>
              } />
            </Routes>
          </main>
          <footer>
            <div className="container">
              <p>© 2026 Система детекции транспортных средств</p>
            </div>
          </footer>
        </div>
      </BrowserRouter>
    </AuthContext.Provider>
  );
}

export default App;