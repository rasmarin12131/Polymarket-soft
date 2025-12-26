from base64 import urlsafe_b64decode, b64encode
from random import choice, randint
from tls_client import Session
from bs4 import BeautifulSoup
from json import dumps, loads
from time import sleep, time
from hashlib import sha256
from requests import get
from faker import Faker
from hmac import HMAC

from modules.retry import retry, have_json, CustomError
from modules.database import DataBase
from modules.utils import logger
import settings


class Browser:
    create_profile_payload = {
        "displayUsernamePublic": True, "emailOptIn": False, "referral": "pro-mint", "utmCampaign": "", "utmContent": "", "utmMedium": "", "utmSource": "", "utmTerm": "", "walletActivated": False,
        "users": [{
            "isExternalAuth": True, "provider": "metamask",
            "walletPreferences": [{"advancedMode": False, "customGasPrice": "30", "gasPreference": "fast", "walletPreferencesStatus": "New/Existing - Created Wallet Prefs"}],
            "preferences": [{
                "emailNotificationPreferences": "{\"generalEmail\":{\"sendEmails\":false},\"marketEmails\":{\"sendEmails\":false},\"newsletterEmails\":{\"sendEmails\":false},\"promotionalEmails\":{\"sendEmails\":false},\"eventEmails\":{\"sendEmails\":false,\"tagIds\":[\"2\",\"21\",\"1\",\"107\",\"596\",\"74\"]},\"orderFillEmails\":{\"sendEmails\":false,\"hideSmallFills\":true},\"resolutionEmails\":{\"sendEmails\":false}}",
                "appNotificationPreferences": "{\"eventApp\":{\"sendApp\":true,\"tagIds\":[\"2\",\"21\",\"1\",\"107\",\"596\",\"74\"]},\"marketPriceChangeApp\":{\"sendApp\":true},\"orderFillApp\":{\"sendApp\":true,\"hideSmallFills\":true},\"resolutionApp\":{\"sendApp\":true}}",
                "marketInterests": "[]", "preferencesStatus": "New/Existing - Created Prefs", "subscriptionStatus": False
            }]
        }]
    }
    def __init__(self, db: DataBase, encoded_pk: str, proxy: str):
        self.db = db
        self.encoded_pk = encoded_pk
        self.raw_proxy = proxy

        if proxy == "mobile":
            self.proxy = settings.PROXY
        else:
            if proxy not in ['https://log:pass@ip:port', 'http://log:pass@ip:port', 'log:pass@ip:port', '', None]:
                self.proxy = "http://" + proxy.removeprefix("https://").removeprefix("http://")
                logger.debug(f'[•] Soft | Got proxy {self.proxy}')
            else:
                self.proxy = None
                logger.debug(f'[•] Soft | Dont use proxies!')

        if self.proxy and proxy == "mobile":
            self.change_ip()

        self.session = self.get_new_session()
        self.session.headers.update({
            "Origin": "https://polymarket.com",
            "Referer": "https://polymarket.com/",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
        })
        self.address = None
        self.api = None
        self.account_info = None

    def get_new_session(self):
        session = Session(
            client_identifier="safari_16_0",
            random_tls_extension_order=True
        )
        session.headers["User-Agent"] = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15"

        if self.proxy not in ['http://log:pass@ip:port', '', None]:
            session.proxies.update({'http': self.proxy, 'https': self.proxy})
        return session

    @have_json
    def send_request(self, **kwargs):
        if kwargs.get("new_session") is True:
            session = self.get_new_session()
            del kwargs["new_session"]

        elif kwargs.get("session") is not None:
            session = kwargs["session"]
            del kwargs["session"]

        else: session = self.session

        if kwargs.get("api"):
            headers = kwargs.get("headers", {})
            headers.update(
                self.buildPolyHmacSignature(
                    kwargs["method"].upper(),
                    kwargs["url"].split('.com')[1].split('?')[0],
                    kwargs.get("json", {})
                )
            )
            kwargs["headers"] = headers
            del kwargs["api"]

        if kwargs.get("params") and list(kwargs.get("params").keys()) == ["input"]:
            kwargs["params"]["input"] = dumps(kwargs["params"]["input"]).replace(' ', '')
        kwargs["method"] = kwargs["method"].upper()
        return session.execute_request(**kwargs)

    def change_ip(self):
        if settings.CHANGE_IP_LINK not in ['https://changeip.mobileproxy.space/?proxy_key=...&format=json', '']:
            print('')
            while True:
                try:
                    r = get(settings.CHANGE_IP_LINK)
                    if 'mobileproxy' in settings.CHANGE_IP_LINK and r.json().get('status') == 'OK':
                        logger.debug(f'[+] Proxy | Successfully changed ip: {r.json()["new_ip"]}')
                        return True
                    elif not 'mobileproxy' in settings.CHANGE_IP_LINK and r.status_code == 200:
                        logger.debug(f'[+] Proxy | Successfully changed ip: {r.text}')
                        return True
                    logger.error(f'[-] Proxy | Change IP error: {r.text} | {r.status_code}')
                    sleep(10)

                except Exception as err:
                    logger.error(f'[-] Browser | Cannot get proxy: {err}')

    def buildPolyHmacSignature(self, method: str, request_path: str, payload: dict):
        ts = int(time())

        raw_signature = str(ts) + method + request_path
        if payload:
            raw_signature += str(payload).replace("'", '"')

        signature = b64encode(
            HMAC(
                urlsafe_b64decode(self.api["secret"]),
                raw_signature.encode(),
                sha256
            ).digest()
        ).decode().replace('+', '-').replace('/', '_')

        return {
            "poly_address": self.address,
            "poly_api_key": self.api["apiKey"],
            "poly_passphrase": self.api["passphrase"],
            "poly_signature": signature,
            "poly_timestamp": str(ts),
        }

    @retry(source="Browser", module_str=f"Get Polymarket nonce", exceptions=Exception)
    def get_poly_nonce(self):
        r = self.send_request(
            method="get",
            url="https://gamma-api.polymarket.com/nonce",
        )
        if r.json().get("nonce") is None:
            raise Exception(r.json())

        return r.json()["nonce"]

    @retry(source="Browser", module_str="Polymarket Login", exceptions=Exception)
    def poly_authenticate(self, auth_token: str):
        self.session.headers["Authorization"] = f"Bearer {auth_token}"
        r = self.send_request(
            method="get",
            url="https://gamma-api.polymarket.com/login",
        )
        if r.json().get("address") != self.address:
            raise CustomError(r.text)

    @retry(source="Browser", module_str="Polymarket Get Account Info", exceptions=Exception)
    def get_account_info(self, proxy_wallet: str, mode: str):
        r = self.session.get("https://gamma-api.polymarket.com/users")
        if r.text.strip() == 'null':
            if mode == "parse": return None
            self.create_profile(proxy_wallet=proxy_wallet)
            return self.get_account_info(proxy_wallet=proxy_wallet, mode=mode)

        self.account_info = r.json()[0]
        return self.account_info

    @retry(source="Browser", module_str="Polymarket Create profile", exceptions=Exception)
    def create_profile(self, proxy_wallet: str):
        payload = self.create_profile_payload.copy()
        curr_timestamp = int(time() * 1e3)

        payload.update({
            "name": f"{proxy_wallet}-{curr_timestamp}",
            "proxyWallet": proxy_wallet,
            "pseudonym": proxy_wallet,
        })
        payload["users"][0].update({
            "address": self.address,
            "proxyWallet": proxy_wallet,
            "username": f"{proxy_wallet}-{curr_timestamp}",
        })
        r = self.send_request(
            method='post',
            url="https://gamma-api.polymarket.com/profiles",
            json=payload
        )
        if r.json().get("id") is None:
            raise CustomError(r.text)
        else:
            profile_id = int(r.json()["id"])

        while True:
            username = Faker().user_name()
            payload = {
                "displayUsernamePublic": True,
                "name": username,
                "referral": "pro-mint"
            }
            r = self.session.put(f"https://gamma-api.polymarket.com/profiles/{profile_id}", json=payload)
            if r.text and r.json().get('error') is not None:
                logger.warning(f'[•] Polymarket | Create profile error: {r.json()["error"]}')
                sleep(2)
            elif r.status_code != 204:
                raise Exception(f'{r.status_code}: {r.text}')
            else:
                logger.debug(f'[•] Polymarket | Profile created with username "{username}"')
                break

        payload = {
            "emailNotificationPreferences": "{\"generalEmail\":{\"sendEmails\":true},\"marketEmails\":{\"sendEmails\":true},\"newsletterEmails\":{\"sendEmails\":true},\"promotionalEmails\":{\"sendEmails\":true},\"eventEmails\":{\"sendEmails\":true,\"tagIds\":[\"2\",\"21\",\"1\",\"107\",\"596\",\"74\"]},\"orderFillEmails\":{\"sendEmails\":true,\"hideSmallFills\":true},\"resolutionEmails\":{\"sendEmails\":true}}",
            "marketInterests": "[]"
        }
        self.session.put(f'https://gamma-api.polymarket.com/preferences/{profile_id + 94571}', json=payload)


    @retry(source="Browser", module_str="Polymarket create API", exceptions=Exception)
    def poly_create_api(self, signature: str, ts: str):
        r = self.send_request(
            method="post",
            url="https://clob.polymarket.com/auth/api-key?geo_block_token=",
            headers={
              "poly_address": self.address,
              "poly_nonce": "0",
              "poly_signature": signature,
              "poly_timestamp": ts,
            },
            new_session=True
        )

        if (
                r.json() != {"error": "Could not create api key"} and
                (
                    not r.json().get("apiKey") or
                    not r.json().get("secret") or
                    not r.json().get("passphrase")
                )
        ):
            raise CustomError(r.text)

    @retry(source="Browser", module_str="Polymarket get API", exceptions=Exception)
    def poly_get_api(self, signature: str, ts: str):
        r = self.send_request(
            method="get",
            url="https://clob.polymarket.com/auth/derive-api-key?geo_block_token=",
            headers={
              "poly_address": self.address,
              "poly_nonce": "0",
              "poly_signature": signature,
              "poly_timestamp": ts,
            },
            new_session=True
        )
        if (
                not r.json().get("apiKey") or
                not r.json().get("secret") or
                not r.json().get("passphrase")
        ):
            raise CustomError(r.text)
        self.api = r.json()

    @retry(source="Browser", module_str="Get Nonce for SAFE", exceptions=Exception)
    def poly_get_safe_nonce(self):
        r = self.send_request(
            method="get",
            url=f"https://relayer-v2.polymarket.com/nonce?address={self.address}&type=SAFE",
        )
        if r.json().get("nonce") is None:
            raise CustomError(r.text)
        return r.json()["nonce"]

    @retry(source="Browser", module_str="Submit Offchain TX", exceptions=Exception)
    def submit_tx(self, payload: dict, action: str):
        r = self.send_request(
            method="post",
            url=f"https://relayer-v2.polymarket.com/submit",
            json=payload
        )
        if r.json().get("transactionID") is None:
            raise CustomError(r.text)
        submit_id = r.json()["transactionID"]

        logger.debug(f'[•] Polymarket | Waiting for {action.replace("_", " ")}... ({submit_id})')
        while True:
            r = self.send_request(
                method="get",
                url=f"https://relayer-v2.polymarket.com/transaction",
                params={"id": submit_id}
            )
            tx_state = r.json()[0]["state"]
            if tx_state in ["STATE_MINED", "STATE_CONFIRMED"]:
                logger.info(f'[+] Polymarket | Successfully {action.replace("_", " ")}')
                return True
            elif tx_state == "STATE_FAILED":
                return False
            sleep(2)


    @retry(source="Browser", module_str="Get Polymarket Events", exceptions=Exception)
    def get_events(self, event_link: str | None, **kwargs):
        event_to_find = kwargs.get("custom_event")
        if event_link or settings.BID_SETTINGS["LIST"] or settings.BID_SETTINGS["SINGLE_BUY"] or event_to_find:
            if event_link and "unused_events" not in kwargs:
                pass
            elif event_to_find:
                event_link = event_to_find["link"]
            elif settings.BID_SETTINGS["LIST"]:
                event_link = choice(settings.BID_SETTINGS["LIST"]).split('?')[0]
            elif settings.BID_SETTINGS["SINGLE_BUY"]:
                if "unused_events" not in kwargs:
                    kwargs["unused_events"] = [event for event in settings.BID_SETTINGS["SINGLE_BUY"]]

                if not kwargs["unused_events"]:
                    raise CustomError(f'No valid events left in `BID_SETTINGS["SINGLE_BUY"]`')

                event_to_find = kwargs["unused_events"].pop(randint(0, len(kwargs["unused_events"]) - 1))
                event_link = event_to_find["link"]

            if "https://polymarket.com/event/" not in event_link and "https://polymarket.com/sports" not in event_link:
                event_link = "https://polymarket.com/event/" + event_link
            r = self.get_new_session().get(f"https://gamma-api.polymarket.com/events/slug/{event_link.split('/')[-1]}")


            if r.json().get("error"):
                if event_to_find:
                    logger.error(f'[-] Polymarket | Not found event on {event_link}')
                    return self.get_events(event_link=event_link, **kwargs)

                raise Exception(f'Couldnt find event on "{event_link}": {r.json()}')

            events_list = [{
                **r.json(),
                "event_link": event_link,
            }]

        else:
            additional_params = {
                "popular": {
                    "order": "volume24hr",
                },
                "new": {
                    "order": "startDate",
                },
                "breaking_news": {
                    "order": "startDate",
                    "tag_slug": "breaking-news",
                },
                "liquidity": {
                    "featured": True,
                    "sort": "liquidity",
                }
            }
            r = self.send_request(
                method="get",
                url=f"https://gamma-api.polymarket.com/events",
                params={
                    "limit": 100,
                    "active": True,
                    "archived": False,
                    "closed": False,
                    "ascending": False,
                    "offset": 0,
                    **additional_params["popular"]
                },
                new_session=True
            )
            events_list = [
                {
                    **event,
                    "event_link": f"https://polymarket.com/event/{event['slug']}"
                }
                for event in r.json()
                if "eventWeek" not in event
            ]

        events = []
        for event in events_list:
            event_markets = [
                {
                    "name": market["groupItemTitle"] if market.get("groupItemTitle")
                    else loads(market["outcomes"])[0] if type(market["outcomes"]) == str
                    else market["outcomes"][0],
                    "ask": round(market["bestAsk"] * 100, 2),
                    "bid": round(market.get("bestBid", 0) * 100, 2),
                    "prices": [float(price) for price in loads(market["outcomePrices"])] if type(market["outcomePrices"]) == str
                              else [float(price) for price in market["outcomePrices"]],
                    "fee": int(market["fee"]) / 1e18 if market.get("fee") else 0,
                    "token_ids": loads(market["clobTokenIds"]) if type(market["clobTokenIds"]) == str
                                 else market["clobTokenIds"],
                    "volume": market["volumeNum"] if market.get("volumeNum") else 0,
                    "spread": abs(round(market["bestAsk"] * 100, 2) - round(market.get("bestBid", 0) * 100, 2)),
                }
                for market in event["markets"]
                if (
                        market.get("outcomePrices") and
                        # not market.get("sportsMarketType") and
                        (
                            (
                                    event_to_find and
                                    (
                                        market["groupItemTitle"] if market.get("groupItemTitle")
                                        else loads(market["outcomes"])[0] if type(market["outcomes"]) == str
                                        else market["outcomes"][0]
                                     ) == event_to_find["event_name"]
                            ) or
                            (
                                    event_to_find is None and
                                    market.get("bestBid")
                            )
                        )
                )
            ]
            if not event_markets:
                if event_to_find:
                    logger.error(f'[-] Polymarket | Not found event name "{event_to_find["event_name"]}" on {event_link}')
                    return self.get_events(event_link=event_link, **kwargs)
                continue

            if event_to_find:
                most_liquidity_market = event_markets[0]
                most_liquidity_market["force_vote"] = event_to_find["vote"]
            else:
                event_market = sorted(event_markets, key=lambda m: m["volume"], reverse=True)
                check_max_probability = kwargs.get("check_max_probability", False)
                if check_max_probability:
                    # For bets_for_claim mode: check if max probability >= MIN_EVENT_PERCENT
                    # (meaning at least one outcome has the required probability)
                    most_liquidity_market = next((
                        market for market in event_market
                        if (
                            max(market["prices"]) * 100 >= settings.BID_SETTINGS["MIN_EVENT_PERCENT"] and
                            market["spread"] <= settings.BID_SETTINGS["AMOUNTS"]["max_spread"]
                    )
                    ), None)
                else:
                    # Original logic: check if min probability >= MIN_EVENT_PERCENT
                    # (meaning all outcomes meet the requirement)
                    most_liquidity_market = next((
                        market for market in event_market
                        if (
                            min(market["prices"]) * 100 >= settings.BID_SETTINGS["MIN_EVENT_PERCENT"] and
                            market["spread"] <= settings.BID_SETTINGS["AMOUNTS"]["max_spread"]
                    )
                    ), None)

            if most_liquidity_market:
                events.append({
                    "name": event["title"],
                    "market": most_liquidity_market,
                    "ticker": event["ticker"],
                    "negRisk": event["enableNegRisk"],
                    # "volume": event["volume"],
                    "slug": event["slug"],
                    "event_link": event["event_link"],
                })
        return events

    @retry(source="Browser", module_str="Get Min Tick", exceptions=Exception)
    def get_tick_rounded(self, token_id: int):
        r = self.send_request(
            method="get",
            url=f"https://clob.polymarket.com/tick-size?geo_block_token=&token_id={token_id}",
            new_session=True
        )
        if r.json().get("minimum_tick_size") is None:
            raise Exception(r.text)

        return str(r.json()["minimum_tick_size"])

    @retry(source="Browser", module_str="Get Book", exceptions=Exception)
    def get_book(self, token_id: int):
        r = self.send_request(
            method="get",
            url=f"https://clob.polymarket.com/book",
            params={"token_id": str(token_id)},
            new_session=True
        )
        return r.json()

    @retry(source="Browser", module_str="Create Order", exceptions=Exception)
    def create_market_order(self, payload: dict, single_sell: bool):
        r = self.send_request(
            method="post",
            url="https://clob.polymarket.com/order?geo_block_token=",
            json=payload,
            api=True,
            new_session=True,
        )
        if r.json().get("errorMsg") == "" and (single_sell or r.json().get("transactionsHashes")):
            if single_sell and not r.json().get("transactionsHashes"):
                return True
            return r.json()["transactionsHashes"][0]

        elif r.json().get("error") == "not enough balance / allowance":
            logger.error(f'[-] Polymarket | Tokens not approved for bid or not enough balance!')
            return "needs_approve"

        elif (
                "breaks minimum tick size rule:" in str(r.json().get("error")) or
                "amount supports a max accuracy of" in str(r.json().get("error"))
        ):
            return "tick_size"

        elif r.json().get("status") == "delayed":
            return True

        else:
            raise CustomError(r.text)

    @retry(source="Browser", module_str="Get Positions", exceptions=Exception)
    def get_positions(self, proxy_wallet: str):
        positions_type = {
            "current": {
                "sortBy": "CURRENT",
                "sortDirection": "DESC",
            },
            "redeemable": {
                "redeemable": "true",
            },
            "mergeable": {
                "mergeable": "true",
            }
        }

        r = self.send_request(
            method="get",
            url="https://data-api.polymarket.com/positions",
            params={
                "user": proxy_wallet,
                "sizeThreshold": ".1",
                "limit": "100",
                "offset": "0",
                **positions_type["current"]
            }
        )
        r_volume = self.send_request(
            method="get",
            url="https://lb-api.polymarket.com/volume",
            params={
                "window": "all",
                "limit": "1",
                "address": proxy_wallet
            }
        )

        pnl = round(sum([pos["cashPnl"] for pos in r.json()]), 2)
        claim_positions = [
            pos for pos in r.json()
            if pos["redeemable"]
        ]
        return {
            "current_positions": r.json(),
            "positions_value": round(sum([pos["currentValue"] for pos in r.json()]), 2),
            "positions_pnl": f"{pnl}" if pnl <= 0 else f"+{pnl}",
            "total_traded": round(r_volume.json()[0]["amount"], 2) if r_volume.json() else 0,
            "claim_positions": {
                "positions": claim_positions,
                "amount": round(sum([pos["currentValue"] for pos in claim_positions]), 2)
            }
        }

    @retry(source="Browser", module_str="Get Markets Traded", exceptions=Exception)
    def get_markets_traded(self, proxy_wallet: str):
        r = self.send_request(
            method="get",
            url="https://data-api.polymarket.com/traded",
            params={"user": proxy_wallet.lower()},
            new_session=True
        )
        return r.json()["traded"]

    @retry(source="Browser", module_str="Get Profit Loss", exceptions=Exception)
    def get_profit_loss(self, proxy_wallet: str):
        r = self.send_request(
            method="get",
            url=f"https://lb-api.polymarket.com/profit",
            params={
                "window": "all",
                "limit": 1,
                "address": proxy_wallet.lower()
            },
            new_session=True
        )
        if r.json():
            profit = round(r.json()[0]["amount"], 2)
        else:
            profit = 0

        if profit == int(profit):
            profit = round(profit)
        if profit > 0:
            profit = f"+{profit}"
        return profit


    @retry(source="Browser", module_str="Get Open Orders", exceptions=Exception)
    def get_open_orders(self):
        r = self.send_request(
            method="get",
            url="https://clob.polymarket.com/data/orders?next_cursor=MA%3D%3D&geo_block_token=",
            api=True,
            new_session=True
        )
        return r.json()["data"]


    @retry(source="Browser", module_str="Get Deposit Address", exceptions=Exception)
    def get_deposit_address(self, proxy_wallet: str):
        r = self.send_request(
            method="POST",
            url="https://api.fun.xyz/v1/eoa",
            json={
                "userId": self.address,
                "toChainId": "137",
                "toTokenAddress": "0x2791bca1f2de4661ed88a30c99a7a9449aa84174",
                "recipientAddr": proxy_wallet,
                "clientMetadata": {
                    "id": "",
                    "startTimestampMs": 0,
                    "finalDollarValue": 0,
                    "latestQuote": None,
                    "depositAddress": None,
                    "initSettings": {
                        "config": {"targetAsset": "0x", "targetChain": "", "targetAssetTicker": "", "expirationTimestampMs": 0, "checkoutItemTitle": ""}
                    },
                    "selectedSourceAssetInfo": {"address": "0x", "symbol": "", "chainId": "", "iconSrc": None},
                    "selectedPaymentMethodInfo": {"paymentMethod": "token_transfer", "title": "QR Code Transfer", "description": ""}
                }
            },
            headers={
                "x-api-key": "Y53dikxXdT4E3afI1l8BMBSWgyhKvf65k6Dut1k6"
            },
        )
        return r.json()["depositAddr"]


    @retry(source="Browser", module_str="Quote Swap", exceptions=Exception)
    def quote_swap(self, proxy_wallet: str, value: int, to_chain: str = "polygon"):
        # Chain ID mapping
        chain_ids = {
            "polygon": "137",
            "base": "8453",
            "arbitrum": "42161",
            "optimism": "10",
            "ethereum": "1"
        }
        # Token address mapping for destination chain
        token_addresses = {
            "polygon": "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",  # USDC on Polygon
            "base": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",  # USDC on Base
            "arbitrum": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",  # USDC on Arbitrum
            "optimism": "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85",  # USDC on Optimism
            "ethereum": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"  # USDC on Ethereum
        }
        
        to_chain_id = chain_ids.get(to_chain, "137")  # Default to Polygon
        to_token_address = token_addresses.get(to_chain, "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359")  # Default to Polygon USDC
        
        r = self.send_request(
            method="POST",
            url="https://api.fun.xyz/v1/checkout/quoteV2",
            json={
                "actionParams": [],
                "fromAmountBaseUnit": hex(value),
                "fromChainId": "137",
                "fromTokenAddress": "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174",
                "recipientAddress": self.address,
                "toChainId": to_chain_id,
                "toTokenAddress": to_token_address,
                "userAddress": proxy_wallet,
                "usePermit": False
            },
            headers={
                "x-api-key": "Y53dikxXdT4E3afI1l8BMBSWgyhKvf65k6Dut1k6"
            },
        )

        return r.json()["metadata"]["relayQuote"]["steps"]
