from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit
from pynput.mouse import Controller, Button
from pynput.keyboard import Controller as KeyboardController, Key
import cv2
import numpy as np
import threading
import time
import base64
from mss import mss
import zlib
import socket
from concurrent.futures import ThreadPoolExecutor
import json
import os
from io import BytesIO
import hashlib
import logging
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.urandom(24)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Initialize controllers
mouse = Controller()
keyboard = KeyboardController()
screen_share_active = False
frame_executor = ThreadPoolExecutor(max_workers=4)

# Configuration
config = {
    'mouse_sensitivity': 2.2,
    'scroll_sensitivity': 1.0,
    'double_click_time': 300,
    'theme': 'dark',
    'enable_haptic_feedback': True,
    'enable_visual_feedback': True,
    'video_quality': 80,
    'max_fps': 30,
    'enable_encryption': False,
    'keyboard_layout': 'qwerty',
    'auth_enabled': False,
    'auth_password': hashlib.sha256(os.urandom(32)).hexdigest()[:12],
    'pairing_code': hashlib.sha256(os.urandom(32)).hexdigest()[:6],
    'pairing_code_expiry': time.time() + 3600  # 1 hour expiry
}

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception as e:
        logger.error(f"Failed to get local IP: {e}")
        return '127.0.0.1'

def generate_frames():
    with mss() as sct:
        monitor = sct.monitors[1]
        prev_frame = None
        target_fps = config['max_fps']
        target_width = 1280
        target_height = 720
        
        while screen_share_active:
            try:
                start_time = time.time()
                
                # Capture screen
                screenshot = sct.grab({
                    'left': monitor['left'],
                    'top': monitor['top'],
                    'width': monitor['width'],
                    'height': monitor['height']
                })
                
                frame = cv2.resize(np.array(screenshot), (target_width, target_height))
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                
                # Draw mouse pointer
                mouse_x, mouse_y = mouse.position
                mouse_x -= monitor['left']
                mouse_y -= monitor['top']
                
                if 0 <= mouse_x < monitor['width'] and 0 <= mouse_y < monitor['height']:
                    scaled_x = int(mouse_x * (target_width / monitor['width']))
                    scaled_y = int(mouse_y * (target_height / monitor['height']))
                    cv2.circle(frame, (scaled_x, scaled_y), 8, (0, 0, 255), 2)
                    cv2.line(frame, (scaled_x-10, scaled_y), (scaled_x+10, scaled_y), (0, 0, 255), 2)
                    cv2.line(frame, (scaled_x, scaled_y-10), (scaled_x, scaled_y+10), (0, 0, 255), 2)
                
                # Dynamic quality adjustment
                quality = config['video_quality']
                _, buffer = cv2.imencode('.jpg', frame, [
                    cv2.IMWRITE_JPEG_QUALITY, quality,
                    cv2.IMWRITE_JPEG_OPTIMIZE, 1,
                    cv2.IMWRITE_JPEG_PROGRESSIVE, 1
                ])
                
                if config['enable_encryption']:
                    payload = {
                        'image': base64.b64encode(buffer).decode('utf-8'),
                        'quality': quality,
                        'timestamp': time.time()
                    }
                    payload_str = json.dumps(payload)
                    encrypted = base64.b64encode(payload_str.encode('utf-8')).decode('utf-8')
                    socketio.emit('screen_frame_encrypted', encrypted)
                else:
                    socketio.emit('screen_frame', {
                        'image': base64.b64encode(buffer).decode('utf-8'),
                        'quality': quality,
                        'timestamp': time.time()
                    })
                
                # Frame rate control
                processing_time = time.time() - start_time
                sleep_time = max(0, (1.0 / target_fps) - processing_time)
                if sleep_time > 0:
                    time.sleep(sleep_time)
                
                prev_frame = frame
                
            except Exception as e:
                logger.error(f"Capture error: {e}")
                break

@app.route('/')
def index():
    local_ip = get_local_ip()
    return render_template('index.html', server_ip=local_ip)

@app.route('/config', methods=['GET', 'POST'])
def handle_config():
    try:
        if request.method == 'POST':
            new_config = request.json
            for key in new_config:
                if key in config:
                    config[key] = new_config[key]
            return json.dumps({'status': 'success'})
        return json.dumps(config)
    except Exception as e:
        logger.error(f"Config error: {e}")
        return json.dumps({'status': 'error', 'message': str(e)}), 500

@socketio.on('move_mouse')
def handle_move_mouse(data):
    try:
        sensitivity = config['mouse_sensitivity']
        current_x, current_y = mouse.position
        mouse.position = (
            current_x + data.get('deltaX', 0) * sensitivity,
            current_y + data.get('deltaY', 0) * sensitivity
        )
    except Exception as e:
        logger.error(f"Mouse movement error: {e}")
        emit('error', {'message': 'Mouse movement failed'})

@socketio.on('click')
def handle_click(data):
    try:
        button = Button.left if data.get('button') == 'left' else Button.right
        if data.get('double', False):
            mouse.click(button, 2)
        else:
            mouse.click(button)
    except Exception as e:
        logger.error(f"Click error: {e}")

@socketio.on('scroll')
def handle_scroll(data):
    try:
        sensitivity = config['scroll_sensitivity']
        mouse.scroll(0, data.get('deltaY', 0) * sensitivity / 100)
    except Exception as e:
        logger.error(f"Scroll error: {e}")

# Keyboard layout mappings
keyboard_layouts = {
    'qwerty': {
        'enter': Key.enter,
        'backspace': Key.backspace,
        'space': Key.space,
        'tab': Key.tab,
        'escape': Key.esc,
        'up': Key.up,
        'down': Key.down,
        'left': Key.left,
        'right': Key.right,
        'ctrl': Key.ctrl,
        'alt': Key.alt,
        'shift': Key.shift,
        'cmd': Key.cmd
    },
    'azerty': {
        'enter': Key.enter,
        'backspace': Key.backspace,
        'space': Key.space,
        'tab': Key.tab,
        'escape': Key.esc,
        'up': Key.up,
        'down': Key.down,
        'left': Key.left,
        'right': Key.right,
        'ctrl': Key.ctrl,
        'alt': Key.alt,
        'shift': Key.shift,
        'cmd': Key.cmd,
        '²': '²', '&': '&', 'é': 'é', '"': '"', "'": "'", '(': '(', '-': '-',
        'è': 'è', '_': '_', 'ç': 'ç', 'à': 'à', ')': ')', '=': '='
    },
    'qwertz': {
        'enter': Key.enter,
        'backspace': Key.backspace,
        'space': Key.space,
        'tab': Key.tab,
        'escape': Key.esc,
        'up': Key.up,
        'down': Key.down,
        'left': Key.left,
        'right': Key.right,
        'ctrl': Key.ctrl,
        'alt': Key.alt,
        'shift': Key.shift,
        'cmd': Key.cmd,
        '^': '^', 'ß': 'ß', '´': '´'
    }
}

@socketio.on('keyboard_input')
def handle_keyboard_input(data):
    try:
        keyboard.type(data.get('text', ''))
    except Exception as e:
        logger.error(f"Keyboard input error: {e}")

@socketio.on('keyboard_key')
def handle_keyboard_key(data):
    try:
        key_mapping = keyboard_layouts.get(config.get('keyboard_layout', 'qwerty'), {})
        key = data.get('key')
        
        if key in key_mapping:
            key_value = key_mapping[key]
            
            if isinstance(key_value, str):
                if data.get('action') == 'press':
                    keyboard.press(key_value)
                elif data.get('action') == 'release':
                    keyboard.release(key_value)
                else:
                    keyboard.press(key_value)
                    keyboard.release(key_value)
            else:
                if data.get('action') == 'press':
                    keyboard.press(key_value)
                elif data.get('action') == 'release':
                    keyboard.release(key_value)
                else:
                    keyboard.press(key_value)
                    keyboard.release(key_value)
    except Exception as e:
        logger.error(f"Keyboard key error: {e}")

@socketio.on('media_key')
def handle_media_key(data):
    try:
        media_mapping = {
            'play_pause': Key.media_play_pause,
            'volume_up': Key.media_volume_up,
            'volume_down': Key.media_volume_down,
            'volume_mute': Key.media_volume_mute
        }
        
        key = data.get('key')
        if key in media_mapping:
            keyboard.press(media_mapping[key])
            keyboard.release(media_mapping[key])
    except Exception as e:
        logger.error(f"Media key error: {e}")

@socketio.on('start_screen_share')
def handle_start_share():
    global screen_share_active
    if not screen_share_active:
        screen_share_active = True
        frame_executor.submit(generate_frames)

@socketio.on('stop_screen_share')
def handle_stop_share():
    global screen_share_active
    screen_share_active = False

@socketio.on('authenticate')
def handle_authentication(data):
    if config['auth_enabled']:
        current_time = time.time()
        valid = False
        
        if data.get('password') == config['auth_password']:
            valid = True
        
        if not valid and data.get('pairing_code'):
            if current_time < config['pairing_code_expiry']:
                valid = (data['pairing_code'] == config['pairing_code'])
        
        if valid:
            emit('authentication_success')
            config['pairing_code'] = hashlib.sha256(os.urandom(32)).hexdigest()[:6]
            config['pairing_code_expiry'] = current_time + 3600
        else:
            emit('authentication_failure')
    else:
        emit('authentication_success')

@socketio.on('connect')
def handle_connect():
    logger.info(f'Client connected: {request.sid}')
    if config['auth_enabled']:
        emit('authentication_required')

@socketio.on('disconnect')
def handle_disconnect():
    global screen_share_active
    screen_share_active = False
    logger.info(f'Client disconnected: {request.sid}')

if __name__ == '__main__':
    local_ip = get_local_ip()
    logger.info(f" * Running on http://{local_ip}:5000")
    logger.info(f" * Pairing code: {config['pairing_code']}")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)