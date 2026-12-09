
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from pathlib import Path

# Create keys directory
keys_dir = Path("keys")
keys_dir.mkdir(exist_ok=True)

# Generate 2048-bit RSA private key
private_key = rsa.generate_private_key(
    public_exponent=65537,
    key_size=2048,
)

# Export private key
private_pem = private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.TraditionalOpenSSL,
    encryption_algorithm=serialization.NoEncryption(),
)

# Export matching public key
public_pem = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
)

# Save both keys
(keys_dir / "jwt-private.pem").write_bytes(private_pem)
(keys_dir / "jwt-public.pem").write_bytes(public_pem)

print("JWT RSA keys generated successfully!")
print("Private key:", keys_dir / "jwt-private.pem")
print("Public key:", keys_dir / "jwt-public.pem")
