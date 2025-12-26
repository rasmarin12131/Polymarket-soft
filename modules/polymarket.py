from random import choice, random, randint, uniform
from datetime import datetime, timedelta
from base64 import b64encode
from eth_abi import encode
from json import dumps
from math import ceil
from time import time

import settings
from modules.excel import Excel
from modules.wallet import Wallet
from modules.multicall import MultiCall
from modules.retry import retry, CustomError
from modules.utils import (
    logger,
    make_border,
    round_down,
    round_up,
    round_normal,
    decimal_places,
    sleeping
)
from modules.config import (
    POLYMARKET_ADDRESSES,
    ROUNDING_CONFIG,
    TOKEN_ADDRESSES,
    CHAINS_DATA,
    BUY_SELL,
)


class Polymarket(Wallet):
    auth_params: dict = {
        'types': {'ClobAuth': [{'name': 'address', 'type': 'address'}, {'name': 'timestamp', 'type': 'string'}, {'name': 'nonce', 'type': 'uint256'}, {'name': 'message', 'type': 'string'}], 'EIP712Domain': [{'name': 'name', 'type': 'string'}, {'name': 'version', 'type': 'string'}, {'name': 'chainId', 'type': 'uint256'}]},
        'domain': {'name': 'ClobAuthDomain', 'version': '1', 'chainId': '137'},
        'primaryType': 'ClobAuth',
    }
    safe_params: dict = {
        "types": {'SafeTx': [{'name': 'to', 'type': 'address'}, {'name': 'value', 'type': 'uint256'}, {'name': 'data', 'type': 'bytes'}, {'name': 'operation', 'type': 'uint8'}, {'name': 'safeTxGas', 'type': 'uint256'}, {'name': 'baseGas', 'type': 'uint256'}, {'name': 'gasPrice', 'type': 'uint256'}, {'name': 'gasToken', 'type': 'address'}, {'name': 'refundReceiver', 'type': 'address'}, {'name': 'nonce', 'type': 'uint256'}]},
        "message": {"value": '0', "operation": "1", "safeTxGas": '0', "baseGas": '0', "gasPrice": '0', "gasToken": '0x0000000000000000000000000000000000000000', "refundReceiver": '0x0000000000000000000000000000000000000000'}
    }
    create_safe_params: dict = {
        "types": {"CreateProxy": [{"name": "paymentToken", "type": "address"}, {"name": "payment", "type": "uint256"}, {"name": "paymentReceiver", "type": "address"}], "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}]}, "domain": {"name": "Polymarket Contract Proxy Factory", "chainId": "137", "verifyingContract": "0xaacfeea03eb1561c4e67d661e40682bd20e3541b"},
        "primaryType": "CreateProxy",
        "message": {"paymentToken": "0x0000000000000000000000000000000000000000", "payment": "0", "paymentReceiver": "0x0000000000000000000000000000000000000000"}
    }
    bid_params: dict = {
        "primaryType": "Order",
        "types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"}, {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}], "Order": [{"name": "salt", "type": "uint256"}, {"name": "maker", "type": "address"}, {"name": "signer", "type": "address"}, {"name": "taker", "type": "address"}, {"name": "tokenId", "type": "uint256"}, {"name": "makerAmount", "type": "uint256"}, {"name": "takerAmount", "type": "uint256"}, {"name": "expiration", "type": "uint256"}, {"name": "nonce", "type": "uint256"}, {"name": "feeRateBps", "type": "uint256"}, {"name": "side", "type": "uint8"}, {"name": "signatureType", "type": "uint8"}]},
        "domain": {"name": "Polymarket CTF Exchange", "version": "1", "chainId": 137},
        "message": {"taker": "0x0000000000000000000000000000000000000000", "expiration": "0", "signatureType": 2, "nonce": "0", "feeRateBps": "0"}
    }

    def __init__(self, wallet: Wallet):
        super().__init__(privatekey=wallet.privatekey, encoded_pk=wallet.encoded_pk, recipient=wallet.recipient, db=wallet.db, browser=wallet.browser)

        self.from_chain = "polygon"
        self.web3 = self.get_web3(chain_name=self.from_chain)

        self.safe_contract = self.web3.eth.contract(
            address="0xA238CBeb142c10Ef7Ad8442C6D1f9E89e07e7761",
            abi='[{"inputs":[],"stateMutability":"nonpayable","type":"constructor"},{"inputs":[{"internalType":"bytes","name":"transactions","type":"bytes"}],"name":"multiSend","outputs":[],"stateMutability":"payable","type":"function"}]'
        )
        self.proxy_contract = self.web3.eth.contract(
            address="0xaacFeEa03eb1561C4e67d661e40682Bd20E3541b",
            abi='[{"inputs":[{"internalType":"address","name":"user","type":"address"}],"name":"computeProxyAddress","outputs":[{"internalType":"address","name":"","type":"address"}],"stateMutability":"view","type":"function"}]'
        )
        self.pool_contract = self.web3.eth.contract(
            address=TOKEN_ADDRESSES["polygon"]["USDC-USDC.e"],
            abi='[{"inputs":[],"name":"fee","outputs":[{"internalType":"uint24","name":"","type":"uint24"}],"stateMutability":"view","type":"function"}]'
        )
        self.quote_contract = self.web3.eth.contract(
            address="0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
            abi='[{"inputs":[{"internalType":"address","name":"tokenIn","type":"address"},{"internalType":"address","name":"tokenOut","type":"address"},{"internalType":"uint24","name":"fee","type":"uint24"},{"internalType":"uint256","name":"amountIn","type":"uint256"},{"internalType":"uint160","name":"sqrtPriceLimitX96","type":"uint160"}],"name":"quoteExactInputSingle","outputs":[{"internalType":"uint256","name":"amountOut","type":"uint256"}],"stateMutability":"nonpayable","type":"function"}]'
        )
        self.claim_contract = self.web3.eth.contract(
            abi='[{"inputs":[{"internalType":"bytes32","name":"_conditionId","type":"bytes32"},{"internalType":"uint256[]","name":"_amounts","type":"uint256[]"}],"name":"redeemPositions","outputs":[],"stateMutability":"nonpayable","type":"function"},{"constant":false,"inputs":[{"name":"collateralToken","type":"address"},{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"indexSets","type":"uint256[]"}],"name":"redeemPositions","outputs":[],"payable":false,"stateMutability":"nonpayable","type":"function"}]'
        )
        self.dumb_contract = self.web3.eth.contract(
            abi='[{"constant":false,"inputs":[{"name":"operator","type":"address"},{"name":"approved","type":"bool"}],"name":"setApprovalForAll","outputs":[],"payable":false,"stateMutability":"nonpayable","type":"function"},{"inputs":[{"internalType":"address","name":"spender","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"approve","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"internalType":"address","name":"recipient","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"transfer","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"components":[{"internalType":"address","name":"tokenIn","type":"address"},{"internalType":"address","name":"tokenOut","type":"address"},{"internalType":"uint24","name":"fee","type":"uint24"},{"internalType":"address","name":"recipient","type":"address"},{"internalType":"uint256","name":"deadline","type":"uint256"},{"internalType":"uint256","name":"amountIn","type":"uint256"},{"internalType":"uint256","name":"amountOutMinimum","type":"uint256"},{"internalType":"uint160","name":"sqrtPriceLimitX96","type":"uint160"}],"internalType":"structISwapRouter.ExactInputSingleParams","name":"params","type":"tuple"}],"name":"exactInputSingle","outputs":[{"internalType":"uint256","name":"amountOut","type":"uint256"}],"stateMutability":"payable","type":"function"}]'
        )
        self.account_info = {}
        self.logged = False

        self.auth()
        self.proxy_wallet = self.proxy_contract.functions.computeProxyAddress(self.address).call()


    def mode_handler(self, current_mode: str, **kwargs):
        if not self.logged:
            self.account_info = self.browser.get_account_info(proxy_wallet=self.proxy_wallet, mode=current_mode)
            if self.account_info['profiles'][0]['isCloseOnly']:
                if current_mode == "sell_positions":
                    logger.error(f'[-] Polymarket | Account in "Only Close" mode (banned)')
                    self.db.append_report(
                        privatekey=self.encoded_pk,
                        text=f'account in "only close" mode (banned)',
                        success=False
                    )
                elif current_mode == "parse":
                    logger.error(f'[-] Polymarket | Account in "Only Close" mode (banned)! You should run "Sell All" mode!')
                    self.db.append_report(
                        privatekey=self.encoded_pk,
                        text=f'account in "only close" mode (banned)',
                        success=False
                    )
                else:
                    self.db.remove_account(encoded_pk=self.encoded_pk)
                    raise Exception(f'account in "Only Close" mode (banned)! Removing account from database')

            self.enable_trading()

            if current_mode != "parse":
                self.create_safe()
                self.send_safe_tx("approve tokens")

                if current_mode == "automode_volume" or (
                        current_mode in "open_position" and
                        settings.BID_SETTINGS["WITH_DEPOSIT"]
                ) or (
                        current_mode == "bets_for_claim" and
                        settings.BID_SETTINGS["WITH_DEPOSIT"]
                ):
                    self.deposit()

            self.logged = True

        return {
            "parse": self.parse,
            "open_position": self.open_position,
            "sell_positions": self.sell_positions,
            "claim": self.claim_all,
            "automode_volume": self.volume,
            "bets_for_claim": self.bets_for_claim,
        }[current_mode](**kwargs)


    @retry(source="Polymarket", module_str="Auth", exceptions=Exception)
    def auth(self):
        nonce = self.browser.get_poly_nonce()

        current_ts = datetime.now()
        issued = current_ts.strftime('%Y-%m-%dT%H:%m:%S.%f')[:-3] + "Z"
        exp = (current_ts + timedelta(days=7)).strftime('%Y-%m-%dT%H:%m:%S.%f')[:-3] + "Z"

        sign_text = f"""polymarket.com wants you to sign in with your Ethereum account:
{self.address}

Welcome to Polymarket! Sign to connect.

URI: https://polymarket.com
Version: 1
Chain ID: 137
Nonce: {nonce}
Issued At: {issued}
Expiration Time: {exp}"""
        raw_auth = {
            "address": self.address,
            "chainId": 137,
            "nonce": nonce,
            "domain": "polymarket.com",
            "issuedAt": issued,
            "expirationTime": exp,
            "uri": "https://polymarket.com",
            "statement": "Welcome to Polymarket! Sign to connect.",
            "version": "1"
        }

        signature = self.sign_message(text=sign_text)
        encoded_auth = b64encode(
            (
                dumps(raw_auth).replace(", ", ",").replace(": ", ":") + f":::{signature}"
            ).encode()
        ).decode()
        self.browser.poly_authenticate(auth_token=encoded_auth)


    @retry(source="Polymarket", module_str="Enable Trading", exceptions=Exception)
    def enable_trading(self):
        ts = str(int(time()))
        typed_data = {
            **self.auth_params,
            'message': {
                'address': self.address,
                'timestamp': ts,
                'nonce': '0',
                'message': 'This message attests that I control the given wallet'
            }
        }
        signature = self.sign_message(typed_data=typed_data)
        self.browser.poly_create_api(signature=signature, ts=ts)
        self.browser.poly_get_api(signature=signature, ts=ts)


    @retry(source="Polymarket", module_str="Create Safe", exceptions=Exception)
    def create_safe(self):
        if self.web3.eth.get_code(self.proxy_wallet).hex() not in ["0x", ""]: return True

        signature = self.sign_message(typed_data=self.create_safe_params)
        payload = {
            "from": self.address,
            "to": self.proxy_contract.address,
            "proxyWallet": self.proxy_wallet,
            "data": "0x",
            "signature": signature,
            "signatureParams": self.create_safe_params["message"],
            "type": "SAFE-CREATE",
        }
        if not self.browser.submit_tx(payload=payload, action="create safe"):
            raise Exception(f'transaction failed')


    @retry(source="Polymarket", module_str="Send Safe TX (Approve/Withdraw/Claim)", exceptions=Exception)
    def send_safe_tx(self, action: str, **kwargs):
        mutli_tx_func = {
            "approve tokens": self.generate_txes_approve,
            "withdraw USDC": self.generate_txes_withdraw,
            "claim": self.generate_claim_tx,
            "claim_all": self.generate_claim_all_tx,
        }[action]

        if action == "withdraw USDC":
            wrap_usdc = settings.WITHDRAW_USDC_SETTINGS["wrap_usdc"]

            balance = self.get_balance(chain_name=self.from_chain, token_name="USDC.e", wallet=self.proxy_wallet)
            human_balance = round(balance / 1e6, 2)
            withdraw_range = settings.WITHDRAW_USDC_SETTINGS["withdraw_range"].copy()
            if withdraw_range["keep_amount"] != [0, 0]:
                if human_balance < withdraw_range["keep_amount"][0]:
                    logger.error(f'[-] Polymarket | You want to keep on withdraw {withdraw_range["keep_amount"][0]}$ but have only {human_balance}$')
                    self.db.append_report(
                        privatekey=self.encoded_pk,
                        text=f"no USDC to withdraw ({human_balance}$ less than {withdraw_range['keep_amount'][0]}$)",
                        success=False
                    )
                    raise CustomError(f"No balance to withdraw - skipping wallet ({human_balance}$ less than {withdraw_range['keep_amount'][0]}$)")
                elif human_balance < withdraw_range["keep_amount"][1]:
                    withdraw_range["keep_amount"][1] = human_balance

                value = int(balance - uniform(*withdraw_range["keep_amount"]) * 1e6)
            else:
                value = int(balance * uniform(*withdraw_range["percent"]) / 100)

            rounded = randint(2, 3)
            value = int(value // 10 ** rounded * 10 ** rounded)
            amount = round(value / 1e6, 3)
            if amount <= 0 or value <= 0:
                logger.error(f'[-] Polymarket | No balance to withdraw!')
                self.db.append_report(privatekey=self.encoded_pk, text=f"no USDC to withdraw", success=False)
                raise CustomError("No balance to withdraw - skipping wallet")

            withdraw_chain = settings.WITHDRAW_USDC_SETTINGS.get("withdraw_chain", "polygon")
            
            if wrap_usdc:
                old_balance = self.get_balance(chain_name=withdraw_chain, token_name="USDC", human=True)
                swap_steps = self.browser.quote_swap(proxy_wallet=self.proxy_wallet, value=value, to_chain=withdraw_chain)
                for swap_step in swap_steps:
                    if swap_step["id"] == "approve":
                        action_name = f"approve {amount} USDC"
                    elif swap_step["id"] == "swap":
                        action_name = f"withdraw {amount} USDC to {withdraw_chain}"
                    else:
                        action_name = swap_step["id"]

                    txs = [tx["data"] for tx in swap_step["items"]]
                    tx = self._convert_many_tx_to_multi_tx(txs)
                    self.sign_send_safe_tx(tx, action_name, fun=True)

                new_balance = self.wait_balance(
                    chain_name=withdraw_chain,
                    needed_balance=old_balance,
                    only_more=True,
                    token_name="USDC",
                )
                self.db.append_report(
                    privatekey=self.encoded_pk,
                    text=f"withdraw {round(new_balance - old_balance, 2)} USDC",
                    success=True
                )

                return True

            else:
                withdraw_chain = settings.WITHDRAW_USDC_SETTINGS.get("withdraw_chain", "polygon")
                old_balance = self.get_balance(chain_name=self.from_chain, token_name="USDC.e", human=True)
                action = f"withdraw {amount} USDC{'.e' if wrap_usdc is False else ''}"

        else:
            wrap_usdc = None
            value = None
            old_balance = None

        multi_tx = mutli_tx_func(value=value, wrap_usdc=wrap_usdc, **kwargs)
        if not multi_tx: return True

        self.sign_send_safe_tx(multi_tx, action)
        if old_balance:
            withdraw_chain = settings.WITHDRAW_USDC_SETTINGS.get("withdraw_chain", "polygon")
            new_balance = self.wait_balance(
                chain_name=withdraw_chain if wrap_usdc else "polygon",
                needed_balance=old_balance,
                only_more=True,
                token_name="USDC.e" if not wrap_usdc else "USDC",
            )
            self.db.append_report(
                privatekey=self.encoded_pk,
                text=f"withdraw {round(new_balance - old_balance, 2)} USDC.e",
                success=True
            )
        return True


    def sign_send_safe_tx(self, multi_tx: dict, action_name: str, fun: bool = False):
        tx_nonce = self.browser.poly_get_safe_nonce()

        signature = self.sign_message(
            typed_data={
                "types": self.safe_params["types"],
                "domain": {
                    'chainId': 137,
                    'verifyingContract': self.proxy_wallet
                },
                "message": {
                    **self.safe_params["message"],
                    "to": multi_tx["to"],
                    "data": multi_tx["data"],
                    "nonce": tx_nonce,
                    "operation": multi_tx["operation"]
                }
            },
            hash=True
        )
        signature_last_byte = int(signature[-2:], 16)
        if signature_last_byte in [0, 1]: signature_last_byte += 31
        elif signature_last_byte in [27, 28]: signature_last_byte += 4
        fixed_signature = signature[:-2] + hex(signature_last_byte)[2:]

        payload = {
            "from": self.address,
            "to": multi_tx["to"],
            "proxyWallet": self.proxy_wallet,
            "data": multi_tx["data"],
            "nonce": tx_nonce,
            "signature": fixed_signature,
            "signatureParams": {
                "gasPrice": "0",
                "operation": str(multi_tx["operation"]),
                "safeTxnGas": "0",
                "baseGas": "0",
                "gasToken": "0x0000000000000000000000000000000000000000",
                "refundReceiver": "0x0000000000000000000000000000000000000000"
            },
            "type": "SAFE",
        }
        if fun:
            payload["metadata"] = "funwithdraw"
        if not self.browser.submit_tx(payload=payload, action=action_name):
            raise Exception(f'transaction failed')


    def generate_txes_approve(self, **kwargs):
        txs = []

        pairs = [
            {"token": "USDC.e", "approval": "Conditional"},
            {"token": "USDC.e", "approval": "Exchange"},
            {"token": "Polymarket", "approval": "Exchange"},
            {"token": "USDC.e", "approval": "ExchangeRisk"},
            {"token": "USDC.e", "approval": "RiskAdapter"},
            {"token": "Polymarket", "approval": "ExchangeRisk"},
            {"token": "Polymarket", "approval": "RiskAdapter"},
        ]
        call_data = {
            f"{pair['token']}-{pair['approval']}": {
                "contract": self.web3.eth.contract(
                    address=TOKEN_ADDRESSES["polygon"][pair["token"]],
                    abi='[{"inputs":[{"internalType":"address","name":"owner","type":"address"},{"internalType":"address","name":"spender","type":"address"}],"name":"allowance","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"constant":true,"inputs":[{"name":"owner","type":"address"},{"name":"operator","type":"address"}],"name":"isApprovedForAll","outputs":[{"name":"","type":"bool"}],"payable":false,"stateMutability":"view","type":"function"}]'
                ),
                "func": "allowance" if pair["token"] == "USDC.e" else "isApprovedForAll",
                "args": [self.proxy_wallet, POLYMARKET_ADDRESSES[pair["approval"]]]
            }
            for pair in pairs
        }
        tokens_balance = MultiCall.call(chain_name="polygon", call_data=call_data)

        for pair in pairs:
            if (
                    (
                        pair["token"] == "USDC.e" and
                        tokens_balance[f"{pair['token']}-{pair['approval']}"] >
                        0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff / 10
                    ) or
                    (
                        pair["token"] == "Polymarket" and
                        tokens_balance[f"{pair['token']}-{pair['approval']}"] is True
                    )
            ):
                continue

            if pair["token"] == "USDC.e":
                data = self.dumb_contract.functions.approve(
                    POLYMARKET_ADDRESSES[pair["approval"]],
                    0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff
                )
            elif pair["token"] == "Polymarket":
                data = self.dumb_contract.functions.setApprovalForAll(POLYMARKET_ADDRESSES[pair["approval"]], True)

            txs.append({
                "to": TOKEN_ADDRESSES["polygon"][pair["token"]],
                "data": data._encode_transaction_data()
            })
        if not txs: return False

        multi_tx = "0x" + "".join([
            f"00" \
            f"{tx['to'][2:]}" \
            f"{encode(['uint256'], [0]).hex()}" \
            f"{encode(['uint256'], [ceil(len(tx['data'].removeprefix('0x')) / 2)]).hex()}" \
            f"{tx['data'][2:]}".lower()
            for tx in txs
        ])

        return {
            "data": self.safe_contract.functions.multiSend(multi_tx)._encode_transaction_data(),
            "to": self.safe_contract.address,
            "operation": 1,
        }


    def generate_txes_withdraw(self, value: int, wrap_usdc: bool, **kwargs):
        txs = []
        if wrap_usdc:
            fee = self.pool_contract.functions.fee().call()
            value_out = self.quote_contract.functions.quoteExactInputSingle(
                TOKEN_ADDRESSES["polygon"]["USDC.e"],
                TOKEN_ADDRESSES["polygon"]["USDC"],
                fee,
                value,
                0
            ).call()
            txs += [
                {
                    "to": TOKEN_ADDRESSES["polygon"]["USDC.e"],
                    "data": self.dumb_contract.functions.approve(
                        TOKEN_ADDRESSES["polygon"]["Uniswap"],
                        0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff
                    )._encode_transaction_data()
                },
                {
                    "to": TOKEN_ADDRESSES["polygon"]["Uniswap"],
                    "data": self.dumb_contract.functions.exactInputSingle([
                        TOKEN_ADDRESSES["polygon"]["USDC.e"],
                        TOKEN_ADDRESSES["polygon"]["USDC"],
                        fee,
                        self.proxy_wallet,
                        int(time() + 1200),
                        value,
                        int(value_out * 0.999),
                        0
                    ])._encode_transaction_data()
                }
            ]
        else:
            value_out = value

        txs += [
            {
                "to": TOKEN_ADDRESSES["polygon"]["USDC" if wrap_usdc else "USDC.e"],
                "data": self.dumb_contract.functions.transfer(
                    self.address,
                    value_out
                )._encode_transaction_data(),
            },
        ]

        return self._convert_many_tx_to_multi_tx(txs)


    def _convert_many_tx_to_multi_tx(self, txs: list):
        if len(txs) == 1:
            return {
                "data": txs[0]["data"],
                "to": txs[0]["to"],
                "operation": 0,
            }

        else:
            multi_tx = "0x" + "".join([
                f"00"
                f"{tx['to'][2:]}"
                f"{encode(['uint256'], [0]).hex()}"
                f"{encode(['uint256'], [ceil(len(tx['data'].removeprefix('0x')) / 2)]).hex()}"
                f"{tx['data'][2:]}".lower()
                for tx in txs
            ])

            return {
                "data": self.safe_contract.functions.multiSend(multi_tx)._encode_transaction_data(),
                "to": self.safe_contract.address,
                "operation": 1,
            }


    def generate_claim_tx(self, **kwargs):
        claim_amount = int(kwargs["position"]["size"] * 1e6)

        if kwargs["position"].get("negativeRisk"):
            if kwargs["position"]["outcomeIndex"] == 0:
                amounts = [claim_amount, 0]
            else:
                amounts = [0, claim_amount]
            tx_data = {
                "to": POLYMARKET_ADDRESSES["RiskAdapter"],
                "data": self.claim_contract.functions.redeemPositions(
                    kwargs["position"]["conditionId"],
                    amounts
                )._encode_transaction_data()
            }
        else:
            tx_data = {
                "to": POLYMARKET_ADDRESSES["Conditional"],
                "data": self.claim_contract.functions.redeemPositions(
                    TOKEN_ADDRESSES["polygon"]["USDC.e"],
                    "0x0000000000000000000000000000000000000000000000000000000000000000",
                    kwargs["position"]["conditionId"],
                    [1, 2]
                )._encode_transaction_data()
            }

        return {
            **tx_data,
            "operation": 0
        }


    def generate_claim_all_tx(self, **kwargs):
        txs = []

        for position in kwargs["positions"]:
            if position.get("negativeRisk"):
                claim_amount = int(position["size"] * 1e6)
                if position["outcomeIndex"] == 0:
                    amounts = [claim_amount, 0]
                else:
                    amounts = [0, claim_amount]
                txs.append({
                    "to": POLYMARKET_ADDRESSES["RiskAdapter"],
                    "data": self.claim_contract.functions.redeemPositions(
                        position["conditionId"],
                        amounts
                    )._encode_transaction_data()
                })

            else:
                txs.append({
                    "to": POLYMARKET_ADDRESSES["Conditional"],
                    "data": self.claim_contract.functions.redeemPositions(
                        TOKEN_ADDRESSES["polygon"]["USDC.e"],
                        "0x0000000000000000000000000000000000000000000000000000000000000000",
                        position["conditionId"],
                        [1, 2]
                    )._encode_transaction_data()
                })

        multi_tx = "0x" + "".join([
            f"00"
            f"{tx['to'][2:]}"
            f"{encode(['uint256'], [0]).hex()}"
            f"{encode(['uint256'], [ceil(len(tx['data'].removeprefix('0x')) / 2)]).hex()}"
            f"{tx['data'][2:]}".lower()
            for tx in txs
        ])

        return {
            "data": self.safe_contract.functions.multiSend(multi_tx)._encode_transaction_data(),
            "to": self.safe_contract.address,
            "operation": 1
        }


    @retry(source="Polymarket", module_str="Open Position", exceptions=Exception)
    def open_position(self, **kwargs):
        task = self.db.get_current_task()
        event_override = kwargs.get("custom_event")
        if not task.get("event_slug") or not task.get("event_link"):
            event_slug = None
            event_link = None
        else:
            event_slug = task["event_slug"]
            event_link = task["event_link"]
            if kwargs.get("need_taskslug"):
                self.db.task_slug = event_slug

        events = self.browser.get_events(event_link=event_link, custom_event=event_override)
        if not events:
            raise CustomError(f'Couldnt find events with min event percent {settings.BID_SETTINGS["MIN_EVENT_PERCENT"]}% '
                              f'or max spread {settings.BID_SETTINGS["AMOUNTS"]["max_spread"]}¢')

        event = events[int((random() * random() - 1e-8) * len(events))]
        market = event["market"]

        try:
            if event_slug is None:
                event_slug = f"{event['slug']}/{int(time())}/{self.db.get_new_event_number()}"
                if (
                        kwargs.get("need_taskslug") and
                        not task.get("event_slug") and
                        market.get("force_vote") is None
                ):
                    self.db.task_slug = event_slug

            usdc_amount = self.get_balance(chain_name=self.from_chain, token_name="USDC.e", human=True, wallet=self.proxy_wallet)
            amounts_cfg = kwargs.get("amounts_override") or settings.BID_SETTINGS["AMOUNTS"]
            if not task.get("event_slug"): # calculate bid for first account in event
                if market.get("force_vote"):
                    token_id = market["token_ids"][market["force_vote"] - 1]
                else:
                    token_id = choice(market["token_ids"])

                if amounts_cfg["amounts"] != [0, 0]:
                    amounts = amounts_cfg["amounts"].copy()
                    if usdc_amount < amounts[0]:
                        raise CustomError(f'No balance to bid: {round(usdc_amount, 2)} USDC less than {amounts[0]}$')
                    elif usdc_amount < amounts[1]:
                        amounts[1] = usdc_amount
                    amount_to_bid = uniform(*amounts)
                else:
                    percent = uniform(*amounts_cfg["percents"]) / 100
                    amount_to_bid = usdc_amount * percent

                if market.get("force_vote") is None and kwargs.get("volume_mode") is None:
                    logger.debug(f'[•] Polymarket | Created new event for bids: "{event["name"].strip()}" https://polymarket.com/event/{event["ticker"]}')

            else:  # calculate other accs
                bets_insufficient = self.calculate_difference(task["bets"], market["prices"])
                if amounts_cfg["amounts"] != [0, 0]:
                    amounts = amounts_cfg["amounts"]
                else:
                    amounts = [0, usdc_amount]

                if len(task["accounts_used"]) == task["accounts_to_be_used"] - 1:
                    # no accs left -> bet only where difference is
                    amount_to_bid = bets_insufficient["difference"]
                    token_id = market["token_ids"][bets_insufficient["vote"]]

                elif bets_insufficient["difference"] > amounts[1]:
                    # difference high -> bet only where difference is
                    amount_to_bid = self.predict_difference(
                        current_difference=bets_insufficient,
                        vote_for=bets_insufficient["vote"],
                        prices=market["prices"],
                    )
                    token_id = market["token_ids"][bets_insufficient["vote"]]
                else:
                    if task["accounts_to_be_used"] - len(task["accounts_used"]) - 1 > 1:
                        # difference low -> bet random
                        vote_for = choice([0, 1])
                        amount_to_bid = self.predict_difference(
                            current_difference=bets_insufficient,
                            vote_for=vote_for,
                            prices=market["prices"],
                            multiplier=1.8
                        )
                        token_id = market["token_ids"][vote_for]
                    else:
                        amount_to_bid = self.predict_difference(
                            current_difference=bets_insufficient,
                            vote_for=bets_insufficient["vote"],
                            prices=market["prices"],
                        )
                        token_id = market["token_ids"][bets_insufficient["vote"]]

                if usdc_amount < amount_to_bid:
                    raise CustomError(f'No balance to bid: {round(usdc_amount, 2)} USDC less than {round(amount_to_bid, 2)}$')

            if token_id == market["token_ids"][0]:
                buy_type = {
                    "vote": "for",
                    "my_price": market["prices"][0],
                    "opposite_price": market["prices"][1],
                    "chance": "higher" if market["prices"][0] > market["prices"][1] else "lower"
                }
            else:
                buy_type = {
                    "vote": "against",
                    "my_price": market["prices"][1],
                    "opposite_price": market["prices"][0],
                    "chance": "higher" if market["prices"][1] > market["prices"][0] else "lower"
                }

            if (
                    buy_type["chance"] == "lower" and
                    not task.get("event_slug") and
                    not market.get("force_vote")
            ):  # think we already got 1 bid on "higher"
                amount_to_bid = amount_to_bid / buy_type["opposite_price"] * buy_type["my_price"]

            if amount_to_bid < 1:
                new_amount_to_bid = round(uniform(1, 1.5), randint(2,4))
                logger.warning(f'[-] Polymarket | Amount to bid is lower than 1$ - {round(amount_to_bid, 2)}$. Increasing to {new_amount_to_bid}$')
                amount_to_bid = new_amount_to_bid


            logger.debug(f'[•] Polymarket | Bidding {round(amount_to_bid, 2)} USDC.e {buy_type["vote"]} '
                         f'"{market["name"]}" on "{event["name"]}" https://polymarket.com/event/{event["ticker"]}')
            position_data = self.set_bid(
                token_id=token_id,
                amount_to_bid=amount_to_bid,
                event_name=event["name"],
                event_risk=event["negRisk"],
                bid_type="BUY",
                vote_type=buy_type["vote"],
                order_type=kwargs.get("order_type"),
            )
            if kwargs.get("volume_mode"):
                return {
                    "event_slug": event_slug,
                    "amount": position_data["amount"],
                    "bid_price": position_data["bid_price"],
                    "bid_type": "buy",
              }
            if position_data:
                if market.get("force_vote"):
                    return {
                        "force_vote": True,
                        "event_slug": event_slug
                    }

                closed_task_info = self.db.add_task(
                    account_data={
                        "encoded_privatekey": self.encoded_pk,
                        "proxy": self.browser.raw_proxy,
                        "recipient": self.recipient
                    },
                    event_slug=event_slug,
                    event_link=event["event_link"],
                    event_name=event["name"].strip(),
                    new=not task.get("event_slug"),
                    bid={
                        "amount": position_data["amount"],
                        "bid_price": position_data["bid_price"],
                        "vote": buy_type["vote"],
                    },
                )

                if closed_task_info:
                    total_spent = round(sum([bet["amount"] for bet in closed_task_info["bets"]]), 2)
                    total_diff = self.calculate_difference(closed_task_info["bets"], market["prices"])["difference"]
                    logger.info(f'[•] Polymarket | Closed event "{event["name"].strip()}":\n'
                                f'\t\t\t\tTotal spent: {total_spent}$\n'
                                f'\t\t\t\tBids difference: {round(total_diff, 2)}$\n'
                                f'\t\t\t\tAccounts used: {len(closed_task_info["accounts_used"])}\n')
                    if self.db.task_slug:
                        self.db.append_report(
                            privatekey="only_text",
                            text=f"\nTotal spent: {total_spent}$\nBids difference: {round(total_diff, 2)}$"
                        )
                        return {"report_type": "BUY", "event_name": event["name"].strip(), "event_slug": self.db.task_slug}
                    else:
                        sleeping(settings.SLEEP_AFTER_EVENT)

        except Exception:
            if not task.get("event_slug"):
                self.db.events_done -= 1
            raise


    @retry(source="Polymarket", module_str="Bets for Claim", exceptions=Exception)
    def bets_for_claim(self, **kwargs):
        """
        Randomly selects one event from BID_SETTINGS["LIST"] and buys shares using BID_SETTINGS["AMOUNTS"].
        Holds the shares until expiration (no selling).
        """
        if not settings.BID_SETTINGS["LIST"]:
            raise CustomError('BID_SETTINGS["LIST"] is empty. Please add events to the list.')

        # Randomly select one event from the list
        event_link = choice(settings.BID_SETTINGS["LIST"])
        logger.info(f'[•] Polymarket | Selected event: {event_link}')

        # Get events from the selected link
        # For bets_for_claim mode, we check max probability (at least one outcome >= MIN_EVENT_PERCENT)
        # instead of min probability (all outcomes >= MIN_EVENT_PERCENT)
        events = self.browser.get_events(event_link=event_link, custom_event=None, check_max_probability=True)
        if not events:
            raise CustomError(f'Couldnt find events with an outcome having >= {settings.BID_SETTINGS["MIN_EVENT_PERCENT"]}% probability '
                              f'and max spread <= {settings.BID_SETTINGS["AMOUNTS"]["max_spread"]}¢')

        # Select a random event from the results
        event = events[int((random() * random() - 1e-8) * len(events))]
        market = event["market"]

        # Get USDC balance
        usdc_amount = self.get_balance(chain_name=self.from_chain, token_name="USDC.e", human=True, wallet=self.proxy_wallet)
        amounts_cfg = settings.BID_SETTINGS["AMOUNTS"]

        # Select the outcome with the highest probability (since we filtered for markets with high-probability outcomes)
        prices = market["prices"]
        max_price_idx = prices.index(max(prices))
        token_id = market["token_ids"][max_price_idx]

        # Calculate bid amount
        if amounts_cfg["amounts"] != [0, 0]:
            amounts = amounts_cfg["amounts"].copy()
            if usdc_amount < amounts[0]:
                raise CustomError(f'No balance to bid: {round(usdc_amount, 2)} USDC less than {amounts[0]}$')
            elif usdc_amount < amounts[1]:
                amounts[1] = usdc_amount
            amount_to_bid = uniform(*amounts)
        else:
            percent = uniform(*amounts_cfg["percents"]) / 100
            amount_to_bid = usdc_amount * percent

        if amount_to_bid < 1:
            new_amount_to_bid = round(uniform(1, 1.5), randint(2, 4))
            logger.warning(f'[-] Polymarket | Amount to bid is lower than 1$ - {round(amount_to_bid, 2)}$. Increasing to {new_amount_to_bid}$')
            amount_to_bid = new_amount_to_bid

        # Determine vote type
        if token_id == market["token_ids"][0]:
            buy_type = {
                "vote": "for",
                "my_price": market["prices"][0],
                "opposite_price": market["prices"][1],
            }
        else:
            buy_type = {
                "vote": "against",
                "my_price": market["prices"][1],
                "opposite_price": market["prices"][0],
            }

        logger.info(f'[•] Polymarket | Bidding {round(amount_to_bid, 2)} USDC.e {buy_type["vote"]} '
                    f'"{market["name"]}" on "{event["name"]}" https://polymarket.com/event/{event["ticker"]}')

        # Place the bid
        position_data = self.set_bid(
            token_id=token_id,
            amount_to_bid=amount_to_bid,
            event_name=event["name"],
            event_risk=event["negRisk"],
            bid_type="BUY",
            vote_type=buy_type["vote"],
            order_type=kwargs.get("order_type"),
        )

        if position_data:
            logger.success(f'[+] Polymarket | Successfully placed bet for claim: {round(position_data["amount"], 2)} USDC.e '
                          f'on "{event["name"]}" - holding until expiration')
            self.db.append_report(
                privatekey=self.encoded_pk,
                text=f'Bets for claim: {round(position_data["amount"], 2)} USDC.e {buy_type["vote"]} "{market["name"]}" on "{event["name"]}"',
                success=True
            )
            return {
                "event_name": event["name"].strip(),
                "event_link": event_link,
                "amount": position_data["amount"],
                "bid_price": position_data["bid_price"],
                "vote": buy_type["vote"],
            }


    @retry(source="Polymarket", module_str="Sell Positions", exceptions=Exception)
    def sell_positions(self, sell_percent: float | None = None, order_type: str | None = None, limit_price: float | None = None, **kwargs):
        if kwargs.get("event_slug"):
            sell_list = [kwargs["event_slug"].split('/')[0]]
        else:
            sell_list = [
                event.removeprefix("https://polymarket.com/event/").split('?')[0]
                for event in settings.SELL_LIST
            ]

        positions = self.browser.get_positions(proxy_wallet=self.proxy_wallet)
        open_orders = self.browser.get_open_orders()
        positions_to_sell = [
            position for position in positions["current_positions"]
            if not position["redeemable"] and (not sell_list or position["eventSlug"] in sell_list)
        ]

        if kwargs.get("event_slug") is None:
            logger.info(f'[•] Polymarket | Found {len(positions_to_sell)} positions to sell')

        for position in positions_to_sell:
            for open_order in open_orders:
                if open_order["asset_id"] == position["asset"]:
                    position["size"] -= float(open_order["original_size"])
                    break
            if position["size"] == 0: continue

            amount_to_sell = position["size"]
            if sell_percent is not None:
                amount_to_sell = position["size"] * max(0, min(sell_percent, 100)) / 100
                if amount_to_sell <= 0:
                    logger.warning(f'[-] Polymarket | Calculated zero amount to sell for "{position["title"]}"')
                    continue

            logger.debug(f'[•] Polymarket | Selling {round(position["currentValue"], 2)} USDC.e for "{position["outcome"]}" '
                         f'on "{position["title"]}" https://polymarket.com/event/{position["eventSlug"]}')

            try:
                if kwargs.get("volume_mode"):
                    poly_balance = round(self.get_balance(
                        chain_name=self.from_chain,
                        token_name="USDC.e",
                        wallet=self.proxy_wallet,
                        human=True
                    ), 2)
                position_data = self.set_bid(
                    token_id=position["asset"],
                    amount_to_bid=amount_to_sell,
                    event_name=position["title"],
                    event_risk=position["negativeRisk"],
                    bid_type="SELL",
                    single_sell=kwargs.get("single_sell"),
                    order_type=order_type,
                    limit_price=limit_price,
                )
                if kwargs.get("volume_mode"):
                    self.wait_balance(
                        chain_name=self.from_chain,
                        needed_balance=poly_balance,
                        only_more=True,
                        token_name="USDC.e",
                        wallet=self.proxy_wallet,
                    )
                    return position_data

                if self.db.task_slug:
                    self.db.increase_event_to_sell_total(amount=position_data["amount"])

                if position != positions_to_sell[-1]: sleeping(settings.SLEEP_AFTER_TX)
            except Exception as err:
                logger.error(f'[-] Polymarket | {err}')
                self.db.append_report(privatekey=self.encoded_pk, text=str(err), success=False)

        if kwargs.get("last_sale_acc"):
            total_spend = self.db.get_total_event_spend()
            self.db.append_report("only_text", f"\n💸 Total event spend: {total_spend}$")
            return {"report_type": "SELL"}
        else:
            return {"sold_positions": bool(positions_to_sell)}


    def set_bid(
            self,
            token_id: str,
            amount_to_bid: float,
            event_name: str,
            event_risk: bool,
            bid_type: str,
            approved: bool = False,
            **kwargs,
    ):
        tick = self.browser.get_tick_rounded(token_id=token_id)
        bid_config = ROUNDING_CONFIG[tick]
        if round(amount_to_bid, len(tick[tick.find('.') + 1:])) == 0:
            raise Exception(f'Too small amount to bid: {amount_to_bid} (min is {tick})')
        if kwargs.get("original_value"):
            amount_to_bid = kwargs["original_value"] * uniform(0.98, 1.02)

        book = self.browser.get_book(token_id=token_id)
        if bid_type == "BUY":
            if not book.get("asks"):
                raise Exception(f'No asks to buy for "{event_name.strip()}"')
            market_book = book["asks"]
        elif bid_type == "SELL":
            # если задана limit_price, то нам не важно, есть ли сейчас бид в стакане – ставим лимитный ордер
            if not book.get("bids") and kwargs.get("limit_price") is None:
                if kwargs.get("single_sell"):
                    market_book = None
                else:
                    raise Exception(f'No bids to sell for "{event_name.strip()}"')
            else:
                market_book = book.get("bids") or []

        # если указана кастомная цена для лимит-ордера, используем её
        # limit_price указывается в центах (0.1-99.9), конвертируем в десятичный формат (0.001-0.999)
        custom_limit_price = kwargs.get("limit_price")
        if custom_limit_price is not None and bid_type == "SELL":
            if custom_limit_price < 0.1 or custom_limit_price > 99.9:
                raise Exception(f'Invalid limit_price: {custom_limit_price} cents (must be between 0.1 and 99.9 cents)')
            # конвертируем центы в десятичный формат (например, 50 центов → 0.5)
            bid_price_decimal = custom_limit_price / 100.0
            bid_price = round_normal(bid_price_decimal, bid_config["price"])
        else:
            bid_price = None
            sum = 0
            if market_book:
                for p in market_book[::-1]:
                    sum += float(p["size"]) * float(p["price"])
                    if amount_to_bid <= sum:
                        bid_price = round_normal(float(p["price"]), bid_config["price"])
                        break
            if kwargs.get("single_sell") and (bid_price is None or not market_book):
                bid_price = max(
                    float(tick),
                    float(book["asks"][-1]["price"]) - float(tick)
                )
            elif bid_price is None:
                bid_price = 1

        rawMakerAmt = round_down(amount_to_bid, bid_config["size"])
        if bid_type == "BUY":
            rawTakerAmt = rawMakerAmt / bid_price
            if decimal_places(rawTakerAmt) > bid_config["amount"]:
                rawTakerAmt = round_up(rawTakerAmt, bid_config["amount"] + 4)
                if decimal_places(rawTakerAmt) > bid_config["amount"]:
                    rawTakerAmt = round_down(rawTakerAmt, bid_config["amount"])
            position_data = {"bid_type": "open", "amount": rawMakerAmt}

        elif bid_type == "SELL":
            rawTakerAmt = rawMakerAmt * bid_price
            if decimal_places(rawTakerAmt) > bid_config["amount"]:
                rawTakerAmt = round_up(rawTakerAmt, bid_config["amount"] + 4)
                if decimal_places(rawTakerAmt) > bid_config["amount"]:
                    rawTakerAmt = round_down(rawTakerAmt, bid_config["amount"])

            position_data = {"bid_type": "sell", "amount": rawTakerAmt}
        position_data["bid_price"] = bid_price

        vote_type = kwargs.get("vote_type", "on")
        module_str = f'{position_data["bid_type"]} position {round(position_data["amount"], 2)}$'
        if self.db.task_slug is None:
            module_str += f' {vote_type} "{event_name}"'
        elif vote_type != "on":
            module_str += f' {vote_type}'

        rawMakerAmt = round(rawMakerAmt * 1e6)
        rawTakerAmt = round(rawTakerAmt * 1e6)

        typed_data = self.bid_params.copy()
        typed_data["domain"]["verifyingContract"] = POLYMARKET_ADDRESSES["ExchangeRisk"] if event_risk \
                                                    else POLYMARKET_ADDRESSES["Exchange"]

        typed_data["message"].update({
            "salt": str(int(random() * time() * 1e3)),
            "side": BUY_SELL[bid_type],
            "maker": self.proxy_wallet,
            "signer": self.address,
            "tokenId": token_id,
            "makerAmount": str(rawMakerAmt),
            "takerAmount": str(rawTakerAmt),
        })
        signature = self.sign_message(typed_data=typed_data)

        order_type = kwargs.get("order_type")
        if order_type:
            order_type = str(order_type).upper()
            if order_type == "MARKET":
                order_type = "FOK"
            elif order_type == "LIMIT":
                order_type = "GTC"
        if order_type not in ["FOK", "GTC"]:
            order_type = "FOK" if bid_type == "BUY" else "GTC"

        payload = {
            "order": {
                **typed_data["message"],
                "salt": int(typed_data["message"]["salt"]),
                "signature": signature,
                "side": BUY_SELL[typed_data["message"]["side"]],
            },
            "owner": self.browser.api["apiKey"],
            "orderType": order_type
        }

        tx_hash = self.browser.create_market_order(payload=payload, single_sell=kwargs.get("single_sell"))
        if tx_hash == "needs_approve":
            if approved:
                raise CustomError(f'Failed to approve tokens')
            self.send_safe_tx("approve tokens")
            return self.set_bid(
                token_id=token_id,
                amount_to_bid=amount_to_bid,
                event_name=event_name,
                event_risk=event_risk,
                bid_type=bid_type,
                approved=True,
                **kwargs
            )
        elif tx_hash == "tick_size":
            if kwargs.get("original_value") is None: kwargs["original_value"] = amount_to_bid
            return self.set_bid(
                token_id=token_id,
                amount_to_bid=amount_to_bid,
                event_name=event_name,
                event_risk=event_risk,
                bid_type=bid_type,
                approved=approved,
                **kwargs
            )
        elif tx_hash is True:
            tx_link = ""

        else:
            tx_link = CHAINS_DATA[self.from_chain]["explorer"] + tx_hash

        if kwargs.get("single_sell") and tx_hash is True:
            module_str = f'limit sell position {round(position_data["amount"], 2)}$ for "{event_name}"'

        logger.debug(f'[•] Polymarket | Place {module_str}{" | " if tx_link else ""}{tx_link}')
        if tx_hash is True or self.wait_for_tx(chain_name=self.from_chain, tx_hash=tx_hash) == 1:
            if tx_hash is not True:
                logger.info(f'[+] Polymarket | Bid placed successfully')
            self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=True)
            return position_data
        else:
            self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=False)
            raise ValueError(f'Place {module_str} failed: {CHAINS_DATA[self.from_chain]["explorer"]}{tx_hash}')


    @retry(source="Polymarket", module_str="Parse Account Info", exceptions=Exception)
    def parse(self, excel: Excel, **kwargs):
        positions = self.browser.get_positions(proxy_wallet=self.proxy_wallet)
        markets_traded = self.browser.get_markets_traded(proxy_wallet=self.proxy_wallet)
        profit_loss = self.browser.get_profit_loss(proxy_wallet=self.proxy_wallet)
        poly_balance = round(self.get_balance(
            chain_name=self.from_chain,
            token_name="USDC.e",
            wallet=self.proxy_wallet,
            human=True
        ), 2)
        wallet_balance = round(self.get_balance(
            chain_name=self.from_chain,
            token_name="USDC.e",
            human=True
        ), 2)
        if int(poly_balance) == poly_balance: poly_balance = int(poly_balance)
        if int(wallet_balance) == wallet_balance: wallet_balance = int(wallet_balance)

        account_info = {
            "account": {
                "name": "Account",
                "value": f"https://polymarket.com/profile/{self.proxy_wallet}",
                "smile": "💻",
            },
            "positions_value": {
                "name": "Positions Value",
                "value": f"{positions['positions_value']}$",
                "smile": "📌",
            },
            "positions_pnl": {
                "name": "Positions PNL",
                "value": f"{positions['positions_pnl']}$",
                "smile": "📈",
            },
            "total_positions": {
                "name": "Total Positions",
                "value": len(positions["current_positions"]),
                "smile": "📊",
            },
            "markets_traded": {
                "name": "Markets Traded",
                "value": markets_traded,
                "smile": "💎",
            },
            "total_traded": {
                "name": "Volume Traded",
                "value": f"{positions['total_traded']}$",
                "smile": "💲",
            },
            "profit_loss": {
                "name": "Total Profit",
                "value": f"{profit_loss}$",
                "smile": "🎰",
            },
            "claim_amount": {
                "name": "Claim Amount",
                "value": f"{positions['claim_positions']['amount']}$",
                "smile": "✅",
            },
            "poly_balance": {
                "name": "Polymarket Balance",
                "value": f"{round(poly_balance, 2)} USDC.e",
                "smile": "💰",
            },
            "wallet_balance": {
                "name": "Wallet Balance",
                "value": f"{round(wallet_balance, 2)} USDC.e",
                "smile": "👛",
            },
        }

        console_log = {account_info[param]["name"]: account_info[param]["value"] for param in account_info if param != "account"}
        logger.success(f'[+] Polymarket | PROFILE {account_info["account"]["value"]}\n{make_border(console_log)}')

        tg_log = ""
        for param in account_info:
            line_break = 1
            if param == "account":
                param_value = f'<a href="{account_info[param]["value"]}">Polymarket</a>'
            else:
                param_value = account_info[param]['value']
            if param in ["account", "total_positions", "claim_amount"]: line_break = 2
            line_breaks = '\n' * line_break
            tg_log += f"{account_info[param]['smile']} {account_info[param]['name']}: {param_value}{line_breaks}"
        self.db.append_report(privatekey=self.encoded_pk, text=tg_log)

        excel_log = []
        for param in account_info:
            if param == "account":
                address = account_info[param]["value"].removeprefix("https://polymarket.com/profile/")
                excel_log.append(f'=HYPERLINK("{account_info[param]["value"]}", "{address}")')
            else:
                excel_log.append(account_info[param]["value"])

        excel.edit_table(self, *excel_log)


    def calculate_difference(self, bets: list[dict], prices: list[int]):
        summ_bid = 0
        for bet in bets.copy():
            if bet["vote"] == "against":
                bet["amount"] *= -1
            summ_bid += bet["amount"] / bet["bid_price"]

        return {
            "vote": int(summ_bid > 0),  # 0 - for; 1 - against
            "difference": abs(summ_bid) * prices[int(summ_bid > 0)],
            "against_difference": abs(summ_bid) * prices[int(summ_bid < 0)],
        }


    def predict_difference(
            self,
            current_difference: dict,
            vote_for: int,
            prices: list,
            multiplier: float = 1.0,
    ):
        switch_vote = {0: 1, 1: 0}
        amounts = settings.BID_SETTINGS["AMOUNTS"]["amounts"]

        opposite_max_bid = amounts[1] * multiplier / prices[switch_vote[vote_for]] * prices[vote_for]
        if vote_for == current_difference["vote"]:
            raw_max_bid = opposite_max_bid + current_difference["difference"]
        else:
            raw_max_bid = opposite_max_bid - current_difference["against_difference"]

        if amounts[1] > raw_max_bid:
            max_bid = raw_max_bid
            if amounts[0] > max_bid:
                min_bid = max_bid * uniform(0.9, 1)
            else:
                min_bid = amounts[0]
        else:
            min_bid, max_bid = amounts[0], amounts[1]

        return uniform(min_bid, max_bid)


    @retry(source="Polymarket", module_str="Claim Rewards", exceptions=Exception)
    def claim(self, **kwargs):
        positions_to_claim = self.browser.get_positions(proxy_wallet=self.proxy_wallet)["claim_positions"]["positions"]

        if not positions_to_claim:
            logger.info(f'[•] Polymarket | No redeemable positions')
            return True
        logger.info(f'[•] Polymarket | Found {len(positions_to_claim)} positions to claim')

        for pos in positions_to_claim:
            logger.debug(f'[•] Polymarket | Claiming {round(pos["currentValue"], 2)}$ for "{pos["title"]}"')
            module_str = f'claim {round(pos["currentValue"], 2)}$ for "{pos["title"]}"'
            try:
                self.send_safe_tx(action="claim", position=pos)
                self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=True)

                if pos != positions_to_claim[-1]:
                    sleeping(settings.SLEEP_AFTER_TX)
            except Exception:
                self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=False)


    @retry(source="Polymarket", module_str="Claim Rewards", exceptions=Exception)
    def claim_all(self, **kwargs):
        positions_to_claim = self.browser.get_positions(proxy_wallet=self.proxy_wallet)["claim_positions"]["positions"]

        if not positions_to_claim:
            logger.info(f'[•] Polymarket | No redeemable positions')
            return True

        total_claimable = round(sum([pos["currentValue"] for pos in positions_to_claim]), 2)
        logger.debug(f'[•] Polymarket | Claiming {total_claimable}$ from {len(positions_to_claim)} positions')
        module_str = f'claim {total_claimable}$ from {len(positions_to_claim)} positions'
        try:
            self.send_safe_tx(action="claim_all", positions=positions_to_claim)
            self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=True)

        except Exception:
            self.db.append_report(privatekey=self.encoded_pk, text=module_str, success=False)


    @retry(source="Polymarket", module_str="Deposit", exceptions=Exception)
    def deposit(self):
        proxy_usdc = self.get_balance(
            chain_name="polygon",
            token_name="USDC.e",
            human=True,
            wallet=self.proxy_wallet
        )
        if proxy_usdc < settings.MIN_USDC_BALANCE:
            # минимальный депозит с кошелька: отдельный порог из DEPOSIT_SETTINGS,
            # не зависящий от WITHDRAW_SETTINGS
            raw_min = getattr(settings.DEPOSIT_SETTINGS, "get", None)
            min_balance_cfg = settings.DEPOSIT_SETTINGS.get("MIN_BALANCE", 3)
            min_deposit = max(3, min_balance_cfg)
            if self.get_balance(chain_name="polygon", human=True) < settings.MIN_POL_BALANCE:
                self.withdraw_funds(chain="polygon")

            if settings.DEPOSIT_SETTINGS["use_balance"]:
                funded_chains = {}
                for chain_name in settings.DEPOSIT_SETTINGS["tokens"]:
                    call_data = {}
                    for token_name in settings.DEPOSIT_SETTINGS["tokens"][chain_name]:
                        if token_name not in TOKEN_ADDRESSES.get(chain_name, {}):
                            raise CustomError(f'Token {token_name} is not supported for {chain_name.title()}')

                        contract = self.web3.eth.contract(
                            address=TOKEN_ADDRESSES[chain_name][token_name],
                            abi='[{"inputs":[{"internalType":"address","name":"account","type":"address"}],"name":"balanceOf","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"spender","type":"address"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"approve","outputs":[{"internalType":"bool","name":"","type":"bool"}],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"internalType":"address","name":"owner","type":"address"},{"internalType":"address","name":"spender","type":"address"}],"name":"allowance","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"decimals","outputs":[{"internalType":"uint8","name":"","type":"uint8"}],"stateMutability":"view","type":"function"},{"inputs":[{"internalType":"address","name":"","type":"address"},{"internalType":"uint256","name":"","type":"uint256"}],"name":"balanceOf","outputs":[{"internalType":"uint256","name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"symbol","outputs":[{"internalType":"string","name":"","type":"string"}],"stateMutability":"view","type":"function"}]'
                        )
                        call_data.update({
                            f"{token_name}-balanceOf": {
                                "contract": contract, "func": "balanceOf", "args": [self.address],
                            },
                            f"{token_name}-decimals": {
                                "contract": contract, "func": "decimals", "args": [],
                            },
                        })
                    multicall_resp = MultiCall.call(chain_name=chain_name, call_data=call_data)
                    for token_name in settings.DEPOSIT_SETTINGS["tokens"][chain_name]:
                        token_balance = multicall_resp[f"{token_name}-balanceOf"] / 10 ** multicall_resp[f"{token_name}-decimals"]
                        if token_balance > min_deposit:
                            if chain_name not in funded_chains:
                                funded_chains[chain_name] = {}
                            fixed_amount = settings.DEPOSIT_SETTINGS.get("WITHDRAW_AMOUNT")
                            if fixed_amount is not None:
                                deposit_amount = min(fixed_amount, token_balance)
                            else:
                                chain_amounts = [
                                    min_deposit,
                                    token_balance
                                ]
                                deposit_amount = round_down(uniform(*chain_amounts), randint(1, 4))
                            funded_chains[chain_name].update({token_name: deposit_amount})

            else:
                funded_chains = None

            if funded_chains:
                chain = choice(list(funded_chains.keys()))
                token = choice(list(funded_chains[chain].keys()))
                token_amount = funded_chains[chain][token]

            else:
                chain = choice(list(settings.DEPOSIT_SETTINGS["tokens"].keys()))
                token = choice(settings.DEPOSIT_SETTINGS["tokens"][chain])
                _, token_amount = self.withdraw_funds(chain=chain, token=token)
                sleeping(settings.SLEEP_AFTER_TX)

            if token_amount < 3:
                raise CustomError(f"Minimal deposit to polymarket is 3$")

            deposit_address = self.browser.get_deposit_address(proxy_wallet=self.proxy_wallet)
            self.send_token(
                chain_name=chain,
                token_name=token,
                proxy_wallet=deposit_address,
                amount=token_amount
            )
            self.wait_balance(
                chain_name="polygon",
                needed_balance=proxy_usdc,
                only_more=True,
                token_name="USDC.e",
                wallet=self.proxy_wallet,
            )
            sleeping(settings.SLEEP_AFTER_TX)


    @retry(source="Polymarket", module_str="Automode Volume", exceptions=Exception)
    def volume(self, **kwargs):
        scenario_enabled = settings.VOLUME_SCENARIO.get("ENABLED")
        volume_event = None
        buy_order_type = None
        sell_order_type = None
        amounts_override = None
        sell_timeout = None
        sell_percent_range = None
        sell_limit_price = None

        if scenario_enabled:
            volume_event = settings.VOLUME_SCENARIO["EVENT"].copy()
            vote = volume_event.get("vote")
            if isinstance(vote, str):
                vote = 1 if vote.lower() == "yes" else 2 if vote.lower() == "no" else int(vote) if vote.isdigit() else vote
            volume_event["vote"] = vote
            buy_order_type = settings.VOLUME_SCENARIO["BUY"]["order_type"]
            sell_order_type = settings.VOLUME_SCENARIO["SELL"]["order_type"]
            amounts_override = settings.VOLUME_SCENARIO["BUY"]["AMOUNTS"] or settings.BID_SETTINGS["AMOUNTS"]
            sell_timeout = settings.VOLUME_SCENARIO["SELL"]["timeout"]
            sell_percent_range = settings.VOLUME_SCENARIO["SELL"]["percent"]
            sell_limit_price = settings.VOLUME_SCENARIO["SELL"].get("limit_price")

        # Один цикл: 1 покупка + 1 продажа для текущего аккаунта.
        logger.opt(colors=True).debug(f'[•] Polymarket | [<white>1/1</white>] Opening position')
        open_res = self.open_position(
            volume_mode=True,
            custom_event=volume_event,
            order_type=buy_order_type,
            amounts_override=amounts_override,
        )
        if scenario_enabled and sell_timeout:
            # sell_timeout может быть [min, max] или числом
            timeout_range = sell_timeout
            if isinstance(timeout_range, list):
                sleeping(timeout_range)
            else:
                sleeping([int(timeout_range), int(timeout_range)])
        else:
            sleeping(settings.SLEEP_AFTER_EVENT)

        logger.opt(colors=True).debug(f'[•] Polymarket | [<white>1/1</white>] Closing position')
        sell_percent = uniform(*sell_percent_range) if sell_percent_range else None
        sell_res = self.sell_positions(
            event_slug=open_res["event_slug"],
            volume_mode=True,
            sell_percent=sell_percent,
            order_type=sell_order_type,
            limit_price=sell_limit_price,
        )

        total_spent = round(
            (open_res["amount"] * (1 if open_res["bid_type"] == "buy" else -1)) +
            (sell_res["amount"] * (1 if sell_res["bid_type"] == "buy" else -1)),
            3
        )
        total_volume = round(open_res["amount"] + sell_res["amount"], 3)

        logger.info(f'[•] Polymarket | Volume cycle finished:\n'
                    f'\t\t\t\tTotal spent: {total_spent}$\n'
                    f'\t\t\t\tTotal volume: {total_volume}$\n')
        self.db.set_account_volume_stats(
            encoded_pk=self.encoded_pk,
            stats={"spent": total_spent, "volume": total_volume}
        )
