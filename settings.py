
SHUFFLE_WALLETS     = False                # True | False - перемешивать ли кошельки
RETRY               = 3                     # кол-во попыток при ошибках / фейлах

ETH_MAX_GWEI        = 10
GWEI_MULTIPLIER     = 1.05                  # умножать текущий гвей при отправке транз на 5%
TO_WAIT_TX          = 1                     # сколько минут ожидать транзакцию. если транза будет находится в пендинге после указанного времени то будет считатся зафейленной

RPCS                = {
    'ethereum'  : 'https://eth1.lava.build',
    'polygon'   : 'https://polygon-pokt.nodies.app',
    'base'      : 'https://1rpc.io/base',
    'arbitrum'  : 'https://1rpc.io/arb',
    'optimism'  : 'https://0xrpc.io/op',
}


# --- POLYMARKET SETTINGS ---

BID_SETTINGS        = {
    "WITH_DEPOSIT"  : True,                # True - перед ставка пополнять USDC.e на всех аккаунтах
                                            # False - сразу делать ставки, без пополнений
    "AMOUNTS"       : {
        "amounts"   : [5, 5.4],             # ставить от 10 до 20 USDC | укажите здесь [0, 0] для использования процентов
        "percents"  : [50, 60],             # ставить 40%-60% всего баланса USDC
        "max_spread": 5,                    # максимальная разница (покупка/продажа) при ставке - 2 цента
    },
    "LIST"          : [                     # ссылки на события для ставок | оставьте пустым для парсинга и выбора рандомного
         #"https://polymarket.com/event/bitcoin-up-or-down-on-december-25",
         #"https://polymarket.com/event/ethereum-up-or-down-on-december-25?tid=1766657362470",
         #"https://polymarket.com/event/solana-up-or-down-on-december-25?tid=1766657372785",
         #"https://polymarket.com/event/xrp-up-or-down-on-december-25?tid=1766657384816",
         # "https://polymarket.com/event/rainbow-fdv-above-one-day-after-launch",

    ],

    "SINGLE_BUY"    : [
        {
             "link": "https://polymarket.com/event/romania-bucharest-mayoral-election",  # ссылка на событие
             "event_name": "Călin Georgescu", # название исхода в этом событии
           "vote": 1,                      # 1 - ставить на левое (обычно Yes) | 2 - ставить на правое (обычно No)
        },
    ],
    "MIN_EVENT_PERCENT": 97,                # выбирать ставки в которых минимальный процент исхода не менее 25%
}

AUTOMODE_SETTINGS   = {
    "BID_AMOUNTS" : [3, 5],                 # каждый аккаунт должен сделать от 3 до 5 ставок на события
    "ACCS_PER_BID": [1, 1],                 # в вилке одного события будет учавствовать от 2 до 4 аккаунтов
    "SELL_EVENTS" : False,                   # True - продавать события после их покупки
                                            # False - не продавать события (например для последующего их клейма)
}

# --- VOLUME SCENARIO SETTINGS ---
# дополнительные настройки для режима Automode Volume, позволяющие
# покупать/продавать выбранный исход по лимиту/маркету с паузой перед продажей
VOLUME_SCENARIO    = {
    "ENABLED"      : True,                 # True - использовать сценарий ниже вместо стандартного круга
    "CYCLES_NUMBER": 1,                    # количество циклов (buy + sell) для каждого аккаунта перед переходом к следующему
    "EVENT"        : {
        "link"     : "https://polymarket.com/event/turnout-in-2025-honduran-general-election",                    # ссылка на событие
        "event_name": "70-75%",                   # название исхода в событии
        "vote"     : "YES",                 # "YES"/"NO" или 1 (левый) / 2 (правый)
    },
    "BUY"          : {
        "order_type": "market",             # "market" | "limit" (limit использует GTC)
        "AMOUNTS"  : None,                  # None - использовать BID_SETTINGS["AMOUNTS"]; либо структура как там
    },
    "SELL"         : {
        "order_type": "liit",              # "market" | "limit"
        "limit_price": 0.1,                 # цена для лимит-ордера в центах (0.1-99.9); None - использовать цену из ордербука
        "percent"  : [100, 100],             # продать от 50% до 100% купленных долей
        "timeout"  : [100, 120],            # пауза перед продажей, сек
    }
}

SELL_LIST           = [                     # ссылки на события для продажи ставок | оставьте список пустым что бы продать все события

]

WITHDRAW_USDC_SETTINGS   = {                # настройка вывода USDC.e на кошелек и биржу с Polymarket (для режимов Sell, Automode и Withdraw)
    "wrap_usdc"     : True,                 # True - выводить USDC, False - выводить USDC.e
    "withdraw"      : True,                # нужно ли выводить USDC.e после прогона аккаунта с Polymarket на кошелек
    "withdraw_only" : Falsercecre,               # True - только выводить без продажи позиций (только для режима Sell) | False - продавать позиции и выводить
    "withdraw_chain": "base",              # цепь для вывода: "polygon" | "base" | "arbitrum" | "optimism" - для Base не нужны POL токены для газа
    "withdraw_range": {                     # сколько выводить с баланса Polymarket на кошелек
        "keep_amount": [1, 1],              # сколько USDC оставлять на балансе Polymarket | для использования процентов поставьте здесь [0, 0]
        "percent"    : [1, 1],          # выводить от 100% до 100% баланса USDC.e | для использования процентов поставьте в keep_amount [0, 0]
    },
    "to_exchange"   : True,                # после вывода USDC.e с Polymarket - отправлять на биржу
    "keep_values"   : [0.5, 0.5],             # при отправке на биржу - оставлять на кошельке 1-5.5 USDC.e
}


# --- ONCHAIN SETTINGS ---
DEPOSIT_SETTINGS    = {
    "use_balance"   : True,                 # True - если баланса какого-то токена в какой-то сети будет достаточно...
                                            # ... то депать, используя текущий баланс
                                            # False - депать на полимаркет только выводя с биржи
    "MIN_BALANCE"   : 10,                   # минимальный баланс токена (в $), при котором можно депать с кошелька
    "WITHDRAW_AMOUNT": 10,                # сколько ДЕПАТЬ с кошелька (в $) за один раз; None - использовать рандом между MIN_BALANCE и балансом
    "tokens": {                             # список сетей и токенов для проверки баланса и/или вывода с биржи и депа
        "base"      : ["USDC"],
    },
}

SLEEP_AFTER_ACC     = [20, 40]              # задержка после каждого аккаунта 20-40 секунд
SLEEP_AFTER_TX      = [10, 20]              # задержка после каждой транзы 10-20 секунд
SLEEP_AFTER_EVENT   = [10, 20]              # задержка после каждой законечнной вилки 10-20 секунд. будет использоваться вместе с задрежкой после аккаунта

MIN_POL_BALANCE     = 0               # если баланс POL в Polygon на кошельке меньше - выводит с биржи | 0 что бы не выводить
MIN_USDC_BALANCE    = 2                 # если баланс USDC в Polygon на счету меньше - выводит с биржи на кошелек и переводит на счет
WITHDRAW_SETTINGS   = {
    "EXCHANGE"      : "Bitget",                # "OKX" | "Bybit" | "Bitget" | "Binance" | с какой биржи выводить на кошельки
    "AMOUNTS": {
        "NATIVE"    : [0, 0],       # сколько нативки выводить в Polygon
        "STABLE"    : [10, 10],             # сколько USDC/USDT выводить с биржи в случайную сеть
    }
}


# --- PERSONAL SETTINGS ---

OKX_API_KEY         = ''
OKX_API_SECRET      = ''
OKX_API_PASSWORD    = ''

BYBIT_KEY           = ''
BYBIT_SECRET        = ''

BITGET_KEY          = 'bg_86262806406f66326aaa68bd9637f0c5'
BITGET_SECRET       = '76bcd7b1e14dae30598ef625b5aa43069a9041edd8134207edd7b9d74a939228'
BITGET_PASSWORD     = 'jdhasijhdijasdjksh21231'

BINANCE_KEY         = ''
BINANCE_SECRET      = ''

PROXY_TYPE          = "file"                # "mobile" - для мобильных/резидентских прокси, указанных ниже | "file" - для статичных прокси из файла `proxies.txt`
PROXY               = 'http://user204537o6596r282026:qd0v2b@pool.proxys.io:10001' # что бы не использовать прокси - оставьте как есть
CHANGE_IP_LINK      = 'https://changeip.mobileproxy.space/?proxy_key=...&format=json'

TG_BOT_TOKEN        = ''                    # токен от тг бота (`12345:Abcde`) для уведомлений. если не нужно - оставляй пустым
TG_USER_ID          = []                    # тг айди куда должны приходить уведомления. [21957123] - для отправления уведомления только себе, [21957123, 103514123] - отправлять нескольким людями
