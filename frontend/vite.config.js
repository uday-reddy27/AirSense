import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
const proxy = Object.fromEntries(['/api','/docs','/openapi.json'].map(path=>[path,{target:'http://127.0.0.1:8000',changeOrigin:true}]));
export default defineConfig({plugins:[react()],server:{proxy}});
