from modules.utils import sleeping, logger, sleep, choose_mode
from modules.retry import WrongDbType, SoftError
from modules import *
from web3 import Web3
import settings


def check_for_settings():
    if settings.BID_SETTINGS["LIST"] and settings.BID_SETTINGS["SINGLE_BUY"]:
        raise SoftError('Only one of `BID_SETTINGS["LIST"]` and `BID_SETTINGS["SINGLE_BUY"]` should be specified')


def initialize(module_data: dict, db: DataBase):
    browser = Browser(db=db, encoded_pk=module_data["encoded_privatekey"], proxy=module_data['proxy'])
    wallet = Wallet(
        privatekey=module_data["privatekey"],
        encoded_pk=module_data["encoded_privatekey"],
        recipient=module_data["recipient"],
        db=db,
        browser=browser,
    )
    browser.address = wallet.address
    logger.info(f'[•] Web3 | {wallet.address}')

    return wallet, browser


def run_modules(mode: str):
    if (
            mode in ["open_position", "automode"] and db.db_type != "bids" or
            mode not in ["open_position", "automode"] and db.db_type == "bids"
    ):
        raise WrongDbType("Current database not supports this mode")
    if mode == "automode_volume" and not settings.WITHDRAW_USDC_SETTINGS["withdraw"]:
        raise WrongDbType("You must enable `withdraw` in `WITHDRAW_USDC_SETTINGS` for this mode")

    # For automode_volume: get CYCLES_NUMBER from VOLUME_SCENARIO settings
    cycles_per_account = 1
    if mode == "automode_volume":
        cycles_per_account = settings.VOLUME_SCENARIO.get("CYCLES_NUMBER", 1)

    while True:
        print('')
        to_sleep = True
        db.task_slug = None
        mode_result = None

        if mode == "automode" and settings.AUTOMODE_SETTINGS["SELL_EVENTS"] and db.get_random_active_event():
            module_data = db.get_random_account_from_event()
            current_mode = "sell_positions"
            if type(module_data) == dict: db.task_slug = module_data["event_slug"]

        else:
            module_data = db.get_random_module()
            current_mode = "open_position" if mode == "automode" else mode

        if module_data == 'No more accounts left':
            logger.success(f'All accounts done.')
            return 'Ended'

        # Special handling for automode_volume: all wallets complete cycle N before any wallet starts cycle N+1
        if mode == "automode_volume":
            import json

            # Read all accounts directly from the database
            db.get_password()
            with open(db.modules_db_name, encoding="utf-8") as f:
                modules_db = json.load(f)

            if not modules_db:
                logger.success(f'All accounts done.')
                return 'Ended'

            # Initialize all accounts
            accounts_list = []
            for encoded_pk, acc_info in modules_db.items():
                # Check if this account should be processed (for any_other db type)
                if db.db_type == "any_other":
                    has_to_run = any(m["status"] in ["to_run", "cloudflare"] for m in acc_info.get("modules", []))
                    if not has_to_run:
                        continue

                acc_module_data = {
                    'privatekey': db.decode_pk(pk=encoded_pk),
                    'encoded_privatekey': encoded_pk,
                    'recipient': acc_info.get("recipient"),
                    'proxy': acc_info.get("proxy"),
                    'module_info': {"status": "to_run"},
                    'last': False,
                }

                try:
                    wallet, browser = initialize(acc_module_data, db)
                    poly = Polymarket(wallet=wallet)
                    accounts_list.append({
                        'module_data': acc_module_data,
                        'wallet': wallet,
                        'poly': poly,
                        'cycles_completed': 0,
                        'success': True,
                    })
                except Exception as err:
                    logger.error(f'[-] Web3 | Failed to initialize account {acc_info.get("address", "unknown")}: {err}')

            if not accounts_list:
                logger.success(f'All accounts done.')
                return 'Ended'

            logger.info(f'[•] Soft | Loaded {len(accounts_list)} accounts for {cycles_per_account} cycle(s)')

            # Process cycles globally - all accounts complete cycle N before any account starts cycle N+1
            for cycle_num in range(1, cycles_per_account + 1):
                logger.info(f'\n[•] Soft | === Starting global cycle {cycle_num}/{cycles_per_account} ===')

                for idx, acc_data in enumerate(accounts_list):
                    wallet = acc_data['wallet']
                    poly = acc_data['poly']

                    try:
                        logger.info(f'[•] Soft | Cycle {cycle_num} - Account {idx + 1}/{len(accounts_list)}: {wallet.address}')

                        mode_result = poly.mode_handler(current_mode="automode_volume")
                        db.append_account_volume_stats(wallet.encoded_pk)
                        acc_data['cycles_completed'] += 1

                    except Exception as cycle_err:
                        logger.error(f'[-] Web3 | Cycle {cycle_num} error for {wallet.address}: {cycle_err}')
                        db.append_report(privatekey=wallet.encoded_pk, text=f"Cycle {cycle_num} failed: {str(cycle_err)}", success=False)
                        acc_data['success'] = False

                    # Sleep between accounts within a cycle
                    if idx < len(accounts_list) - 1:
                        sleeping(settings.SLEEP_AFTER_ACC)

                # Sleep between cycles (not after the last cycle)
                if cycle_num < cycles_per_account:
                    logger.info(f'[•] Soft | Cycle {cycle_num} complete for all accounts. Sleeping before next cycle...')
                    sleeping(settings.SLEEP_AFTER_ACC)

            logger.info(f'\n[•] Soft | All cycles complete. Starting withdrawal phase...')

            # After all cycles, do withdrawal and cleanup for each account
            for idx, acc_data in enumerate(accounts_list):
                wallet = acc_data['wallet']
                poly = acc_data['poly']
                acc_module_data = acc_data['module_data']

                if acc_data['cycles_completed'] > 0:
                    withdrew_status = False
                    withdrawal_failed = False

                    if settings.WITHDRAW_USDC_SETTINGS["withdraw"]:
                        sleeping(settings.SLEEP_AFTER_TX)
                        try:
                            withdrew_status = poly.send_safe_tx(action="withdraw USDC")
                        except Exception as withdraw_err:
                            withdraw_err_str = str(withdraw_err)
                            if "No balance to withdraw" in withdraw_err_str or "skipping wallet" in withdraw_err_str:
                                withdrawal_failed = True
                                logger.info(f'[•] Polymarket | Skipping send to exchange - no balance to withdraw')
                            else:
                                logger.error(f'[-] Web3 | Withdrawal error for {wallet.address}: {withdraw_err}')
                                acc_data['success'] = False

                    if settings.WITHDRAW_USDC_SETTINGS["to_exchange"] and not withdrawal_failed:
                        if not wallet.recipient:
                            try:
                                from os import path
                                recipients_file = 'input_data/recipients.txt'
                                if path.isfile(recipients_file):
                                    with open(recipients_file) as f:
                                        recipients = [line.strip() for line in f.read().splitlines() if line.strip()]
                                    if recipients:
                                        recipient_index = hash(wallet.encoded_pk) % len(recipients)
                                        wallet.recipient = Web3.to_checksum_address(recipients[recipient_index])
                                        logger.info(f'[+] Soft | Loaded recipient from recipients.txt: {wallet.recipient}')
                            except Exception as err:
                                logger.error(f'[-] Soft | Failed to load recipient from recipients.txt: {err}')

                        if wallet.recipient:
                            if settings.WITHDRAW_USDC_SETTINGS["withdraw"] and withdrew_status is True:
                                sleeping(settings.SLEEP_AFTER_TX)
                            withdraw_chain = settings.WITHDRAW_USDC_SETTINGS.get("withdraw_chain", "polygon")
                            token_name = "USDC" if settings.WITHDRAW_USDC_SETTINGS["wrap_usdc"] else "USDC.e"
                            if withdraw_chain != "polygon":
                                token_name = "USDC"
                            wallet.send_token(withdraw_chain, token_name)
                        else:
                            logger.warning(f"[-] Soft | Not sending to Exchange because no Recipient provided")

                    logger.info(f'[•] Soft | Completed {acc_data["cycles_completed"]}/{cycles_per_account} cycles for account {wallet.address}')

                acc_module_data["module_info"]["status"] = acc_data['success'] and acc_data['cycles_completed'] > 0
                db.remove_account(encoded_pk=acc_module_data["encoded_privatekey"])

                if idx < len(accounts_list) - 1:
                    sleeping(settings.SLEEP_AFTER_ACC if acc_data['success'] else 10)

            logger.success(f'All accounts done.')
            return 'Ended'

        # Standard handling for other modes
        try:
            wallet, browser = initialize(module_data, db)

            poly = Polymarket(wallet=wallet)

            # Skip selling if withdraw_only is True for sell_positions mode
            skip_sell = (current_mode == "sell_positions" and 
                        settings.WITHDRAW_USDC_SETTINGS.get("withdraw_only", False))
            mode_result = None

            # When skipping sell, we still need to setup the account (auth, safe, approve) for withdrawal
            if skip_sell:
                if not poly.logged:
                    poly.account_info = poly.browser.get_account_info(proxy_wallet=poly.proxy_wallet, mode=current_mode)
                    poly.enable_trading()
                    poly.create_safe()
                    poly.send_safe_tx("approve tokens")
                    poly.logged = True
                logger.info(f'[•] Polymarket | Skipping sell positions (withdraw_only mode), proceeding to withdraw')

            if current_mode != "withdraw" and not skip_sell:
                mode_result = poly.mode_handler(
                    current_mode=current_mode,
                    event_slug=module_data.get("event_slug") if mode == "automode" and current_mode == "sell_positions"
                               else None,
                    need_taskslug=mode == "automode" and current_mode == "open_position",
                    last_sale_acc=mode == "automode" and current_mode == "sell_positions" and module_data.get("last"),
                )
                if type(mode_result) == dict:

                    if mode_result.get("force_vote") is True and mode == "automode":
                        sleeping(settings.SLEEP_AFTER_TX)
                        poly.mode_handler(
                            current_mode="sell_positions",
                            event_slug=mode_result["event_slug"],
                            single_sell=True
                        )

                    elif mode == "automode" and current_mode == "open_position":
                        module_data.update({
                            "event_slug": mode_result["event_slug"],
                            "event_name": mode_result["event_name"],
                        })
                    elif "sold_positions" in mode_result:
                        to_sleep = mode_result["sold_positions"]

            if (
                current_mode == "withdraw" or
                (current_mode in ["sell_positions", "claim"] and settings.WITHDRAW_USDC_SETTINGS["withdraw"])
            ):
                withdrew_status = False
                withdrawal_failed = False
                if settings.WITHDRAW_USDC_SETTINGS["withdraw"]:
                    try:
                        withdrew_status = poly.send_safe_tx(action="withdraw USDC")
                    except Exception as withdraw_err:
                        # If withdrawal failed due to no balance, skip sending to exchange
                        withdraw_err_str = str(withdraw_err)
                        if "No balance to withdraw" in withdraw_err_str or "skipping wallet" in withdraw_err_str:
                            withdrawal_failed = True
                            logger.info(f'[•] Polymarket | Skipping send to exchange - no balance to withdraw')
                        else:
                            # Re-raise other exceptions to be handled by outer try/except
                            raise

                if settings.WITHDRAW_USDC_SETTINGS["to_exchange"] and not withdrawal_failed:
                    # If wallet doesn't have a recipient, try loading from recipients.txt
                    if not wallet.recipient:
                        try:
                            from os import path
                            recipients_file = 'input_data/recipients.txt'
                            if path.isfile(recipients_file):
                                with open(recipients_file) as f:
                                    recipients = [line.strip() for line in f.read().splitlines() if line.strip()]
                                if recipients:
                                    # Use hash of encoded_pk to deterministically select a recipient
                                    recipient_index = hash(wallet.encoded_pk) % len(recipients)
                                    wallet.recipient = Web3.to_checksum_address(recipients[recipient_index])
                                    logger.info(f'[+] Soft | Loaded recipient from recipients.txt: {wallet.recipient}')
                        except Exception as err:
                            logger.error(f'[-] Soft | Failed to load recipient from recipients.txt: {err}')

                    if wallet.recipient:
                        if settings.WITHDRAW_USDC_SETTINGS["withdraw"] and withdrew_status is True:
                            sleeping(settings.SLEEP_AFTER_TX)
                        withdraw_chain = settings.WITHDRAW_USDC_SETTINGS.get("withdraw_chain", "polygon")
                        token_name = "USDC" if settings.WITHDRAW_USDC_SETTINGS["wrap_usdc"] else "USDC.e"
                        # For non-polygon chains, always use USDC (not USDC.e)
                        if withdraw_chain != "polygon":
                            token_name = "USDC"
                        wallet.send_token(
                            withdraw_chain,
                            token_name
                        )  # to exchange
                    else:
                        logger.warning(f"[-] Soft | Not sending to Exchange because no Recipient provided")

            module_data["module_info"]["status"] = True

        except Exception as err:
            logger.error(f'[-] Web3 | Account error: {err}')
            db.append_report(privatekey=wallet.encoded_pk, text=str(err), success=False)

        finally:
            if type(module_data) == dict:
                if mode not in ["open_position", "automode"]:
                    db.remove_account(module_data=module_data)
                elif module_data["module_info"]["status"] is True:
                    if mode == "automode" and current_mode == "sell_positions":
                        db.remove_account_from_task(module_data=module_data)
                    else:
                        db.add_placed_bid(
                            module_data=module_data,
                            mode=mode,
                            single_buy=type(mode_result) == dict and mode_result.get("force_vote")
                        )

                if (
                    module_data['last'] and
                    (
                        db.db_type == "any_other" or
                        settings.BID_SETTINGS["SINGLE_BUY"] or
                        (
                            mode == "open_position" and
                            module_data["module_info"]["status"] is True
                        )
                    )
                ):
                    TgReport().send_log(
                        db.get_account_reports(privatekey=wallet.encoded_pk)
                    )
                elif (
                        mode == "automode" and
                        type(module_data) == dict and
                        module_data["module_info"]["status"] is True and
                        not settings.BID_SETTINGS["SINGLE_BUY"] and
                        mode_result and
                        mode_result.get("report_type")
                ):
                    TgReport().send_log(
                        db.get_event_reports(
                        slug=module_data["event_slug"],
                        event_name=module_data["event_name"],
                        report_type=mode_result["report_type"]
                        )
                    )
                    to_sleep = False
                    sleeping(settings.SLEEP_AFTER_EVENT)

                if to_sleep:
                    if module_data["module_info"]["status"] is True:
                        sleeping(settings.SLEEP_AFTER_ACC)
                    else:
                        sleeping(10)

def parse_accounts(excel: Excel):
    if db.db_type != "any_other":
        raise WrongDbType("Current database not supports this mode")

    while True:
        module_data = db.get_random_module()

        if module_data == 'No more accounts left':
            logger.success(f'All accounts done.')
            return 'Ended'
        try:
            print('')
            wallet, browser = initialize(module_data, db)

            Polymarket(wallet=wallet).mode_handler(current_mode="parse", excel=excel)
            module_data["module_info"]["status"] = True

        except Exception as err:
            logger.error(f'[-] Web3 | Account error: {err}')
            db.append_report(privatekey=wallet.encoded_pk, text=str(err), success=False)

        finally:
            if type(module_data) == dict:
                if module_data["module_info"]["status"] is True:
                    db.remove_account(module_data=module_data)

                    reports = db.get_account_reports(privatekey=wallet.encoded_pk)
                    TgReport().send_log(logs=reports)

                if module_data["module_info"]["status"] is True: sleeping(settings.SLEEP_AFTER_ACC)
                else: sleeping(10)


if __name__ == '__main__':
    try:
        check_for_settings()
        db = DataBase()

        while True:
            mode = choose_mode()

            match mode:
                case None: break

                case x if 'Database' in str(x):
                    db.create_modules(mode=mode)

                case 1:
                    if run_modules(mode="open_position") == 'Ended': break
                    print('')

                case 2:
                    if run_modules(mode="sell_positions") == 'Ended': break
                    print('')

                case 3:
                    if run_modules(mode="automode") == 'Ended': break
                    print('')

                case 4:
                    if run_modules(mode="automode_volume") == 'Ended': break
                    print('')

                case 5:
                    if run_modules(mode="withdraw") == 'Ended': break
                    print('')

                case 6:
                    if parse_accounts(excel=Excel(total_len=db.window_name.accs_amount, name=f"parse")) == 'Ended': break
                    print('')

                case 7:
                    if run_modules(mode="claim") == 'Ended': break
                    print('')

                case 8:
                    if run_modules(mode="bets_for_claim") == 'Ended': break
                    print('')

        sleep(0.1)
        input('\n > Exit\n')

    except KeyboardInterrupt:
        pass

    except WrongDbType as err:
        logger.error(f'[-] Database | {err}')

    except SoftError as err:
        logger.error(f'[-] Soft | {err}')

    finally:
        logger.info('[•] Soft | Closed')
