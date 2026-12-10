"""Trusted operator entrypoint for the reviewed private ITAD binding.

The repository provider pin is deliberately unset. This command cannot perform
live validation until the independently reviewed approval is bound in code.
"""

import argparse
import json
from pathlib import Path

from steamcompass.auth import Auth
from steamcompass.config import ConfigError, database_path, load_config
from steamcompass.credentials import CredentialError, ProtectedVault, directory, read_file
from steamcompass.database import Database, DatabaseError
from steamcompass.maintenance import MaintenanceError
from steamcompass.price_jobs import PriceJobs
from steamcompass.pricing import ITAD
from steamcompass.private_itad import PrivateBinding, PrivateITAD
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied, Store


def main() -> int:
    parser = argparse.ArgumentParser(description="One bound private Wishlist validation")
    parser.add_argument("--binding", required=True, type=Path, help="protected manifest path")
    parser.add_argument("--config", required=True, type=Path, help="disposable app config path")
    args = parser.parse_args()
    transport = None
    try:
        manifest = args.binding
        with directory(manifest.parent) as parent:
            raw = json.loads(read_file(parent, manifest.name))
        raw["database"] = Path(raw["database"])
        raw["expected_uuids"] = tuple(raw["expected_uuids"])
        binding = PrivateBinding(**raw)
        transport = PrivateITAD(binding)
        config = load_config(args.config).settings
        if (
            database_path(config) != binding.database
            or config.credential_directory is None
            or config.steam_enabled
            or config.steam_key_file is not None
            or config.ntfy_token_file is not None
        ):
            raise ValidationError("private validation configuration differs from approval")
        db = Database(binding.database)
        store = Store(db)
        files = {("itad", "api-key"): config.itad_key_file} if config.itad_key_file else {}
        vault = ProtectedVault(db, Auth(db), config.credential_directory, files)
        outcomes = PriceJobs(store, vault, ITAD(private=transport)).run_private_validation(
            store.trusted_actor(binding.principal), binding.profile
        )
        complete = outcomes == ("available",) * 5 and transport.attempts == 5
        print(
            json.dumps(
                {
                    "result": "CURRENT_CAPTURE_COMPLETE" if complete else "INCOMPLETE",
                    "attempts": transport.attempts,
                    "outcomes": outcomes,
                    "stop": transport.stop_reason,
                    "dispatch_closed": transport.closed,
                }
            )
        )
        return 0 if complete else 3
    except (
        AccessDenied,
        ConfigError,
        CredentialError,
        DatabaseError,
        MaintenanceError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
    ):
        if transport is not None:
            transport.close()
        print(
            json.dumps(
                {
                    "result": "INCOMPLETE",
                    "attempts": transport.attempts if transport is not None else 0,
                    "stop": "protected binding, approval or exact runtime state refused",
                    "dispatch_closed": True,
                }
            )
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
