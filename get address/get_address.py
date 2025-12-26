from web3 import Web3
from eth_abi import encode

w3 = Web3()

# Константы Polymarket на Polygon
SAFE_PROXY_FACTORY = "0xC22834581EbC8527d974F8a1c97E1bEA4EF910BC"
SAFE_SINGLETON = "0x69f4D1788e39c87893C980c06EdF4b7f686e2938"
FALLBACK_HANDLER = "0x017062a1dE2FE6b99BE3d9d37841FeD19F573804"

PROXY_BYTECODE = "0x608060405234801561001057600080fd5b5060405161017138038061017183398101604081905261002f916100b9565b6001600160a01b0381166100945760405162461bcd60e51b815260206004820152602260248201527f496e76616c69642073696e676c65746f6e20616464726573732070726f766964604482015261195960f21b606482015260840160405180910390fd5b600080546001600160a01b0319166001600160a01b03929092169190911790556100e9565b6000602082840312156100cb57600080fd5b81516001600160a01b03811681146100e257600080fd5b9392505050565b6079806100f76000396000f3fe6080604052600080546001600160a01b0316813563530ca43760e11b1415602857808252602082f35b3682833781823684845af490503d82833e806041573d82fd5b503d81f3fea264697066735822122015938e9e8be4f8fae5fd4f60ddb7b87ca3a45e0bbe733cf61440c3e0f0b4e9b364736f6c634300080d0033"


def get_safe_address(eoa_address: str) -> str:
    """Вычисляет адрес Polymarket Smart Wallet по EOA"""
    eoa = Web3.to_checksum_address(eoa_address)

    setup_selector = w3.keccak(text="setup(address[],uint256,address,bytes,address,address,uint256,address)")[:4]

    setup_params = encode(
        ['address[]', 'uint256', 'address', 'bytes', 'address', 'address', 'uint256', 'address'],
        [
            [eoa],
            1,
            "0x0000000000000000000000000000000000000000",
            b"",
            FALLBACK_HANDLER,
            "0x0000000000000000000000000000000000000000",
            0,
            "0x0000000000000000000000000000000000000000",
        ]
    )

    initializer = setup_selector + setup_params

    salt_nonce = 0
    salt = w3.keccak(w3.keccak(initializer) + encode(['uint256'], [salt_nonce]))

    init_code = bytes.fromhex(PROXY_BYTECODE[2:]) + encode(['address'], [SAFE_SINGLETON])
    init_code_hash = w3.keccak(init_code)

    create2_input = (
            bytes.fromhex("ff") +
            bytes.fromhex(SAFE_PROXY_FACTORY[2:]) +
            salt +
            init_code_hash
    )

    address = w3.keccak(create2_input)[12:].hex()
    return Web3.to_checksum_address("0x" + address)


def load_accounts(filename: str) -> list:
    """Загружает адреса из файла, по одному на строку"""
    accounts = []
    with open(filename, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                accounts.append(line)
    return accounts


def main():
    accounts = load_accounts('accounts.txt')

    print(f"Загружено {len(accounts)} аккаунтов\n")
    print("=" * 95)
    print(f"{'EOA':<44} {'Smart Wallet':<44}")
    print("=" * 95)

    with open('results.csv', 'w') as out:
        out.write("eoa,smart_wallet\n")

        for eoa in accounts:
            try:
                proxy = get_safe_address(eoa)
                print(f"{eoa} → {proxy}")
                out.write(f"{eoa},{proxy}\n")
            except Exception as e:
                print(f"{eoa} → Ошибка: {e}")
                out.write(f"{eoa},ERROR\n")

    print("=" * 95)
    print(f"\nРезультаты сохранены в results.csv")


if __name__ == "__main__":
    main()