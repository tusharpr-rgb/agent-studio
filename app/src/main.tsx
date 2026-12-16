import { createRoot } from 'react-dom/client';
import { init } from './api';
import App from './App';
import './styles.css';

init().then(() => createRoot(document.getElementById('root')!).render(<App />));
