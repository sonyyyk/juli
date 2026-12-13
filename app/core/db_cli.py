"""``main.py db status | encrypt | decrypt | encrypt-backups | rekey | restore-key``.

None of these commands deletes a file. A recovery key is printed once, by
``db encrypt`` or ``db rekey``, and nowhere else.
"""

import argparse
from getpass import getpass

from app.core import db_driver, encryption

THEFT_WARNING = ("While they exist, encrypting the database does not protect "
                 "against theft or copying of the laptop's disk.")


def add_db_parser(subparsers) -> None:
    db = subparsers.add_parser("db", help="database encryption (SQLCipher): status, "
                                          "encrypt, decrypt, encrypt-backups, rekey, "
                                          "restore-key")
    commands = db.add_subparsers(dest="db_command", required=True)

    status = commands.add_parser("status", help="encryption state; never shows the key")
    status.set_defaults(handler=_status)

    encrypt = commands.add_parser(
        "encrypt", help="encrypt data/juli.db; the plaintext file is kept as "
                        "juli.db.plaintext-YYYYMMDD (stop the Collector first)")
    encrypt.add_argument("--dry-run", action="store_true",
                         help="only check; no file is written and no key is stored")
    encrypt.set_defaults(handler=_encrypt)

    decrypt = commands.add_parser(
        "decrypt", help="decrypt the database; the encrypted file is kept as "
                        "juli.db.encrypted-YYYYMMDD (stop the Collector first)")
    decrypt.add_argument("--dry-run", action="store_true", help="only check")
    decrypt.set_defaults(handler=_decrypt)

    backups = commands.add_parser(
        "encrypt-backups", help="write a verified encrypted <copy>.enc beside every "
                                "plaintext backup; the plaintext copies are kept")
    backups.add_argument("--dry-run", action="store_true", help="only list")
    backups.set_defaults(handler=_encrypt_backups)

    rekey = commands.add_parser(
        "rekey", help="change the key (e.g. after the recovery key was exposed); copies "
                      "under the old key are listed, not changed (stop the Collector first)")
    rekey.add_argument("--dry-run", action="store_true", help="only check")
    rekey.set_defaults(handler=_rekey)

    restore = commands.add_parser(
        "restore-key", help="type the recovery key (not echoed) and store it in the keyring")
    restore.set_defaults(handler=_restore_key)


def _status(args: argparse.Namespace) -> int:
    status = encryption.database_status()
    print(f"Database: {status.database}")
    print(f"JULI_DB_ENCRYPTION: {'on' if status.setting else 'off'}")
    print(f"File: {status.state}")
    print(f"sqlcipher3: {'installed' if status.sqlcipher else 'not installed'}")
    if status.keyring_error:
        print(f"Key in keyring: unknown ({status.keyring_error})")
    else:
        print(f"Key in keyring: {'yes' if status.key_in_keyring else 'no'}")
    if status.key_opens is not None:
        print(f"Key opens the database: {'yes' if status.key_opens else 'NO'}")
    if status.version is not None:
        print(f"Schema version: {status.version}")
    if status.counts is not None:
        print("Rows: " + ", ".join(f"{name} {count}" for name, count in status.counts.items()))
    if status.setting and status.state == "plaintext":
        print("Warning: encryption is on but the database is plaintext; JULI will refuse "
              "to open it. Run: main.py db encrypt")
    if not status.setting and status.state == "encrypted":
        print("Warning: the database is encrypted but JULI_DB_ENCRYPTION is off; JULI will "
              "refuse to open it.")
    count = len(status.plaintext_files)
    print(f"Unencrypted database files in {status.database.parent}: {count}")
    for path in status.plaintext_files:
        print(f"  {path.name}")
    if count:
        print(f"Warning: {THEFT_WARNING}")
    return 0


def _encrypt(args: argparse.Namespace) -> int:
    result = encryption.encrypt_database(dry_run=args.dry_run)
    _print_counts(result)
    if result.dry_run:
        print("Key: " + ("the keyring already holds one for this database; it will be reused"
                         if result.key_reused else "a new random key will be made"))
        print("Dry run: checks passed; nothing was written.")
        return 0
    print(f"Backup (plaintext, verified): {result.backup.name}")
    print(f"Original plaintext file kept as: {result.kept_original.name} (mode 600)")
    print(f"Encrypted and verified: {result.database}")
    print("Key: " + ("reused from the keyring" if result.key_reused
                     else "new, stored in the system keyring"))
    print()
    print("RECOVERY KEY - write it down now (paper or a password manager, not a file here).")
    print("It is shown only this once. Without it a lost keyring means lost data.")
    print()
    print("    " + db_driver.format_recovery_key(result.key))
    print()
    print("Plaintext files are still in the data folder; see: main.py db status")
    return 0


def _decrypt(args: argparse.Namespace) -> int:
    result = encryption.decrypt_database(dry_run=args.dry_run)
    _print_counts(result)
    if result.dry_run:
        print("Dry run: checks passed; nothing was written.")
        return 0
    print(f"Backup (encrypted, verified): {result.backup.name}")
    print(f"Encrypted file kept as: {result.kept_original.name}")
    print(f"Decrypted and verified: {result.database}")
    print("The key stays in the keyring. Set JULI_DB_ENCRYPTION=off before starting JULI.")
    return 0


def _encrypt_backups(args: argparse.Namespace) -> int:
    results = encryption.encrypt_backups(dry_run=args.dry_run)
    if not results:
        print("No plaintext backups or plaintext copies found.")
        return 0
    for item in results:
        line = f"{item.source.name} -> {item.target.name}: {item.status}"
        print(line + (f" ({item.detail})" if item.detail else ""))
    verified = [item.source for item in results
                if item.status in ("encrypted", "already encrypted")]
    if args.dry_run:
        print("Dry run: nothing was written.")
    if verified:
        print()
        print("These plaintext files now have a verified encrypted copy. JULI keeps them; "
              "when you decide, remove them yourself with:")
        print("  " + encryption.removal_command(verified))
        print("(On an SSD no command can guarantee the old blocks are gone.)")
    return 1 if any(item.status == "failed" for item in results) else 0


def _rekey(args: argparse.Namespace) -> int:
    result = encryption.rekey_database(dry_run=args.dry_run)
    _print_counts(result)
    if result.dry_run:
        print("Dry run: checks passed; nothing was written and the key is unchanged.")
    else:
        print(f"Backup (old key, verified): {result.backup.name}")
        print(f"New key set and verified: {result.database}; the old key no longer opens it.")
        print("The new key is stored in the system keyring.")
        print()
        print("NEW RECOVERY KEY - write it down now (paper or a password manager, not a file "
              "here).")
        print("It is shown only this once. The old recovery key no longer opens the database.")
        print()
        print("    " + db_driver.format_recovery_key(result.key))
        print()
    if result.old_key_copies:
        print(f"Still encrypted with the OLD key ({len(result.old_key_copies)}); whoever has "
              "the old key can read them:")
        for path in result.old_key_copies:
            print(f"  {path.name}")
        print("JULI keeps them unchanged; re-encrypting or removing them is your decision.")
    return 0


def _restore_key(args: argparse.Namespace) -> int:
    typed = getpass("Recovery key (64 hex digits, not echoed): ")
    outcome = encryption.restore_key(typed)
    print("The key opens the database; " + (
        "it was already in the keyring." if outcome == "already stored"
        else "stored in the system keyring."))
    return 0


def _print_counts(result) -> None:
    print(f"Database: {result.database}")
    print(f"Schema version: {result.version}")
    print("Rows: " + ", ".join(f"{name} {count}" for name, count in result.counts.items()))

