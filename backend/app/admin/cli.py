"""Manage admin portal accounts. Passwords are typed at a hidden prompt, never passed as arguments.

    python -m backend.app.admin.cli create-user <username>
    python -m backend.app.admin.cli reset-password <username>
    python -m backend.app.admin.cli disable-user <username>
    python -m backend.app.admin.cli enable-user <username>
    python -m backend.app.admin.cli list-users
"""

import argparse
from getpass import getpass
from pathlib import Path
import sqlite3
import sys

from backend.app.adapters.storage.admin_store import AdminStore

from .auth import USERNAME, hash_password, password_problem


def data_directory(value):
    if value:
        return Path(value)
    from backend.app.main import admin_directory
    return admin_directory()


def prompt_password():
    first = getpass('New admin password (12+ characters, input hidden): ')
    problem = password_problem(first)
    if problem:
        raise ValueError(problem)
    if getpass('Repeat the password: ') != first:
        raise ValueError('The passwords did not match.')
    return first


def main(argv=None):
    parser = argparse.ArgumentParser(description='Manage AUttar admin portal accounts.')
    parser.add_argument('--data-dir', help='Folder holding admin.db (default: AUTTAR_ADMIN_DATA_DIR or data/).')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('create-user', 'reset-password', 'disable-user', 'enable-user'):
        commands.add_parser(name).add_argument('username')
    commands.add_parser('list-users')
    args = parser.parse_args(argv)
    store = AdminStore(data_directory(args.data_dir) / 'admin.db')
    try:
        if args.command == 'list-users':
            for user in store.users():
                state = 'disabled' if user['disabled'] else 'active'
                print(f"{user['username']}\t{state}\tcreated {user['created_at']}\tlast login {user['last_login_at']}")
            return 0
        username = args.username.strip().lower()
        if not USERNAME.fullmatch(username):
            raise ValueError('Usernames use 3-64 lowercase letters, digits, dots, dashes or underscores.')
        if args.command == 'create-user':
            if store.user(username):
                raise ValueError('That admin user already exists.')
            store.create_user(username, hash_password(prompt_password()))
            store.audit(username, 'user_created', 'cli')
            print(f'Created admin user {username}.')
        elif args.command == 'reset-password':
            if not store.set_password(username, hash_password(prompt_password())):
                raise ValueError('No such admin user.')
            store.audit(username, 'password_reset', 'cli')
            print(f'Password reset for {username}. Existing sessions were signed out.')
        else:
            disabled = args.command == 'disable-user'
            if not store.set_disabled(username, disabled):
                raise ValueError('No such admin user.')
            store.audit(username, 'user_disabled' if disabled else 'user_enabled', 'cli')
            print(f'{username} is now {"disabled" if disabled else "active"}.')
        return 0
    except (ValueError, sqlite3.Error) as error:
        print(f'Admin account change failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
