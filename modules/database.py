from cryptography.fernet import Fernet
from base64 import urlsafe_b64encode
from random import randint, random
from random import choice, shuffle
from os import path, mkdir
from hashlib import md5
from time import sleep
from web3 import Web3
import json

from modules.utils import logger, get_address, WindowName, TgReport
from settings import (
    AUTOMODE_SETTINGS,
    SHUFFLE_WALLETS,
    PROXY_TYPE,
    WITHDRAW_USDC_SETTINGS,
    RPCS
)

from cryptography.fernet import InvalidToken


class DataBase:
    status_smiles = {True: '✅ ', False: "❌ ", None: ""}

    def __init__(self):
        self.modules_db_name = 'databases/modules.json'
        self.report_db_name = 'databases/report.json'
        self.tasks_db_name = 'databases/tasks.json'
        self.active_events_db_name = 'databases/active_events.json'
        self.personal_key = None
        self.window_name = None
        self.db_type = None
        self.task_slug = None
        self.events_done = 0

        # create db's if not exists
        if not path.isdir(self.modules_db_name.split('/')[0]):
            mkdir(self.modules_db_name.split('/')[0])

        for db in [
            {"name": self.modules_db_name, "default": "[]"},
            {"name": self.report_db_name, "default": "{}"},
            {"name": self.tasks_db_name, "default": "{}"},
            {"name": self.active_events_db_name, "default": "[]"},
        ]:
            if not path.isfile(db["name"]):
                with open(db["name"], 'w') as f: f.write(db["default"])

        amounts = self.get_amounts()
        logger.info(f'Loaded {amounts["accs_amount"]} accounts\n')


    def get_first_pk(self):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)
        with open(self.active_events_db_name, encoding="utf-8") as f: active_events = json.load(f)
        with open(self.tasks_db_name, encoding="utf-8") as f: tasks = json.load(f)

        if modules_db:
            test_key = list(modules_db.keys())[0]
        elif active_events:
            test_key = active_events[0]["accounts_used"][0]["encoded_privatekey"]
        elif tasks.get("event_to_sell"):
            test_key = tasks["event_to_sell"]["accounts_used"][0]["encoded_privatekey"]
        elif tasks.get("accounts_used"):
            test_key = tasks["accounts_used"][0]["encoded_privatekey"]
        else:
            test_key = None

        return test_key


    def set_password(self):
        if self.personal_key is not None: return

        logger.debug(f'Enter password to encrypt privatekeys (empty for default):')
        raw_password = input("")

        if not raw_password:
            raw_password = "@karamelniy dumb shit encrypting"
            logger.success(f'[+] Soft | You set empty password for Database\n')
        else:
            print(f'')
        sleep(0.2)

        password = md5(raw_password.encode()).hexdigest().encode()
        self.personal_key = Fernet(urlsafe_b64encode(password))


    def get_password(self):
        if self.personal_key is not None: return

        test_pk = self.get_first_pk()
        if not test_pk: return

        try:
            temp_key = Fernet(urlsafe_b64encode(md5("@karamelniy dumb shit encrypting".encode()).hexdigest().encode()))
            self.decode_pk(pk=test_pk, key=temp_key)
            self.personal_key = temp_key
            return
        except InvalidToken: pass

        while True:
            try:
                logger.debug(f'Enter password to decrypt your privatekeys (empty for default):')
                raw_password = input("")
                password = md5(raw_password.encode()).hexdigest().encode()

                temp_key = Fernet(urlsafe_b64encode(password))
                self.decode_pk(pk=test_pk, key=temp_key)
                self.personal_key = temp_key
                logger.success(f'[+] Soft | Access granted!\n')
                return

            except InvalidToken:
                logger.error(f'[-] Soft | Invalid password\n')


    def encode_pk(self, pk: str, key: None | Fernet = None):
        if key is None:
            return self.personal_key.encrypt(pk.encode()).decode()
        return key.encrypt(pk.encode()).decode()


    def decode_pk(self, pk: str, key: None | Fernet = None):
        if key is None:
            return self.personal_key.decrypt(pk).decode()
        return key.decrypt(pk).decode()


    def create_modules(self, mode: str):
        def _generate_modules(mode: str):
            module = {"module_name": "Bid", "status": "to_run"}
            if mode == "Automode Volume | Sell | Withdraw | Parse | Claim | Bets for Claim Database":
                return {"modules": [module], "db_type": "any_other"}
            elif mode == "Bids | AutoMode Pairs Database":
                return {
                    "modules": {"bids_done": 0},
                    "db_type": "bids",
                }
            else:
                # Fallback for any other database type - default to any_other
                return {"modules": [module], "db_type": "any_other"}

        self.set_password()

        with open('input_data/privatekeys.txt') as f: private_keys = f.read().splitlines()
        with open('input_data/proxies.txt') as f: proxies = f.read().splitlines()

        if PROXY_TYPE == "file":
            if proxies == 0 or proxies == [""] or proxies == ["http://login:password@ip:port"]:
                logger.error('You will not use proxy')
                proxies = [None for _ in range(len(private_keys))]
            else:
                proxies = list(proxies * (len(private_keys) // len(proxies) + 1))[:len(private_keys)]
        elif PROXY_TYPE == "mobile":
            proxies = ["mobile" for _ in range(len(private_keys))]

        if WITHDRAW_USDC_SETTINGS["to_exchange"]:
            with open('input_data/recipients.txt') as f: recipients = f.read().splitlines()
            if len(private_keys) != len(recipients):
                raise Exception(f'Amount of privatekeys ({len(private_keys)}) must be same as recipients amount ({len(recipients)})')
        else:
            recipients = [None for _ in range(len(private_keys))]

        with open(self.report_db_name, 'w') as f: f.write('{}')
        with open(self.active_events_db_name, 'w') as f: f.write('[]')
        with open(self.tasks_db_name, 'w') as f: f.write('{}')

        new_modules = {
            self.encode_pk(pk): {
                "address": get_address(pk),
                "proxy": proxy,
                "recipient": recip,
                **_generate_modules(mode=mode),
            }
            for pk, proxy, recip in zip(private_keys, proxies, recipients)
        }

        with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(new_modules, f)

        amounts = self.get_amounts()
        logger.critical(f'Dont Forget To Remove Private Keys from privatekeys.txt!')
        logger.info(f'Created Database for {amounts["accs_amount"]} accounts!\n')

    def get_amounts(self):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)
        if modules_db:
            db_type = modules_db[list(modules_db.keys())[0]]["db_type"]
        else:
            with open(self.active_events_db_name, encoding="utf-8") as f: active_events = json.load(f)
            task = self.get_current_task()
            if active_events or task.get("event_to_sell"):
                db_type = "bids"
                opened_delta = len(active_events) + int(bool(task.get("event_to_sell")))
                if opened_delta:
                    logger.warning(f'Run `3. Automode` to close {opened_delta} pairs')
            else:
                db_type = "any_other"
        self.db_type = db_type

        if self.db_type == "any_other":
            for acc in modules_db:
                for index, module in enumerate(modules_db[acc]["modules"]):
                    if module["status"] in ["failed", "cloudflare"]: modules_db[acc]["modules"][index]["status"] = "to_run"

            with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(modules_db, f)

        if self.window_name == None: self.window_name = WindowName(accs_amount=len(modules_db))
        else: self.window_name.accs_amount = len(modules_db)

        return {'accs_amount': len(modules_db)}

    def get_current_task(self):
        with open(self.tasks_db_name, encoding="utf-8") as f: return json.load(f)

    def rewrite_task(self, content: dict):
        with open(self.tasks_db_name, 'w', encoding="utf-8") as f: json.dump(content, f)

    def add_event_to_task(self, event: dict):
        task = self.get_current_task()
        task["event_to_sell"] = {
            "event_slug": event["event_slug"],
            "event_name": event["event_name"],
            "event_link": event["event_link"],
            "accounts_used": event["accounts_used"],
            "total_buy": round(sum([bet["amount"] for bet in event["bets"]]), 2),
        }
        self.rewrite_task(task)

    def add_task(
            self,
            account_data: dict,
            event_slug: str,
            event_link: str,
            event_name: str,
            new: bool,
            bid: dict,
    ):
        task = self.get_current_task()
        if not task.get("event_slug") or new:
            used_in_accs = self.get_accounts_with_task()
            accs_per_bid = AUTOMODE_SETTINGS["ACCS_PER_BID"].copy()
            accs_per_bid[1] = min(accs_per_bid[1], len(used_in_accs["without_task"]))
            task = {
                "event_slug": event_slug,
                "event_name": event_name,
                "event_link": event_link,
                "accounts_used": [],
                "accounts_to_be_used": randint(*accs_per_bid),
                "bets": [],
            }

        task["accounts_used"].append(account_data)
        task["bets"].append(bid)

        if len(task["accounts_used"]) >= task["accounts_to_be_used"]:
            self.add_active_event(task)
            self.rewrite_task({"event_to_sell": task["event_to_sell"]} if task.get("event_to_sell") else {})
            return task
        else:
            logger.debug(f'[•] Polymarket | Need {task["accounts_to_be_used"] - len(task["accounts_used"])} more accounts for this event')
            self.rewrite_task(task)
            return None

    def add_active_event(self, event_data: dict):
        with open(self.active_events_db_name, encoding="utf-8") as f: active_events = json.load(f)
        active_events.append(event_data)
        with open(self.active_events_db_name, 'w', encoding="utf-8") as f: json.dump(active_events, f)

    def get_random_active_event(self):
        self.get_password()
        if self.get_current_task().get("event_to_sell"):
            return True

        with open(self.active_events_db_name, encoding="utf-8") as f: active_events = json.load(f)
        if self.get_accs_left() != 0 and random() >= len(active_events) / 5:
            return None
        elif not active_events:
            return True

        random_event = choice(active_events)
        self.add_event_to_task(random_event)

        active_events.remove(random_event)
        with open(self.active_events_db_name, 'w', encoding="utf-8") as f: json.dump(active_events, f)
        logger.info(f'[•] Soft | Time to sell previous event "{random_event["event_name"]}"')
        return True

    def get_random_account_from_event(self):
        self.get_password()

        task = self.get_current_task()
        event = task.get("event_to_sell")
        if event is None:
            return 'No more accounts left'
        accounts = event["accounts_used"]
        random_account = choice(accounts)

        return {
            **random_account,
            "privatekey": self.decode_pk(pk=random_account["encoded_privatekey"]),
            "module_info": {"status": "to_run"},
            "last": len(accounts) == 1,
            "event_slug": event["event_slug"],
            "event_name": event["event_name"],
        }

    def get_accounts_with_task(self):
        task = self.get_current_task()
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)

        if not task.get("event_slug"): task = {"accounts_used": [], "accounts_to_be_used": 0}

        accs_with_task = [account["encoded_privatekey"] for account in task["accounts_used"]]
        accs_without_task = [pk for pk in modules_db if pk not in accs_with_task]
        return {
            "with_task": accs_with_task,
            "without_task": accs_without_task,
            "accounts_to_be_used": task["accounts_to_be_used"]
        }

    def get_accs_left(self):
        with open(self.modules_db_name, encoding="utf-8") as f: return len(json.load(f))

    def get_new_event_number(self):
        if not self.events_done:
            with open(self.active_events_db_name, encoding="utf-8") as f: active_events = json.load(f)

            current_task = self.get_current_task()
            current_task_to_sell = current_task["event_to_sell"]["event_slug"].split('/')[-1] if current_task.get("event_to_sell") else 0
            self.events_done = max([
                                       int(event["event_slug"].split('/')[-1]) for event in active_events
                                   ] + [current_task_to_sell, 0])
        self.events_done += 1
        return self.events_done

    def get_random_module(self):
        self.get_password()

        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)

        if (
                not modules_db or
                (
                    self.db_type == "any_other" and
                    [module["status"] for acc in modules_db for module in modules_db[acc]["modules"]].count('to_run') == 0 and
                    [module["status"] for acc in modules_db for module in modules_db[acc]["modules"]].count('cloudflare') == 0
                )
        ):
                return 'No more accounts left'

        if self.db_type == "any_other":
            index = 0
            while True:
                if index == len(modules_db.keys()) - 1: index = 0
                if SHUFFLE_WALLETS: privatekey = choice(list(modules_db.keys()))
                else: privatekey = list(modules_db.keys())[index]
                module_info = choice(modules_db[privatekey]["modules"])
                if module_info["status"] not in ["to_run", "cloudflare"]:
                    index += 1
                    continue

                last = [module["status"] for module in modules_db[privatekey]["modules"]].count('to_run') == 1 # if no modules left for this account
                break

        elif self.db_type == "bids":
            used_in_accs = self.get_accounts_with_task()
            if (
                    not used_in_accs["with_task"] and
                    len(used_in_accs["without_task"]) < AUTOMODE_SETTINGS["ACCS_PER_BID"][0]
            ): # avoid less accs than ACCS_PER_BID on new event
                return 'No more accounts left'

            accs_bids_done = {pk: modules_db[pk]["modules"]["bids_done"] for pk in used_in_accs["without_task"]}
            bids_done_sorted = list(set(sorted(list(accs_bids_done.values()))))
            bids_pick = bids_done_sorted[int((random() * random() - 1e-8) * len(bids_done_sorted))]

            accs_list = list(accs_bids_done.items())
            shuffle(accs_list)
            for privatekey, acc_bids_done in dict(accs_list).items():
                if acc_bids_done == bids_pick: break

            module_info = {"status": "to_run"}

            new_bids_done = modules_db[privatekey]["modules"]["bids_done"] + 1
            bids_amount = AUTOMODE_SETTINGS["BID_AMOUNTS"]
            last = (
                (new_bids_done >= bids_amount[0]) and
                (choice([i for i in range(new_bids_done, bids_amount[1] + 1)] or [new_bids_done]) == new_bids_done)
            )

        return {
            'privatekey': self.decode_pk(pk=privatekey),
            'encoded_privatekey': privatekey,
            'recipient': modules_db[privatekey].get("recipient"),
            'proxy': modules_db[privatekey].get("proxy"),
            'module_info': module_info,
            'last': last
        }

    def add_placed_bid(self, module_data: dict, mode: str, single_buy: bool):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)

        if module_data["last"]:
            del modules_db[module_data["encoded_privatekey"]]
        else:
            modules_db[module_data["encoded_privatekey"]]["modules"]["bids_done"] += 1

        with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(modules_db, f)

        if not single_buy:
            used_in_accs = self.get_accounts_with_task()
            if (
                    not used_in_accs["with_task"] and
                    len(used_in_accs["without_task"]) < AUTOMODE_SETTINGS["ACCS_PER_BID"][0]
            ):
                if mode != "automode":
                    for old_pk in [self.decode_pk(pk) for pk in modules_db if pk != module_data["encoded_privatekey"]]:
                        TgReport().send_log(logs=self.get_account_reports(privatekey=old_pk))
                        self.window_name.add_acc()
                modules_db = {}
                with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(modules_db, f)

        if module_data["last"]:
            self.window_name.add_acc()


    def set_account_volume_stats(self, encoded_pk: str, stats: dict):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)
        modules_db[encoded_pk]["volume"] = stats
        with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(modules_db, f)


    def append_account_volume_stats(self, encoded_pk: str):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)
        stats = modules_db[encoded_pk]["volume"]
        self.append_report(
            privatekey=encoded_pk,
            text=f"\nTotal spent: {stats['spent']}$\nTotal volume: {stats['volume']}$"
        )


    def remove_account(self, module_data: dict | None = None, encoded_pk: str | None = None):
        with open(self.modules_db_name, encoding="utf-8") as f: modules_db = json.load(f)

        if encoded_pk:
            module_data = {
                "module_info": {"status": True},
                "encoded_privatekey": encoded_pk,
            }

        if (
                module_data["module_info"]["status"] in [True, "completed"] and
                module_data["encoded_privatekey"] in modules_db
        ):
            del modules_db[module_data["encoded_privatekey"]]
            self.window_name.add_acc()

            with open(self.modules_db_name, 'w', encoding="utf-8") as f: json.dump(modules_db, f)

    def remove_account_from_task(self, module_data: dict):
        task = self.get_current_task()
        for account in task["event_to_sell"]["accounts_used"]:
            if account["encoded_privatekey"] == module_data["encoded_privatekey"]:
                task["event_to_sell"]["accounts_used"].remove(account)
                break

        if not task["event_to_sell"]["accounts_used"]:
            del task["event_to_sell"]
        self.rewrite_task(task)

    def increase_event_to_sell_total(self, amount: float):
        task = self.get_current_task()
        if task["event_to_sell"].get("total_sell") is None:
            task["event_to_sell"]["total_sell"] = 0
        task["event_to_sell"]["total_sell"] = round(task["event_to_sell"]["total_sell"] + amount, 2)

        self.rewrite_task(task)

    def get_total_event_spend(self):
        task = self.get_current_task()
        return round(task["event_to_sell"].get("total_buy", 0) - task["event_to_sell"].get("total_sell", 0), 2)

    def append_report(self, privatekey: str, text: str, success: bool = None, can_repeat: bool = True):
        with open(self.report_db_name, encoding="utf-8") as f: report_db = json.load(f)

        report_owner = self.task_slug or privatekey
        if self.task_slug and privatekey != "only_text":
            acc_address = get_address(self.decode_pk(privatekey))
            short_address = acc_address[:5] + "..." + acc_address[-6:]
            proxy_address = self.get_proxy_address(acc_address)
            hyperlink_address = f"<a href='https://polymarket.com/profile/{proxy_address}'>{acc_address}</a>"
            text = f"<i>{hyperlink_address}</i> " + text

        if not report_db.get(report_owner): report_db[report_owner] = {'texts': [], 'success_rate': [0, 0]}

        if can_repeat is False:
            if (
                    report_db[report_owner]["texts"] and
                    report_db[report_owner]["texts"][-1] == self.status_smiles[success] + text
            ):
                return

        report_db[report_owner]["texts"].append(self.status_smiles[success] + text)
        if success != None:
            report_db[report_owner]["success_rate"][1] += 1
            if success == True: report_db[report_owner]["success_rate"][0] += 1

        with open(self.report_db_name, 'w') as f: json.dump(report_db, f)

    def get_account_reports(self, privatekey: str, get_rate: bool = False):
        with open(self.report_db_name, encoding="utf-8") as f: report_db = json.load(f)

        decoded_privatekey = self.decode_pk(pk=privatekey)
        account_index = f"[{self.window_name.accs_done}/{self.window_name.accs_amount}]"

        acc_address = get_address(pk=decoded_privatekey)
        proxy_address = self.get_proxy_address(acc_address)
        address_hyperlink = f"<a href='https://polymarket.com/profile/{proxy_address}'>{acc_address}</a>"

        if report_db.get(privatekey):
            account_reports = report_db[privatekey]
            if get_rate: return f'{account_reports["success_rate"][0]}/{account_reports["success_rate"][1]}'
            del report_db[privatekey]

            with open(self.report_db_name, 'w', encoding="utf-8") as f: json.dump(report_db, f)

            logs_text = '\n'.join(account_reports['texts'])
            tg_text = f'{account_index} <b>{address_hyperlink}</b>\n\n{logs_text}'
            if account_reports["success_rate"][1]:
                tg_text += f'\n\nSuccess rate {account_reports["success_rate"][0]}/{account_reports["success_rate"][1]}'

            return tg_text

        else:
            return f'{account_index} <b>{address_hyperlink}</b>\n\nNo actions'

    def get_event_reports(self, slug: str, event_name: str, report_type: str):
        with open(self.report_db_name, encoding="utf-8") as f: report_db = json.load(f)

        if report_type == "BUY":
            report_additional = "📈BUY"
        elif report_type == "SELL":
            report_additional = "📉SELL"

        event_index = f"[{slug.split('/')[-1]} Event - <b>{report_additional}</b>]"
        event_linkname = f"<a href='https://polymarket.com/event/{slug.split('/')[0]}'><b>{event_name}</b></a>"
        if report_db.get(slug):
            event_reports = report_db[slug]
            del report_db[slug]
            with open(self.report_db_name, 'w', encoding="utf-8") as f: json.dump(report_db, f)

            logs_text = '\n'.join(event_reports['texts'])
            tg_text = f'{event_index} {event_linkname}\n\n{logs_text}'
            return tg_text

        else:
            return f'{event_index} {event_linkname}\n\nNo actions'

    def get_proxy_address(self, address: str):
        web3 = Web3(Web3.HTTPProvider(RPCS["polygon"]))
        proxy_contract = web3.eth.contract(
            address="0xaacFeEa03eb1561C4e67d661e40682Bd20E3541b",
            abi='[{"inputs":[{"internalType":"address","name":"user","type":"address"}],"name":"computeProxyAddress","outputs":[{"internalType":"address","name":"","type":"address"}],"stateMutability":"view","type":"function"}]'
        )
        while True:
            try:
                return proxy_contract.functions.computeProxyAddress(address).call()
            except Exception as err:
                logger.error(f'[-] Web3 | Coudlnt get proxy address: {err}')
