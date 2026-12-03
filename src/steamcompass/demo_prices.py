"""Authored synthetic Wishlist/prices/events for the disposable demo only."""

import time
from uuid import UUID

from steamcompass.alerts import evaluate
from steamcompass.database import Database
from steamcompass.price_store import persist_prices, write_mapping
from steamcompass.pricing import Mapping, Money, Offer, Prices


def seed_prices(db: Database) -> None:
    now = time.time()
    with db.transaction(write=True) as c:
        if not c.execute("SELECT 1 FROM steam_profiles WHERE id=1").fetchone():
            return
        for i, name in enumerate(
            (
                "Starfall Caravan",
                "Glass Harbor",
                "Ember Atlas",
                "Midnight Circuit",
                "Quiet Orbit",
                "Signal Beyond",
            )
        ):
            aid = 3100000 + i
            uuid = str(UUID(int=aid))
            c.execute(
                "INSERT INTO wishlist(profile_id,appid,name,note,target_minor,alerts,changed) "
                "VALUES(1,?,?,?,?,1,?)",
                (aid, name, "Authored synthetic demo record", 999, now - 86400),
            )
            write_mapping(c, Mapping(aid, "found", uuid, now - 86400, "game"))
            if i == 5:
                continue
            c.execute(
                "INSERT INTO price_rules VALUES(1,?,'target',1,1,'created',1,NULL,NULL,0,NULL,1)",
                (aid,),
            )
            for offset, minor in ((86400, 1499), (43200, 1199), (60, 799)):
                stamp = now - offset
                o = Offer(
                    uuid,
                    777,
                    "Invented direct storefront",
                    Money(minor),
                    Money(1999),
                    50,
                    stamp,
                    stamp,
                    None,
                    "https://store.steampowered.com/app/" + str(aid) + "/",
                    (),
                    None,
                    edition="base-game" if i not in (2, 3) else "unknown",
                    activation="direct-steam" if i not in (2, 3) else "unknown",
                    eligible_retailer=i not in (2, 3),
                    evidence="authored synthetic scope" if i not in (2, 3) else None,
                )
                if i == 1:
                    o = Offer(
                        uuid,
                        778,
                        "Invented key retailer",
                        Money(minor),
                        Money(1999),
                        50,
                        stamp,
                        stamp,
                        None,
                        "https://retailer.example/synthetic",
                        ("Steam",),
                        "invented conditional voucher",
                        edition="base-game",
                        activation="steam-key",
                        eligible_retailer=True,
                        evidence="authored synthetic key/edition scope",
                    )
                persist_prices(c, aid, Prices(uuid, (o,), Money(599), Money(699), None), stamp)
                evaluate(c, 1, aid, stamp)
            if i == 4:
                c.execute(
                    "UPDATE price_health SET state='failed',last_attempt=? WHERE appid=?",
                    (now, aid),
                )
