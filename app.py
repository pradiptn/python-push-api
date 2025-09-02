from flask import Flask, request, Response, jsonify, render_template_string
import sqlite3
import json
import base64
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import os
import requests
from urllib.parse import urlparse
import secrets
from pywebpush import webpush, WebPushException
from dotenv import load_dotenv
load_dotenv()

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)

# Database initialization
def init_db():
    conn = sqlite3.connect('push_notifications.db')
    cursor = conn.cursor()
    
    # Create subscriptions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint TEXT UNIQUE NOT NULL,
            p256dh_key TEXT NOT NULL,
            auth_key TEXT NOT NULL,
            user_agent TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create notifications log table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS notifications_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint TEXT NOT NULL,
            title TEXT,
            body TEXT,
            status TEXT,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

# Initialize database on startup
init_db()

# VAPID keys (generate your own for production)
VAPID_PRIVATE_KEY = """MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgsN3ta3pOAynd+1KA
MxCRhoziqP88+1LAVCTN9r+GgSGhRANCAAQHExTj5HLNROfXNM8wOwmYIRMsL59O
FsZKQnHcRLfnteS8BwrSTpuqYvumQEr2YwORMe2G+BWQaFTvwbjEsS84"""

VAPID_PUBLIC_KEY = "BAcTFOPkcs1E59c0zzA7CZghEywvn04WxkpCcdxEt-e15LwHCtJOm6pi-6ZASvZjA5Ex7Yb4FZBoVO_BuMSxLzg"

VAPID_PUBLIC_KEY_DEMO = "BAcTFOPkcs1E59c0zzA7CZghEywvn04WxkpCcdxEt-e15LwHCtJOm6pi-6ZASvZjA5Ex7Yb4FZBoVO_BuMSxLzg"
VAPID_CLAIMS = {
    "sub": "mailto:nathaniel.pradipta@gmail.com"   # required contact info
}

def encrypt_payload(payload, p256dh_key, auth_key):
    """Encrypt payload for Web Push using ECDH"""
    try:
        # This is a simplified version - in production use pywebpush library
        return base64.urlsafe_b64encode(payload.encode()).decode().rstrip('=')
    except Exception as e:
        print(f"Encryption error: {e}")
        return base64.urlsafe_b64encode(payload.encode()).decode().rstrip('=')

def send_push_notification(endpoint, p256dh_key, auth_key, payload):
    subscription_info = {
        "endpoint": endpoint,
        "keys": {
            "p256dh": p256dh_key,
            "auth": auth_key
        }
    }
    try:
        response = webpush(
            subscription_info,
            data=payload,
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims=VAPID_CLAIMS
        )
        return response.status_code, response.text
    except WebPushException as ex:
        print("Push failed:", repr(ex))
        if ex.response is not None:
            return ex.response.status_code, ex.response.text
        return 500, str(ex)

@app.route('/')
def index():
    """Serve demo page with push notification setup"""
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <title>Push Notification Demo</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }
        .container { background: #f5f5f5; padding: 20px; border-radius: 8px; margin: 20px 0; }
        button { background: #007cba; color: white; border: none; padding: 10px 20px; border-radius: 4px; cursor: pointer; margin: 5px; }
        button:hover { background: #005a87; }
        button:disabled { background: #ccc; cursor: not-allowed; }
        .status { padding: 10px; border-radius: 4px; margin: 10px 0; }
        .success { background: #d4edda; color: #155724; border: 1px solid #c3e6cb; }
        .error { background: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; }
        .info { background: #cce7ff; color: #004085; border: 1px solid #b8daff; }
        input, textarea { width: 100%; padding: 8px; margin: 5px 0; border: 1px solid #ddd; border-radius: 4px; }
        .subscription-info { background: white; padding: 15px; border-radius: 4px; margin: 10px 0; word-break: break-all; }
    </style>
</head>
<body>
    <h1>Firefox Push Notification API Demo</h1>
    
    <div class="container">
        <h2>Step 1: Subscribe to Push Notifications</h2>
        <button id="subscribeBtn" onclick="subscribeToPush()">Subscribe to Push Notifications</button>
        <button id="unsubscribeBtn" onclick="unsubscribeFromPush()" disabled>Unsubscribe</button>
        <div id="subscriptionStatus" class="status info">Click "Subscribe" to enable push notifications</div>
        <div id="subscriptionInfo" class="subscription-info" style="display: none;"></div>
    </div>
    
    <div class="container">
        <h2>Step 2: Send Test Notification</h2>
        <input type="text" id="notificationTitle" placeholder="Notification Title" value="Hello from Flask!">
        <textarea id="notificationBody" placeholder="Notification Body" rows="3">This is a test push notification from your Flask API!</textarea>
        <button id="sendBtn" onclick="sendNotification()" disabled>Send Push Notification</button>
        <div id="sendStatus"></div>
    </div>
    
    <div class="container">
        <h2>API Endpoints</h2>
        <ul>
            <li><strong>POST /api/subscribe</strong> - Subscribe to push notifications</li>
            <li><strong>DELETE /api/subscribe</strong> - Unsubscribe from push notifications</li>
            <li><strong>POST /api/send-notification</strong> - Send notification to all subscribers</li>
            <li><strong>GET /api/subscriptions</strong> - Get all active subscriptions</li>
        </ul>
    </div>

    <script>
        let swRegistration = null;
        let isSubscribed = false;

        const applicationServerPublicKey = '{{ vapid_public_key }}';

        // Convert VAPID key to Uint8Array
        function urlB64ToUint8Array(base64String) {
            const padding = '='.repeat((4 - base64String.length % 4) % 4);
            const base64 = (base64String + padding)
                .replace(/\-/g, '+')
                .replace(/_/g, '/');
            
            const rawData = window.atob(base64);
            const outputArray = new Uint8Array(rawData.length);
            
            for (let i = 0; i < rawData.length; ++i) {
                outputArray[i] = rawData.charCodeAt(i);
            }
            return outputArray;
        }

        // Initialize service worker
        if ('serviceWorker' in navigator && 'PushManager' in window) {
            navigator.serviceWorker.register('/sw.js')
                .then(function(swReg) {
                    console.log('Service Worker is registered', swReg);
                    swRegistration = swReg;
                    initializeUI();
                })
                .catch(function(error) {
                    console.error('Service Worker Error', error);
                    updateStatus('Service Worker registration failed', 'error');
                });
        } else {
            console.warn('Push messaging is not supported');
            updateStatus('Push messaging is not supported by this browser', 'error');
        }

        function initializeUI() {
            swRegistration.pushManager.getSubscription()
                .then(function(subscription) {
                    isSubscribed = !(subscription === null);
                    updateSubscriptionOnServer(subscription);
                    updateUI();
                });
        }

        function updateUI() {
            if (isSubscribed) {
                document.getElementById('subscribeBtn').disabled = true;
                document.getElementById('unsubscribeBtn').disabled = false;
                document.getElementById('sendBtn').disabled = false;
                updateStatus('✓ Subscribed to push notifications', 'success');
            } else {
                document.getElementById('subscribeBtn').disabled = false;
                document.getElementById('unsubscribeBtn').disabled = true;
                document.getElementById('sendBtn').disabled = true;
                updateStatus('Not subscribed to push notifications', 'info');
            }
        }

        function updateStatus(message, type) {
            const statusEl = document.getElementById('subscriptionStatus');
            statusEl.textContent = message;
            statusEl.className = `status ${type}`;
        }

        function subscribeToPush() {
            const applicationServerKey = urlB64ToUint8Array(applicationServerPublicKey);
            
            swRegistration.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: applicationServerKey
            })
            .then(function(subscription) {
                console.log('User is subscribed.');
                updateSubscriptionOnServer(subscription);
                isSubscribed = true;
                updateUI();
                showSubscriptionInfo(subscription);
            })
            .catch(function(err) {
                console.log('Failed to subscribe the user: ', err);
                updateStatus('Failed to subscribe: ' + err.message, 'error');
            });
        }

        function unsubscribeFromPush() {
            swRegistration.pushManager.getSubscription()
                .then(function(subscription) {
                    if (subscription) {
                        return subscription.unsubscribe();
                    }
                })
                .then(function(successful) {
                    updateSubscriptionOnServer(null);
                    isSubscribed = false;
                    updateUI();
                    document.getElementById('subscriptionInfo').style.display = 'none';
                })
                .catch(function(err) {
                    console.log('Error unsubscribing', err);
                });
        }

        function updateSubscriptionOnServer(subscription) {
            if (subscription) {
                // Subscribe
                fetch('/api/subscribe', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        endpoint: subscription.endpoint,
                        keys: {
                            p256dh: arrayBufferToBase64(subscription.getKey('p256dh')),
                            auth: arrayBufferToBase64(subscription.getKey('auth'))
                        }
                    })
                })
                .then(response => response.json())
                .then(data => console.log('Subscription saved:', data));
            } else {
                // Unsubscribe
                fetch('/api/subscribe', {
                    method: 'DELETE',
                    headers: {
                        'Content-Type': 'application/json',
                    }
                });
            }
        }

        function arrayBufferToBase64(buffer) {
            const bytes = new Uint8Array(buffer);
            let binary = '';
            for (let i = 0; i < bytes.byteLength; i++) {
                binary += String.fromCharCode(bytes[i]);
            }
            return window.btoa(binary);
        }

        function showSubscriptionInfo(subscription) {
            const info = {
                endpoint: subscription.endpoint,
                p256dh: arrayBufferToBase64(subscription.getKey('p256dh')),
                auth: arrayBufferToBase64(subscription.getKey('auth'))
            };
            
            document.getElementById('subscriptionInfo').innerHTML = `
                <h3>Subscription Details:</h3>
                <strong>Endpoint:</strong> ${info.endpoint}<br>
                <strong>P256DH Key:</strong> ${info.p256dh}<br>
                <strong>Auth Key:</strong> ${info.auth}
            `;
            document.getElementById('subscriptionInfo').style.display = 'block';
        }

        function sendNotification() {
            const title = document.getElementById('notificationTitle').value;
            const body = document.getElementById('notificationBody').value;
            
            fetch('/api/send-notification', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    title: title,
                    body: body,
                    icon: '/static/icon.png',
                    badge: '/static/badge.png'
                })
            })
            .then(response => response.json())
            .then(data => {
                const statusEl = document.getElementById('sendStatus');
                if (data.success) {
                    statusEl.innerHTML = `<div class="status success">✓ Notification sent to ${data.sent_count} subscribers</div>`;
                } else {
                    statusEl.innerHTML = `<div class="status error">✗ Failed to send notification: ${data.error}</div>`;
                }
            })
            .catch(error => {
                document.getElementById('sendStatus').innerHTML = `<div class="status error">✗ Error: ${error.message}</div>`;
            });
        }
    </script>
</body>
</html>
    ''', vapid_public_key=VAPID_PUBLIC_KEY_DEMO)
@app.route('/sw.js')
def service_worker():
    sw_code = '''
self.addEventListener('push', function(event) {
    console.log('[Service Worker] Push Received.');

    let notificationData = {};
    
    if (event.data) {
        try {
            notificationData = event.data.json();
        } catch (e) {
            notificationData = {
                title: 'Push Notification',
                body: event.data.text() || 'New notification received'
            };
        }
    } else {
        notificationData = {
            title: 'Push Notification',
            body: 'New notification received'
        };
    }
    
    const options = {
        body: notificationData.body || 'Default notification body',
        icon: notificationData.icon || '/static/icon.png',
        badge: notificationData.badge || '/static/badge.png',
        tag: 'flask-push-notification',
        requireInteraction: false
    };
    
    event.waitUntil(
        self.registration.showNotification(notificationData.title || 'Flask Push API', options)
    );
});

self.addEventListener('notificationclick', function(event) {
    console.log('[Service Worker] Notification click Received.');
    event.notification.close();
    event.waitUntil(clients.openWindow('/'));
});
    '''
    return Response(sw_code, mimetype='application/javascript')

@app.route('/api/subscribe', methods=['POST'])
def subscribe():
    """Subscribe user to push notifications"""
    try:
        data = request.get_json()
        
        if not data or 'endpoint' not in data or 'keys' not in data:
            return jsonify({'error': 'Invalid subscription data'}), 400
        
        endpoint = data['endpoint']
        p256dh_key = data['keys']['p256dh']
        auth_key = data['keys']['auth']
        user_agent = request.headers.get('User-Agent', '')
        
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        # Insert or update subscription
        cursor.execute('''
            INSERT OR REPLACE INTO subscriptions (endpoint, p256dh_key, auth_key, user_agent)
            VALUES (?, ?, ?, ?)
        ''', (endpoint, p256dh_key, auth_key, user_agent))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'message': 'Subscription saved successfully'
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/subscribe', methods=['DELETE'])
def unsubscribe():
    """Unsubscribe user from push notifications"""
    try:
        # In a real app, you'd identify the user by session/token
        # For demo, we'll delete all subscriptions
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        cursor.execute('DELETE FROM subscriptions')
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'message': 'Unsubscribed successfully'
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/send-notification', methods=['POST'])
def send_notification():
    """Send push notification to all subscribers"""
    try:
        data = request.get_json()
        
        if not data or 'title' not in data:
            return jsonify({'error': 'Title is required'}), 400
        
        notification_payload = {
            'title': data['title'],
            'body': data.get('body', ''),
            'icon': data.get('icon', '/static/icon.png'),
            'badge': data.get('badge', '/static/badge.png')
        }
        
        # Get all active subscriptions
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        cursor.execute('SELECT endpoint, p256dh_key, auth_key FROM subscriptions')
        subscriptions = cursor.fetchall()
        
        sent_count = 0
        failed_count = 0
        
        for endpoint, p256dh_key, auth_key in subscriptions:
            try:
                status_code, response_text = send_push_notification(
                    endpoint, p256dh_key, auth_key, 
                    json.dumps(notification_payload)
                )
                
                if 200 <= status_code < 300:
                    sent_count += 1
                    status = 'sent'
                else:
                    failed_count += 1
                    status = f'failed: {status_code}'
                    
                # Log notification
                cursor.execute('''
                    INSERT INTO notifications_log (endpoint, title, body, status)
                    VALUES (?, ?, ?, ?)
                ''', (endpoint, notification_payload['title'], notification_payload['body'], status))
                
            except Exception as e:
                failed_count += 1
                print("error when pushing the notifications", e)
                cursor.execute('''
                    INSERT INTO notifications_log (endpoint, title, body, status)
                    VALUES (?, ?, ?, ?)
                ''', (endpoint, notification_payload['title'], notification_payload['body'], f'error: {e}'))
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True,
            'sent_count': sent_count,
            'failed_count': failed_count,
            'message': f'Notification sent to {sent_count} subscribers'
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/subscriptions', methods=['GET'])
def get_subscriptions():
    """Get all active subscriptions"""
    try:
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, endpoint, user_agent, created_at 
            FROM subscriptions 
            ORDER BY created_at DESC
        ''')
        
        subscriptions = []
        for row in cursor.fetchall():
            subscriptions.append({
                'id': row[0],
                'endpoint': row[1],
                'user_agent': row[2],
                'created_at': row[3]
            })
        
        conn.close()
        
        return jsonify({
            'success': True,
            'subscriptions': subscriptions,
            'count': len(subscriptions)
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/notifications-log', methods=['GET'])
def get_notifications_log():
    """Get notifications log"""
    try:
        limit = request.args.get('limit', 50, type=int)
        
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, endpoint, title, body, status, sent_at 
            FROM notifications_log 
            ORDER BY sent_at DESC 
            LIMIT ?
        ''', (limit,))
        
        notifications = []
        for row in cursor.fetchall():
            notifications.append({
                'id': row[0],
                'endpoint': row[1],
                'title': row[2],
                'body': row[3],
                'status': row[4],
                'sent_at': row[5]
            })
        
        conn.close()
        
        return jsonify({
            'success': True,
            'notifications': notifications,
            'count': len(notifications)
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/send-to-endpoint', methods=['POST'])
def send_to_specific_endpoint():
    """Send notification to a specific endpoint"""
    try:
        data = request.get_json()
        
        if not data or 'endpoint' not in data or 'title' not in data:
            return jsonify({'error': 'Endpoint and title are required'}), 400
        
        endpoint = data['endpoint']
        
        # Get subscription details
        conn = sqlite3.connect('push_notifications.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT p256dh_key, auth_key FROM subscriptions WHERE endpoint = ?
        ''', (endpoint,))
        
        result = cursor.fetchone()
        if not result:
            return jsonify({'error': 'Subscription not found'}), 404
        
        p256dh_key, auth_key = result
        
        # notification_payload = {
        #     'title': data['title'],
        #     'body': data.get('body', ''),
        #     'icon': data.get('icon', '/static/icon.png'),
        #     'badge': data.get('badge', '/static/badge.png')
        # }
        notification_payload = {
            'title': data['title'],
            'body': data.get('body', ''),
        }
        
        status_code, response_text = send_push_notification(
            endpoint, p256dh_key, auth_key, 
            json.dumps(notification_payload)
        )
        
        # Log notification
        status = 'sent' if 200 <= status_code < 300 else f'failed: {status_code}'
        cursor.execute('''
            INSERT INTO notifications_log (endpoint, title, body, status)
            VALUES (?, ?, ?, ?)
        ''', (endpoint, notification_payload['title'], notification_payload['body'], status))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': 200 <= status_code < 300,
            'status_code': status_code,
            'response': response_text
        })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Static files for icons (you can replace these with actual images)
@app.route('/static/icon.png')
def icon():
    # Return a simple 1x1 PNG for demo
    return b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xdb\x00\x00\x00\x00IEND\xaeB`\x82', 200, {'Content-Type': 'image/png'}

@app.route('/static/badge.png')
def badge():
    # Return a simple 1x1 PNG for demo
    return b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xdb\x00\x00\x00\x00IEND\xaeB`\x82', 200, {'Content-Type': 'image/png'}

if __name__ == '__main__':
    print("🚀 Flask Push Notification API Server Starting...")
    print("📱 Open http://localhost:8080 in Firefox to test push notifications")
    print("📋 API Endpoints:")
    print("   POST /api/subscribe - Subscribe to notifications")
    print("   DELETE /api/subscribe - Unsubscribe")
    print("   POST /api/send-notification - Send to all subscribers")
    print("   GET /api/subscriptions - List subscriptions")
    print("   POST /api/send-to-endpoint - Send to specific endpoint")
    
    app.run(debug=True, host='0.0.0.0', port=8080)