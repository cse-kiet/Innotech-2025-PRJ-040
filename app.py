from flask import Flask, render_template, request, jsonify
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
import hashlib
import logging
from datetime import datetime
import platform
import qrcode
from io import BytesIO
import base64

# Import project modules
from utils.device_detection import get_client_info

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.urandom(24)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Initialize controllers (KEEP YOUR EXISTING MOUSE LOGIC)
mouse = Controller()
keyboard = KeyboardController()
screen_share_active = False
frame_executor = ThreadPoolExecutor(max_workers=4)

# Configuration (KEEP YOUR EXISTING CONFIG)
config = {
    'mouse_sensitivity': 2.2,
    'scroll_sensitivity': 1.0,
    'double_click_time': 300,
    'theme': 'dark',
    'enable_visual_feedback': True,
    'video_quality': 80,
    'max_fps': 30,
    'auth_enabled': True,
    'auth_password': 'admin123',  # Default password
    'pairing_code': hashlib.sha256(os.urandom(32)).hexdigest()[:6],
    'pairing_code_expiry': time.time() + 3600  # 1 hour expiry
}

# Track authenticated clients
authenticated_clients = set()

# Server instance management
server_instance = {
    'start_time': datetime.now(),
    'total_connections': 0,
    'current_connections': 0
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

def generate_qr_code(url):
    """Generate QR code for mobile connection"""
    try:
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(url)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="black", back_color="white")
        buffered = BytesIO()
        img.save(buffered, format="PNG")
        img_str = base64.b64encode(buffered.getvalue()).decode()
        return f"data:image/png;base64,{img_str}"
    except Exception as e:
        logger.error(f"QR code generation error: {e}")
        return None

def generate_frames():
    """YOUR EXISTING SCREEN CAPTURE FUNCTION - UNCHANGED"""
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
                
                # Encode frame
                _, buffer = cv2.imencode('.jpg', frame, [
                    cv2.IMWRITE_JPEG_QUALITY, config['video_quality'],
                    cv2.IMWRITE_JPEG_OPTIMIZE, 1
                ])
                
                payload = {
                    'image': base64.b64encode(buffer).decode('utf-8'),
                    'quality': config['video_quality'],
                    'timestamp': time.time(),
                    'cursor': {'x': scaled_x, 'y': scaled_y}
                }
                
                socketio.emit('screen_frame', payload)
                
                # Frame rate control
                processing_time = time.time() - start_time
                sleep_time = max(0, (1.0 / target_fps) - processing_time)
                if sleep_time > 0:
                    time.sleep(sleep_time)
                
            except Exception as e:
                logger.error(f"Capture error: {e}")
                break

# Routes
@app.route('/')
def index():
    """Main route - serve desktop dashboard on desktop, mobile interface on mobile"""
    client_info = get_client_info(request)
    local_ip = get_local_ip()
    
    if client_info['device_type'] == 'mobile':
        # Serve your original mobile interface for mobile devices
        return render_template('index.html', server_ip=local_ip)
    else:
        # Serve desktop dashboard for computers
        qr_code = generate_qr_code(f"http://{local_ip}:5000")
        return render_template('desktop.html', 
                             server_ip=local_ip, 
                             qr_code=qr_code,
                             server_url=f"http://{local_ip}:5000")

@app.route('/mobile')
def mobile_interface():
    """Direct access to mobile interface (your original interface)"""
    local_ip = get_local_ip()
    return render_template('index.html', server_ip=local_ip)

@app.route('/api/status')
def api_status():
    """API endpoint for server status"""
    return jsonify({
        'status': 'running',
        'start_time': server_instance['start_time'].isoformat(),
        'total_connections': server_instance['total_connections'],
        'current_connections': server_instance['current_connections'],
        'authenticated_clients': len(authenticated_clients),
        'screen_share_active': screen_share_active,
        'pairing_code': config['pairing_code']
    })

# YOUR EXISTING SOCKETIO HANDLERS - COMPLETELY UNCHANGED
@socketio.on('move_mouse')
def handle_move_mouse(data):
    if request.sid not in authenticated_clients:
        return
    try:
        sensitivity = config['mouse_sensitivity']
        current_x, current_y = mouse.position
        mouse.position = (
            current_x + data.get('deltaX', 0) * sensitivity,
            current_y + data.get('deltaY', 0) * sensitivity
        )
    except Exception as e:
        logger.error(f"Mouse movement error: {e}")

@socketio.on('click')
def handle_click(data):
    if request.sid not in authenticated_clients:
        return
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
    if request.sid not in authenticated_clients:
        return
    try:
        sensitivity = config['scroll_sensitivity']
        mouse.scroll(0, data.get('deltaY', 0) * sensitivity / 100)
    except Exception as e:
        logger.error(f"Scroll error: {e}")

@socketio.on('keyboard_input')
def handle_keyboard_input(data):
    if request.sid not in authenticated_clients:
        return
    try:
        keyboard.type(data.get('text', ''))
    except Exception as e:
        logger.error(f"Keyboard input error: {e}")

@socketio.on('keyboard_key')
def handle_keyboard_key(data):
    if request.sid not in authenticated_clients:
        return
    try:
        key_mapping = {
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
        }
        
        key = data.get('key')
        if key in key_mapping:
            keyboard.press(key_mapping[key])
            keyboard.release(key_mapping[key])
    except Exception as e:
        logger.error(f"Keyboard key error: {e}")

@socketio.on('media_key')
def handle_media_key(data):
    if request.sid not in authenticated_clients:
        return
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
    if request.sid not in authenticated_clients:
        return
    global screen_share_active
    if not screen_share_active:
        screen_share_active = True
        frame_executor.submit(generate_frames)
        emit('screen_share_status', {'active': True})

@socketio.on('stop_screen_share')
def handle_stop_share():
    if request.sid not in authenticated_clients:
        return
    global screen_share_active
    screen_share_active = False
    emit('screen_share_status', {'active': False})

@socketio.on('authenticate')
def handle_authentication(data):
    current_time = time.time()
    valid = False
    
    if data.get('password') == config['auth_password']:
        valid = True
    
    if not valid and data.get('pairing_code'):
        if current_time < config['pairing_code_expiry']:
            valid = (data['pairing_code'] == config['pairing_code'])
    
    if valid:
        authenticated_clients.add(request.sid)
        emit('authentication_success')
        config['pairing_code'] = hashlib.sha256(os.urandom(32)).hexdigest()[:6]
        config['pairing_code_expiry'] = current_time + 3600
    else:
        emit('authentication_failure')
        if request.sid in authenticated_clients:
            authenticated_clients.remove(request.sid)

@socketio.on('connect')
def handle_connect():
    client_info = get_client_info(request)
    server_instance['total_connections'] += 1
    server_instance['current_connections'] += 1
    
    logger.info(f'Client connected: {request.sid} ({client_info["device_type"]})')
    emit('authentication_required')
    emit('pairing_code', {'code': config['pairing_code']})

@socketio.on('disconnect')
def handle_disconnect():
    global screen_share_active
    if request.sid in authenticated_clients:
        authenticated_clients.remove(request.sid)
    screen_share_active = False
    server_instance['current_connections'] -= 1
    logger.info(f'Client disconnected: {request.sid}')

if __name__ == '__main__':
    local_ip = get_local_ip()
    logger.info(f"🚀 Server running on http://{local_ip}:5000")
    logger.info(f"📱 Mobile interface: http://{local_ip}:5000 (auto-detected)")
    logger.info(f"🖥️  Desktop dashboard: http://{local_ip}:5000 (on computers)")
    logger.info(f"🔑 Pairing code: {config['pairing_code']}")
    logger.info(f"🔒 Password: {config['auth_password']}")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)