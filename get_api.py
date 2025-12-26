from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds

# Подключаешься с приватным ключом кошелька
client = ClobClient(
    host="https://clob.polymarket.com",
    chain_id=137,  # Polygon
    key="aa3ffe1d37bd27c459f60f99638ec9eeb366e592c919abf0b46a5ad4811e50bf"  # тот же кошелёк что на Polymarket
)

# Генерируешь API credentials
creds = client.create_api_creds()

print(f"API Key: {creds.api_key}")
print(f"API Secret: {creds.api_secret}")
print(f"Passphrase: {creds.api_passphrase}")