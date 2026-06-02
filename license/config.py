"""
License server configuration.
Replace SERVER_URL with your actual server address before distributing.
The URL is base64-encoded so it does not appear in plaintext in the binary.
"""
import base64

# ------------------------------------------------------------------
# CONFIGURE BEFORE BUILD:
#   python -c "import base64; print(base64.b64encode(b'http://SEU-IP:5000').decode())"
#   Then paste the result below.
# ------------------------------------------------------------------
_ENCODED_URL = b"aHR0cDovL2xvY2FsaG9zdDo1MDAw"  # http://localhost:5000

SERVER_URL: str = base64.b64decode(_ENCODED_URL).decode()

# Cache TTL — how many hours before the client must re-validate online
CACHE_TTL_HOURS: int = 24

PRODUCT_NAME: str = "Keef"
PRODUCT_VERSION: str = "1.0.0"
