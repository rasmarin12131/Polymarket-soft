from eth_account.messages import (
    encode_defunct,
    encode_typed_data,
    _hash_eip191_message
)
from web3.middleware import geth_poa_middleware
from ccxt import binance, bybit, bitget
from datetime import datetime, timezone
from typing import Union, Optional, Any
from random import uniform, randint
from requests import get, post
from time import sleep, time
from web3 import Web3
import base64
import hmac

from modules.utils import logger, sleeping
from modules.database import DataBase
from modules.retry import retry
import modules.config as config
import settings

from requests.exceptions import HTTPError
from web3.exceptions import ContractLogicError, BadFunctionCallOutput


class Wallet:
    def __init__(self, privatekey: str, encoded_pk: str, db: DataBase, browser=None, recipient: str = None):
        self.privatekey = privatekey
        self.encoded_pk = encoded_pk
        self.account = Web3().eth.account.from_key(privatekey)
        self.address = self.account.address
        self.recipient = Web3().to_checksum_address(recipient) if recipient else None
        self.browser = browser
        self.db = db

        self.max_retries = 5


    def get_web3(self, chain_name: str):
        if (
                settings.RPCS[chain_name] == "https://rpc.zora.energy" and
                self.browser.proxy not in ['http://log:pass@ip:port', '', None]
        ):
            request_kwargs = {"proxies": {'https': self.browser.proxy, 'http': self.browser.proxy}}
        else:
            request_kwargs = None
        web3 = Web3(Web3.HTTPProvider(settings.RPCS[chain_name], request_kwargs=request_kwargs))
        web3.middleware_onion.inject(geth_poa_middleware, layer=0)
        return web3


    def wait_for_gwei(self):
        for chain_data in [
            {'chain_name': 'ethereum', 'max_gwei': settings.ETH_MAX_GWEI},
        ]:
            first_check = True
            while True:
                try:
                    new_gwei = round(self.get_web3(chain_name=chain_data['chain_name']).eth.gas_price / 10 ** 9, 2)
                    if new_gwei < chain_data["max_gwei"]:
                        if not first_check: logger.debug(f'[•] Web3 | New {chain_data["chain_name"].title()} GWEI is {new_gwei}')
                        break
                    sleep(5)
                    if first_check:
                        first_check = False
                        logger.debug(f'[•] Web3 | Waiting for GWEI in {chain_data["chain_name"].title()} at least {chain_data["max_gwei"]}. Now it is {new_gwei}')
                except Exception as err:
                    logger.warning(f'[•] Web3 | {chain_data["chain_name"].title()} gwei waiting error: {err}')
                    sleeping(10)


    def get_gas(self, chain_name, increasing_gwei: float = 0):
        web3 = self.get_web3(chain_name=chain_name)
        max_priority = int(web3.eth.max_priority_fee * (settings.GWEI_MULTIPLIER + increasing_gwei))
        last_block = web3.eth.get_block('latest')
        base_fee = max(last_block['baseFeePerGas'], web3.eth.gas_price)
        block_filled = last_block['gasUsed'] / last_block['gasLimit'] * 100
        if block_filled > 50: base_fee *= 1.127

        max_fee = int(base_fee + max_priority)

        return {'maxPriorityFeePerGas': max_priority, 'maxFeePerGas': max_fee}

    def wait_for_tx(self, chain_name: str, tx_hash: str):
        web3 = self.get_web3(chain_name)
        while True:
            try:
                return web3.eth.wait_for_transaction_receipt(tx_hash, timeout=int(settings.TO_WAIT_TX * 60)).status
            except HTTPError as err:
                logger.error(f'[-] Web3 | Coudlnt get TX, probably you need to change RPC: {err}')
                sleeping(5)

    def sent_tx(self, chain_name: str, tx, tx_label: str, tx_raw=False, value=0, increasing_gwei: float = 0):
        try:
            web3 = self.get_web3(chain_name=chain_name)
            if not tx_raw:
                tx_completed = tx.build_transaction({
                    'from': self.address,
                    'chainId': web3.eth.chain_id,
                    'nonce': web3.eth.get_transaction_count(self.address),
                    'value': value,
                    **self.get_gas(chain_name=chain_name, increasing_gwei=increasing_gwei),
                })
            else:
                tx_completed = {
                    **tx,
                    **self.get_gas(chain_name=chain_name, increasing_gwei=increasing_gwei),
                    "gas": web3.eth.estimate_gas(tx),
                }

            signed_tx = web3.eth.account.sign_transaction(tx_completed, self.privatekey)
            raw_tx_hash = web3.eth.send_raw_transaction(signed_tx.rawTransaction)
            tx_hash = web3.to_hex(raw_tx_hash)
            tx_link = f'{config.CHAINS_DATA[chain_name]["explorer"]}{tx_hash}'
            logger.debug(f'[•] Web3 | {tx_label} tx sent: {tx_link}')

            status = self.wait_for_tx(chain_name=chain_name, tx_hash=tx_hash)
            if status == 1:
                logger.info(f'[+] Web3 | {tx_label} tx confirmed\n')
                self.db.append_report(privatekey=self.encoded_pk, text=tx_label, success=True)
                return tx_hash
            else:
                self.db.append_report(privatekey=self.encoded_pk, text=f'{tx_label} | tx is failed | <a href="{tx_link}">link 👈</a>', success=False)
                raise ValueError(f'tx failed: {tx_link}')

        except Exception as err:
            if 'already known' in str(err):
                try: raw_tx_hash
                except: raw_tx_hash = ''
                logger.warning(f'[-] Web3 | {tx_label} | Couldnt get tx hash, thinking tx is success ({raw_tx_hash})')
                sleeping(15)
                return tx_hash
            elif "replacement transaction underpriced" in str(err) or "not in the chain after" in str(err):
                logger.warning(f'[-] Web3 | {tx_label} | couldnt send tx, increasing gwei')
                return self.sent_tx(chain_name=chain_name, tx=tx, tx_label=tx_label, tx_raw=tx_raw, value=value, increasing_gwei=increasing_gwei+0.05)

            try: encoded_tx = f'\nencoded tx: {tx_completed._encode_transaction_data()}'
            except: encoded_tx = ''
            raise ValueError(f'tx failed error: {err}{encoded_tx}')

    def get_balance(self, chain_name: str, token_name=None, token_address=None, human=False, tokenId=None, wallet=None):
        web3 = self.get_web3(chain_name=chain_name)
        wallet = web3.to_checksum_address(wallet) if wallet else self.address
        if token_name not in [None, "NATIVE"]:
            token_address = config.TOKEN_ADDRESSES[chain_name][token_name]
        if token_address:
            contract = web3.eth.contract(
                address=web3.to_checksum_address(token_address),
                abi='[{"inputs":[{"internalType":"address","name":"account","type":"address"}],"name":"balanceOf","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"spender","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"approve","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"internalType":"address","name":"owner","type":"address"},{"internalType":"address","name":"spender","type":"address"}],"name":"allowance","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"decimals","outputs":[{"internalType":"uint8","name":"","type":"uint8"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"","type":"address"},{"internalType":"uint256","name":"","type":"uint256"}],"name":"balanceOf","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"}]'
            )

        while True:
            try:
                if token_address:
                    if tokenId is not None:
                        if type(tokenId) != list:
                            params = [wallet, tokenId]
                        else:
                            param = tokenId[0]
                            if param is None:
                                params = [wallet]
                            else:
                                params = [wallet, param]
                    else:
                        params = [wallet]
                    balance = contract.functions.balanceOf(*params).call()
                else: balance = web3.eth.get_balance(wallet)

                if not human: return balance

                decimals = contract.functions.decimals().call() if token_address else 18
                return balance / 10 ** decimals

            except ContractLogicError:
                if type(tokenId) == list and len(tokenId) != 0:
                    tokenId.pop(0)

                elif tokenId is not None:
                    tokenId = None
                    continue

                if (
                        type(tokenId) == list and len(tokenId) == 0
                        or
                        type(tokenId) is not list
                ):
                    raise

            except BadFunctionCallOutput:
                logger.warning(f'[-] Web3 | Bad address to get balance: {token_address}')
                return None

            except Exception as err:
                logger.warning(f'[•] Web3 | Get {token_address} balance error ({tokenId}): {err}')
                sleep(5)

    def wait_balance(self,
                     chain_name: str,
                     needed_balance: Union[int, float],
                     only_more: bool = False,
                     token_name: Optional[str] = False,
                     token_address: Optional[str] = False,
                     human: bool = True,
                     timeout: int = 0,
                     wallet: str = None,
    ):
        " needed_balance: human digit "
        web3 = self.get_web3(chain_name=chain_name)
        wallet = web3.to_checksum_address(wallet) if wallet else self.address

        if token_name not in [None, "NATIVE"]:
            token_address = config.TOKEN_ADDRESSES[chain_name][token_name]

        if token_address:
            contract = self.get_web3(chain_name=chain_name).eth.contract(
                address=Web3().to_checksum_address(token_address),
                abi='[{"inputs":[{"internalType":"address","name":"account","type":"address"}],"name":"balanceOf","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"spender","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"approve","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"internalType":"address","name":"owner","type":"address"},{"internalType":"address","name":"spender","type":"address"}],"name":"allowance","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"decimals","outputs":[{"internalType":"uint8","name":"","type":"uint8"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"name","outputs":[{"internalType":"string","name":"","type":"string"}],"stateMutability":"view","type":"function"}]'
            )
            token_name = contract.functions.name().call()

        else:
            token_name = 'ETH'

        if only_more: logger.debug(f'[•] Web3 | Waiting for balance more than {round(needed_balance, 6)} {token_name} in {chain_name.upper()}')
        else: logger.debug(f'[•] Web3 | Waiting for {round(needed_balance, 6)} {token_name} balance in {chain_name.upper()}')
        start_time = time()

        while True:
            try:
                new_balance = self.get_balance(chain_name=chain_name, human=human, token_address=token_address, wallet=wallet)

                if only_more: status = new_balance > needed_balance
                else: status = new_balance >= needed_balance
                if status:
                    logger.debug(f'[•] Web3 | New balance: {round(new_balance, 6)} {token_name}\n')
                    return new_balance
                if timeout and time() - start_time > timeout:
                    logger.error(f'[-] Web3 | No token found in {timeout} seconds')
                    return 0
                sleep(3)
            except Exception as err:
                logger.warning(f'[•] Web3 | Wait balance error: {err}')
                sleep(10)


    def get_allowance(self, chain_name: str, token_name: str, spender: str, owner: str = None):
        if not owner:
            owner = self.address

        contract = self.get_web3(chain_name=chain_name).eth.contract(
            address=Web3().to_checksum_address(config.TOKEN_ADDRESSES[chain_name][token_name]),
            abi='[{"inputs":[{"internalType":"address","name":"owner","type":"address"},{"internalType":"address","name":"spender","type":"address"}],"name":"allowance","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"}]'
        )
        return contract.functions.allowance(owner, spender).call()


    def okx_withdraw(self, chain: str, token: str, amount: float = None, multiplier=0.6, retry=0):

        def okx_data(api_key, secret_key, passphras, request_path="/api/v5/account/balance?ccy=ETH", body='', meth="GET"):
            base_url = "https://www.okex.com"
            dt_now = datetime.now(timezone.utc)
            ms = str(dt_now.microsecond).zfill(6)[:3]
            timestamp = f"{dt_now:%Y-%m-%dT%H:%M:%S}.{ms}Z"
            mac = hmac.new(
                bytes(secret_key, encoding="utf-8"),
                bytes(timestamp + meth.upper() + request_path + body, encoding="utf-8"),
                digestmod="sha256",
            )
            signature = base64.b64encode(mac.digest()).decode("utf-8")

            headers = {
                "Content-Type": "application/json",
                "OK-ACCESS-KEY": api_key,
                "OK-ACCESS-SIGN": signature,
                "OK-ACCESS-TIMESTAMP": timestamp,
                "OK-ACCESS-PASSPHRASE": passphras,
                'x-simulated-trading': '0'
            }
            return base_url, request_path, headers

        SYMBOL = config.OKX_CHAINS[chain]["tokens_name"][token]
        CHAIN = config.OKX_CHAINS[chain]["chain_name"]
        if token == "USDC.e":
            CHAIN += " (Bridged)"

        self.wait_for_gwei()

        if amount:
            amount_from = amount
            amount_to = amount
        else:
            setting_token = token if token == "NATIVE" else "STABLE"
            amount_from, amount_to = settings.WITHDRAW_SETTINGS["AMOUNTS"][setting_token]
        wallet = self.address
        SUB_ACC = True

        old_balance = self.get_balance(chain_name=chain, human=True, token_name=token)

        api_key = settings.OKX_API_KEY
        secret_key = settings.OKX_API_SECRET
        passphras = settings.OKX_API_PASSWORD

        # take FEE for withdraw
        _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/currencies?ccy={SYMBOL}", meth="GET")
        response = get(f"https://www.okx.cab/api/v5/asset/currencies?ccy={SYMBOL}", timeout=10, headers=headers)

        if not response.json().get('data'): raise Exception(f'Bad OKX API keys: {response.json()}')
        raw_fee = None
        for lst in response.json()['data']:
            if lst['chain'] == f'{SYMBOL}-{CHAIN}':
                raw_fee = float(lst['minFee'])

        if raw_fee is None:
            raise Exception(f'no chain {CHAIN} with symbol {SYMBOL}')

        try:
            while True:
                if SUB_ACC == True:
                    _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/users/subaccount/list", meth="GET")
                    list_sub = get("https://www.okx.cab/api/v5/users/subaccount/list", timeout=10, headers=headers)
                    list_sub = list_sub.json()

                    for sub_data in list_sub['data']:
                        while True:
                            name_sub = sub_data['subAcct']

                            _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/subaccount/balances?subAcct={name_sub}&ccy={SYMBOL}", meth="GET")
                            sub_balance = get(f"https://www.okx.cab/api/v5/asset/subaccount/balances?subAcct={name_sub}&ccy={SYMBOL}", timeout=10, headers=headers)
                            sub_balance = sub_balance.json()
                            if sub_balance.get('msg') == f'Sub-account {name_sub} doesn\'t exist':
                                logger.warning(f'[-] OKX | Error: {sub_balance["msg"]}')
                                continue
                            sub_balance = sub_balance['data'][0]['bal']

                            logger.info(f'[•] OKX | {name_sub} | {sub_balance} {SYMBOL}')

                            if float(sub_balance) > 0:
                                body = {"ccy": f"{SYMBOL}", "amt": str(sub_balance), "from": 6, "to": 6, "type": "2", "subAcct": name_sub}
                                _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/transfer", body=str(body), meth="POST")
                                a = post("https://www.okx.cab/api/v5/asset/transfer", data=str(body), timeout=10, headers=headers)
                            break

                try:
                    _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/account/balance?ccy={SYMBOL}")
                    balance = get(f'https://www.okx.cab/api/v5/account/balance?ccy={SYMBOL}', timeout=10, headers=headers)
                    balance = balance.json()
                    balance = balance["data"][0]["details"][0]["cashBal"]

                    if balance != 0:
                        body = {"ccy": f"{SYMBOL}", "amt": float(balance), "from": 18, "to": 6, "type": "0", "subAcct": "", "clientId": "", "loanTrans": "", "omitPosRisk": ""}
                        _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/transfer", body=str(body), meth="POST")
                        a = post("https://www.okx.cab/api/v5/asset/transfer", data=str(body), timeout=10, headers=headers)
                except Exception as ex:
                    pass

                # CHECK MAIN BALANCE
                _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/balances?ccy={SYMBOL}", meth="GET")
                main_balance = get(f'https://www.okx.cab/api/v5/asset/balances?ccy={SYMBOL}', timeout=10, headers=headers)
                main_balance = main_balance.json()
                main_balance = float(main_balance["data"][0]['availBal'])
                logger.info(f'[•] OKX | Total balance: {main_balance} {SYMBOL}')

                if amount_from > main_balance:
                    logger.warning(f'[•] OKX | Not enough balance ({main_balance} < {amount_from}), waiting 10 secs...')
                    sleep(10)
                    continue

                if amount_to > main_balance:
                    logger.warning(f'[•] OKX | You want to withdraw MAX {amount_to} but have only {round(main_balance, 7)}')
                    amount_to = round(main_balance, 7)

                break

            AMOUNT = round(uniform(amount_from, amount_to), randint(4, 7))
            while True:
                body = {"ccy": SYMBOL, "amt": AMOUNT, "fee": round(raw_fee * multiplier, 6), "dest": "4", "chain": f"{SYMBOL}-{CHAIN}", "toAddr": wallet}
                _, _, headers = okx_data(api_key, secret_key, passphras, request_path=f"/api/v5/asset/withdrawal", meth="POST", body=str(body))
                a = post("https://www.okx.cab/api/v5/asset/withdrawal", data=str(body), timeout=10, headers=headers)
                result = a.json()

                if result['code'] == '0':
                    logger.success(f"[+] OKX | Success withdraw {AMOUNT} {SYMBOL} in {CHAIN}")
                    self.db.append_report(privatekey=self.encoded_pk, text=f"OKX withdraw {AMOUNT} {SYMBOL} in {CHAIN}",
                                          success=True)
                    new_balance = self.wait_balance(chain_name=chain, needed_balance=old_balance, only_more=True, token_name=token)
                    return chain, new_balance - old_balance
                else:
                    if 'Withdrawal fee is lower than the lower limit' in result['msg'] and multiplier < 1:
                        # logger.warning(f"[-] OKX | Withdraw failed to {wallet} | error : {result['msg']} | New fee multiplier {round((multiplier + 0.05) * 100)}%")
                        multiplier += 0.05
                    else:
                        raise ValueError(result['msg'])

        except Exception as error:
            if retry < settings.RETRY:
                if 'Insufficient balance' in str(error):
                    logger.warning(f"[-] OKX | Withdraw failed to {chain} | error : {error}")
                    sleep(10)
                    return self.okx_withdraw(chain=chain, token=token, amount=amount, multiplier=multiplier, retry=retry)
                else:
                    logger.error(f"[-] OKX | Withdraw failed to {chain} | error : {error}")
                    sleep(10)
                    return self.okx_withdraw(chain=chain, token=token, amount=amount, multiplier=multiplier, retry=retry + 1)

            else:
                self.db.append_report(privatekey=self.encoded_pk, text=f'OKX withdraw error: {error}', success=False)
                raise Exception(f'OKX withdraw error: {error}')

    def bybit_withdraw(self, chain: str, token: str, withdraw_range: list | None, retry=0):
        try:
            self.wait_for_gwei()
            old_balance = self.get_balance(chain_name=chain, human=True, token_name=token)

            if withdraw_range:
                min_withdraw, max_withdraw = withdraw_range
            else:
                setting_token = token if token == "NATIVE" else "STABLE"
                min_withdraw, max_withdraw = settings.WITHDRAW_SETTINGS["AMOUNTS"][setting_token]

            CHAIN = config.BYBIT_CHAINS[chain]["chain_name"]
            SYMBOL = config.BYBIT_CHAINS[chain]["tokens_name"].get(token)
            if SYMBOL is None:
                raise Exception(f'Bybit has no token "{token}"')

            account_bybit = bybit({
                'apiKey': settings.BYBIT_KEY,
                'secret': settings.BYBIT_SECRET,
                'enableRateLimit': True,
            })

            try:
                old_coins_balances = account_bybit.privateGetAssetV3PrivateTransferAccountCoinsBalanceQuery({'accountType': 'UNIFIED', 'coin': SYMBOL})['result']['balance']
                old_trading_eth_balance = float(old_coins_balances[0]['transferBalance'])
            except Exception as err:
                if 'Too many visits.' in str(err):
                    logger.warning(f'[•] Bybit | API Rate Limit (fetch old {SYMBOL} balance)')
                    sleeping(60)
                    return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                else:
                    logger.error(f'[-] Bybit | Couldnt get {SYMBOL} UNIFIED balance: {err}')
                    raise Exception(str(err))

            if old_trading_eth_balance:
                try:
                    r = account_bybit.transfer(code=SYMBOL, amount=old_trading_eth_balance, fromAccount='UNIFIED', toAccount='FUND')
                except Exception as err:
                    if 'Too many visits.' in str(err):
                        logger.warning(f'[•] Bybit | API Rate Limit (transfer)')
                        sleeping(60)
                        return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                    else: raise Exception(str(err))

                if r.get('status') == 'ok':
                    logger.info(f'[+] Bybit | Transfered {old_trading_eth_balance} {SYMBOL} from SPOT to FUND')
                else:
                    logger.warning(f'[-] Bybit | Couldnt transfer {old_trading_eth_balance} {SYMBOL} from SPOT to FUND: {r}')

            try:
                coins_balances = account_bybit.privateGetAssetV3PrivateTransferAccountCoinsBalanceQuery({'accountType': 'FUND', 'coin': SYMBOL})['result']['balance']
                fund_eth_balance = float(coins_balances[0]['transferBalance'])
            except Exception as err:
                if 'Too many visits.' in str(err):
                    logger.warning(f'[•] Bybit | API Rate Limit (get coins balance)')
                    sleeping(60)
                    return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                else:
                    logger.error(f'[-] Bybit | Couldnt get {SYMBOL} FUND balance')
                    raise Exception(str(err))

            if fund_eth_balance > min_withdraw and fund_eth_balance < max_withdraw:
                logger.info(f'[•] Bybit | Balance less than `{max_withdraw}`. Now this value is {fund_eth_balance}')
                max_withdraw = fund_eth_balance
            elif fund_eth_balance < min_withdraw:
                logger.warning(f'[-] Bybit | No funds to withdraw. Balance: {fund_eth_balance} but need at least {min_withdraw}')
                sleeping(10)
                return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)

            to_withdraw = round(uniform(min_withdraw, max_withdraw), 5)

            try:
                result = account_bybit.withdraw(code=SYMBOL, amount=to_withdraw, address=self.address, params={'chain': CHAIN, 'timestamp': int(time() * 1000), 'accountType': 'FUND'})
            except Exception as err:
                if 'Withdraw address chain or destination tag are not equal' in str(err):
                    try:
                        sleep(15)
                        result = account_bybit.withdraw(code=SYMBOL, amount=to_withdraw, address=self.address.lower(), params={'chain': CHAIN, 'timestamp': int(time() * 1000), 'accountType': 'FUND'})
                    except Exception as err:
                        if 'Too many visits.' in str(err):
                            logger.warning(f'[•] Bybit | API Rate Limit (withdraw x2)')
                            sleeping(60)
                            return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                        else:
                            raise Exception(str(err))
                elif 'Too many visits.' in str(err):
                    logger.warning(f'[•] Bybit | API Rate Limit (withdraw)')
                    sleeping(60)
                    return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                else:
                    raise Exception(str(err))

            if result.get('id'):
                logger.success(f'[+] Bybit | Success withdraw {to_withdraw} {SYMBOL} to {self.address}')
                self.db.append_report(privatekey=self.encoded_pk, text=f'Bybit withdraw {to_withdraw} {SYMBOL} in {chain.title()}', success=True)

                new_balance = self.wait_balance(chain_name=chain, needed_balance=old_balance, only_more=True, token_name=token)
                return chain, round(new_balance - old_balance, 6)

        except Exception as err:
            logger.error(f'[-] Bybit | Withdraw error to {self.address}: {err}')

            if retry < settings.RETRY:
                sleeping(10)
                if 'Withdrawal amount is greater than your available balance' in str(err) or 'Please wait at least 10 seconds between withdrawals' in str(err):
                    return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry)
                return self.bybit_withdraw(chain=chain, token=token, withdraw_range=withdraw_range, retry=retry+1)
            else:
                raise ValueError(f'Bybit withdraw error to {self.address}: {err}')

    def bitget_withdraw(self, chain: str, token: str, amount: float = None, lowercase: bool = False, retry: int = 0):
        if amount:
            AMOUNT = amount
        else:
            setting_token = token if token == "NATIVE" else "STABLE"
            AMOUNT = round(uniform(*settings.WITHDRAW_SETTINGS["AMOUNTS"][setting_token]), randint(4, 7))

        SYMBOL = config.BITGET_CHAINS[chain]["tokens_name"][token]
        NETWORK = config.BITGET_CHAINS[chain]["chain_name"]
        if token == "USDC": NETWORK = NETWORK.upper()

        old_balance = self.get_balance(chain_name=chain, human=True, token_name=token)
        account_bitget = bitget({
            'apiKey': settings.BITGET_KEY,
            'secret': settings.BITGET_SECRET,
            'password': settings.BITGET_PASSWORD,
            'enableRateLimit': True,
            'options': {'defaultType': 'spot'}
        })

        if lowercase: address = self.address.lower()
        else: address = self.address

        main_user_id = None
        subaccs_balances = account_bitget.private_spot_get_v2_spot_account_subaccount_assets()["data"]
        for subacc in subaccs_balances:
            for token_info in subacc["assetsList"]:
                if token_info["coin"] == SYMBOL and float(token_info["available"]) > 0:
                    if main_user_id is None:
                        main_user_id = account_bitget.private_spot_get_v2_spot_account_info()["data"]["userId"]

                    r = account_bitget.private_spot_post_v2_spot_wallet_subaccount_transfer({
                        "fromType": "spot",
                        "toType": "spot",
                        "amount": float(token_info["available"]),
                        "coin": SYMBOL,
                        "fromUserId": subacc["userId"],
                        "toUserId": main_user_id,
                    })
                    if r.get("msg") == "success":
                        logger.info(f"[+] Bitget | Transfer {round(float(token_info['available']), 1)} {SYMBOL} from {subacc['userId']} Subaccount to Main")
                    else:
                        logger.error(f"[+] Bitget | Failed to transfer {round(token_info['available'])} {SYMBOL} from Subaccount to Main. Reason:\n{r}")

        try:
            account_bitget.withdraw(
                code=SYMBOL,
                amount=AMOUNT,
                address=address,
                params={"chain": NETWORK}
            )
            logger.success(f"[+] Bitget | Success withdraw {AMOUNT} {SYMBOL} in {chain.title()}")
            self.db.append_report(privatekey=self.encoded_pk, text=f'Bitget Withdraw {AMOUNT} {SYMBOL} in {chain.title()}', success=True)
            new_balance = self.wait_balance(chain_name=chain, needed_balance=old_balance, only_more=True, token_name=token)
            return chain, new_balance-old_balance

        except Exception as error:
            if retry < settings.RETRY:
                if 'Withdraw address is not in addressBook' in str(error): return self.bitget_withdraw(chain=chain, token=token, amount=amount, lowercase=True, retry=retry+1)

                logger.error(f'[-] Bitget | Withdraw to {chain.title()} error: {error}')
                sleeping(10)
                if 'Insufficient balance' in str(error): return self.bitget_withdraw(chain=chain, token=token, amount=amount, lowercase=lowercase, retry=retry)
                else: return self.bitget_withdraw(chain=chain, token=token, amount=amount, lowercase=lowercase, retry=retry+1)

            else:
                self.db.append_report(privatekey=self.encoded_pk, text=f'Bitget Withdraw {AMOUNT} {SYMBOL}: {error}', success=False)
                raise ValueError(f'Bitget withdraw error: {error}')

    def binance_withdraw(self, chain: str, token: str, amount: float = None, retry=0):
        old_balance = self.get_balance(chain_name=chain, human=True, token_name=token)

        if amount:
            AMOUNT = amount
        else:
            setting_token = token if token == "NATIVE" else "STABLE"
            AMOUNT = round(uniform(*settings.WITHDRAW_SETTINGS["AMOUNTS"][setting_token]), randint(4, 6))

        SYMBOL = config.BINANCE_CHAINS[chain]["tokens_name"][token]
        NETWORK = config.BINANCE_CHAINS[chain]["chain_name"]

        account_binance = binance({
            'apiKey': settings.BINANCE_KEY,
            'secret': settings.BINANCE_SECRET,
            'enableRateLimit': True,
            'options': {
                'defaultType': 'spot'
            }
        })

        try:
            account_binance.withdraw(
                code=SYMBOL,
                amount=AMOUNT,
                address=self.address,
                params={
                    "network": NETWORK
                }
            )
            logger.success(f"[+] Binance | Success withdraw {AMOUNT} {SYMBOL} in {chain.title()}")
            self.db.append_report(privatekey=self.encoded_pk, text=f'Binance Withdraw {AMOUNT} {SYMBOL} in {chain.title()}', success=True)
            new_balance = self.wait_balance(chain_name=chain, needed_balance=old_balance, only_more=True, token_name=token)
            return chain, new_balance-old_balance

        except Exception as error:
            if retry < settings.RETRY:
                logger.error(f'[-] Binance | Withdraw to {chain.title()} error: {error}')
                sleeping(10)
                return self.binance_withdraw(chain=chain, token=token, amount=amount, retry=retry + 1)

            else:
                self.db.append_report(privatekey=self.encoded_pk, text=f'Binance Withdraw {AMOUNT} {SYMBOL}: {error}', success=False)
                raise ValueError(f'Binance withdraw error: {error}')

    def withdraw_funds(self, **kwargs):
        cex_list = {
            'bybit': self.bybit_withdraw,
            'okx': self.okx_withdraw,
            'bitget': self.bitget_withdraw,
            'binance': self.binance_withdraw,
        }
        if kwargs.get("token") is None:
            kwargs["token"] = "NATIVE"

        return cex_list[settings.WITHDRAW_SETTINGS["EXCHANGE"].lower()](**kwargs)

    def sign_message(
            self,
            text: [str, Any] = None,
            typed_data: [dict, Any] = None,
            hash: bool = False
    ):
        if text:
            message = encode_defunct(text=text)
        elif typed_data:
            message = encode_typed_data(full_message=typed_data)
            if hash:
                message = encode_defunct(hexstr=_hash_eip191_message(message).hex())

        signed_message = self.account.sign_message(message)
        signature = signed_message.signature.hex()
        if not signature.startswith('0x'): signature = '0x' + signature
        return signature

    @retry(source="Web3", module_str="Send Token", exceptions=Exception)
    def send_token(
            self,
            chain_name: str,
            token_name: str,
            proxy_wallet: str = None,
            amount: float = None,
    ):
        web3 = self.get_web3(chain_name=chain_name)
        token_contract = web3.eth.contract(
            address=config.TOKEN_ADDRESSES[chain_name][token_name],
            abi='[{"inputs":[],"name":"decimals","outputs":[{"internalType":"uint8","name":"","type":"uint8"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"recipient","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"transfer","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"}]'
        )

        if amount and proxy_wallet:  # means send to polymarket
            recipient = proxy_wallet
            recipient_text = "Polymarket"

        else: # means send to exchange
            balance = self.get_balance(chain_name=chain_name, token_name=token_name, human=True)
            amount = balance - uniform(*settings.WITHDRAW_USDC_SETTINGS["keep_values"])

            recipient = self.recipient
            recipient_text = self.recipient

        if amount <= 0:
            logger.error(f"[-] Web3 | No balance to send to {recipient_text}")
            return

        usdc_decimals = token_contract.functions.decimals().call()
        raw_value = int(amount * 10 ** usdc_decimals)
        rounded = randint(2, 4)
        value = int(raw_value // 10 ** rounded * 10 ** rounded)
        amount = value / 10 ** usdc_decimals

        tx = token_contract.functions.transfer(recipient, value)
        self.sent_tx(chain_name=chain_name, tx=tx, tx_label=f"deposit {amount} {token_name} to {recipient_text}")
