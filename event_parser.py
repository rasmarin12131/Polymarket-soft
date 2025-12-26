from tls_client import Session
from loguru import logger
from json import loads
from time import sleep
import sys


logger.remove()
logger.add(sys.stderr, format="<white>{time:HH:mm:ss}</white> | <level>{message}</level>")


def parse_event(event_link: str):
    session = Session(
        client_identifier="safari_16_0",
        random_tls_extension_order=True
    )
    session.headers.update({
        "Origin": "https://polymarket.com",
        "Referer": "https://polymarket.com/",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    })
    if "https://polymarket.com/event/" not in event_link and "https://polymarket.com/sports" not in event_link:
        event_link = "https://polymarket.com/event/" + event_link

    r = session.get(f"https://gamma-api.polymarket.com/events/slug/{event_link.split('/')[-1]}")
    if r.json().get("error"):
        raise Exception(f'Couldnt find event on "{event_link}": {r.json()}')

    elif r.json().get("closedTime"):
        logger.opt(colors=True).info(f'Event <blue>{r.json()["title"]}</blue> already <red>closed</red>')
        return

    event = {
        **r.json(),
        "event_link": event_link,
    }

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
        if market.get("outcomePrices")
    ]
    logger.opt(colors=True).info(f'Events of <blue>{event["title"]}</blue>:')
    for event_market in event_markets:
        chances_str = " & ".join([f"<blue>{round(price * 100, 1)}</blue>%" for price in event_market["prices"]])
        logger.opt(colors=True).info(
            f'<green>{event_market["name"]}</green> | '
            f'Volume <blue>{round(event_market["volume"], 2)}$</blue> | '
            f'Spread <blue>{round(event_market["spread"], 2)}¢</blue> | '
            f'Chances {chances_str}'
        )


if __name__ == '__main__':
    logger.opt(colors=True).info(f'Enter event link:\n(e. g. <blue>nba-was-det-2025-11-11</blue> or <blue>https://polymarket.com/event/nhl-ott-tb-2025-10-09</blue>)\n')
    try:
        parse_event(input(''))
    except Exception as err:
        logger.error(f'Failed to parse event: {err}')

    sleep(0.1)
    input('\n> Exit')
