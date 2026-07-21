# Jarvis PC

Asistente de voz local para Windows.

## Funciones actuales

- Activación con “Oye Jarvis”, “Hey Jarvis” o “Jarvis”
- Transcripción multilingüe con Whisper
- Apertura de aplicaciones autorizadas
- Búsqueda web y YouTube
- Búsqueda y reproducción en Spotify Desktop
- Respuestas por voz con TTS local

## Preparación

1. Crear un entorno virtual de Python.
2. Instalar dependencias:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Copiar `.env.example` como `.env` y completar las credenciales de Spotify.
4. Descargar el modelo de Vosk español dentro de `models/`.
5. Ejecutar:

   ```powershell
   python main.py
   ```

## Seguridad

No se suben al repositorio las credenciales, tokens, modelos, logs ni el entorno virtual.
