#!/usr/bin/env python3
"""
VAPID Key Generator for Web Push Notifications
Generates public/private key pairs for VAPID authentication
"""

import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

def generate_vapid_keys():
    """Generate VAPID public and private keys"""
    
    # Generate private key
    private_key = ec.generate_private_key(ec.SECP256R1())
    
    # Get private key in PEM format
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    
    # Get public key
    public_key = private_key.public_key()
    
    # Get public key in uncompressed point format for VAPID
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint
    )
    
    # Encode public key for VAPID (URL-safe base64, no padding)
    public_key_b64 = base64.urlsafe_b64encode(public_bytes).decode('utf-8').rstrip('=')
    
    return {
        'private_key': private_pem.decode('utf-8'),
        'public_key': public_key_b64
    }

def generate_vapid_keys_pywebpush():
    """Generate VAPID keys using pywebpush library"""
    try:
        from py_vapid import Vapid
        
        vapid = Vapid()
        vapid.generate_keys()
        
        return {
            'private_key': vapid.private_key_pem(),
            'public_key': vapid.public_key_b64
        }
    except ImportError:
        print("py-vapid not installed. Using cryptography library instead.")
        return generate_vapid_keys()

if __name__ == "__main__":
    print("🔑 Generating VAPID Keys for Web Push Notifications...\n")
    
    # Try pywebpush method first, fallback to cryptography
    try:
        keys = generate_vapid_keys_pywebpush()
        print("✅ Generated using py-vapid library")
    except:
        keys = generate_vapid_keys()
        print("✅ Generated using cryptography library")
    
    print("\n" + "="*60)
    print("VAPID KEYS (Keep private key secret!)")
    print("="*60)
    
    print("\n🔐 PRIVATE KEY (Keep this secret!):")
    print("-" * 40)
    print(keys['private_key'])
    
    print("\n🔓 PUBLIC KEY (Use in client-side code):")
    print("-" * 40)
    print(keys['public_key'])
    
    print("\n📝 Usage in Flask app:")
    print("-" * 40)
    print(f"VAPID_PRIVATE_KEY = '''{keys['private_key']}'''")
    print(f"VAPID_PUBLIC_KEY = '{keys['public_key']}'")
    
    print("\n📱 Usage in JavaScript:")
    print("-" * 40)
    print(f"const applicationServerPublicKey = '{keys['public_key']}';")
    
    print("\n⚠️  SECURITY NOTES:")
    print("- Store private key securely (environment variables)")
    print("- Never expose private key in client-side code")
    print("- Use HTTPS in production")
    print("- Regenerate keys if compromised")