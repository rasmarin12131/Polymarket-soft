
CHAINS_DATA = {
    'ethereum': {'explorer': 'https://etherscan.io/tx/'},
    'base': {'explorer': 'https://basescan.org/tx/'},
    'arbitrum': {'explorer': 'https://arbiscan.io/tx/'},
    'zksync': {'explorer': 'https://era.zksync.network/tx/'},
    'optimism': {'explorer': 'https://optimistic.etherscan.io/tx/'},
    'scroll': {'explorer': 'https://scrollscan.com/tx/'},
    'nova': {'explorer': 'https://nova-explorer.arbitrum.io/tx/'},
    'linea': {'explorer': 'https://lineascan.build/tx/'},
    'bsc': {'explorer': 'https://bscscan.com/tx/'},
    'polygon': {'explorer': 'https://polygonscan.com/tx/'},
    'celo': {'explorer': 'https://celoscan.io/tx/'},
    'moonbeam': {'explorer': 'https://moonscan.io/tx/'},
    'fantom': {'explorer': 'https://ftmscan.com/tx/'},
    'avax': {'explorer': 'https://snowtrace.io/tx/'},
    'zora': {'explorer': 'https://explorer.zora.energy/tx/'},
}

TOKEN_ADDRESSES = {
    "polygon": {
        "USDC.e": "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174",
        "USDC": "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",
        "USDT": "0xc2132D05D31c914a87C6611C10748AEb04B58e8F",
        "Uniswap": "0xE592427A0AEce92De3Edee1F18E0157C05861564",
        "Polymarket": "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045",
        "USDC-USDC.e": "0xD36ec33c8bed5a9F7B6630855f1533455b98a418",
    },
    "arbitrum": {
        "USDC": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
        "USDT": "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9",
    },
    "optimism": {
        "USDC": "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85",
        "USDT": "0x94b008aA00579c1307B0EF2c499aD98a8ce58e58",
    },
    "base": {
        "USDC": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "USDT": "0xfde4C96c8593536E31F229EA8f37b2ADa2699bb2",
    },

}
POLYMARKET_ADDRESSES = {
    "Conditional": "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045",
    "Exchange": "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E",
    "ExchangeRisk": "0xC5d563A36AE78145C45a50134d48A1215220f80a",
    "RiskAdapter": "0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296",
}

ROUNDING_CONFIG = {
    "0.1": {
        "price": 1,
        "size": 2,
        "amount": 3
    },
    "0.01": {
        "price": 2,
        "size": 2,
        "amount": 4
    },
    "0.001": {
        "price": 3,
        "size": 2,
        "amount": 5
    },
    "0.0001": {
        "price": 4,
        "size": 2,
        "amount": 6
    }
}
BUY_SELL = {
    0: "BUY",
    1: "SELL",
    "BUY": 0,
    "SELL": 1,
}

OKX_CHAINS = {
    "ethereum": {
        "chain_name": "ERC20",
        "tokens_name": {
            "NATIVE": "ETH"
        }
    },
    "polygon": {
        "chain_name": "Polygon",
        "tokens_name": {
            "NATIVE": "POL",
            "USDC.e": "USDC",
            "USDC": "USDC",
            "USDT": "USDT",
        }
    },
    "arbitrum": {
        "chain_name": "Arbitrum One",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "optimism": {
        "chain_name": "Optimism",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "base": {
        "chain_name": "Base",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            # "USDT": "",
        },
    },
}

BITGET_CHAINS = {
    "ethereum": {
        "chain_name": "ERC20",
        "tokens_name": {
            "NATIVE": "ETH"
        }
    },
    "polygon": {
        "chain_name": "Polygon",
        "tokens_name": {
            "NATIVE": "POL",
            "USDC.e": "MATICUSDCE",
            "USDC": "USDC",
            "USDT": "USDT",
        }
    },
    "arbitrum": {
        "chain_name": "ArbitrumOne",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "optimism": {
        "chain_name": "Optimism",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "base": {
        "chain_name": "BASE",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            # "USDT": "",
        },
    },
}

BINANCE_CHAINS = {
    "ethereum": {
        "chain_name": "ERC20",
        "tokens_name": {
            "NATIVE": "ETH"
        }
    },
    "polygon": {
        "chain_name": "MATIC",
        "tokens_name": {
            "NATIVE": "POL",
            "USDC.e": "MATICUSDCE",
            "USDC": "USDC",
            "USDT": "USDT",
        }
    },
    "arbitrum": {
        "chain_name": "ARBITRUM",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "optimism": {
        "chain_name": "OPTIMISM",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "base": {
        "chain_name": "BASE",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            # "USDT": "",
        },
    },
}

BYBIT_CHAINS = {
    "ethereum": {
        "chain_name": "ETH",
        "tokens_name": {
            "NATIVE": "ETH"
        }
    },
    "polygon": {
        "chain_name": "MATIC",
        "tokens_name": {
            "NATIVE": "POL",
            "USDC": "USDC",
            "USDT": "USDT",
        }
    },
    "arbitrum": {
        "chain_name": "ARBI",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "optimism": {
        "chain_name": "OP",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            "USDT": "USDT",
        },
    },
    "base": {
        "chain_name": "BASE",
        "tokens_name": {
            "NATIVE": "ETH",
            "USDC": "USDC",
            # "USDT": "",
        },
    },
}
